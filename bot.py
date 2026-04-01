#!/usr/bin/env python3
"""Slack-to-Cursor Local Agent Bridge.

Listens for DMs and @mentions via Socket Mode, runs the Cursor CLI
agent with full local tool access, and posts results back to Slack.
"""

from __future__ import annotations

import logging
import queue
import re
import threading
from typing import Any

from slack_bolt import App
from slack_bolt.adapter.socket_mode import SocketModeHandler

import config
from agent_runner import AgentRun, AgentResult
from slack_fmt import md_to_mrkdwn
from thread_context import build_thread_context

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("cursor-slack-bridge")

app = App(token=config.SLACK_BOT_TOKEN)

_request_queue: queue.Queue[dict[str, Any]] = queue.Queue()
_bot_user_id: str = ""

# ---------------------------------------------------------------------------
# Slack event handlers
# ---------------------------------------------------------------------------

@app.event("message")
def handle_dm(event: dict, say: Any, client: Any) -> None:
    """Handle direct messages to the bot."""
    if event.get("channel_type") != "im":
        return
    if _should_ignore(event):
        return

    _enqueue(event, client)


@app.event("app_mention")
def handle_mention(event: dict, say: Any, client: Any) -> None:
    """Handle @mentions in channels and threads."""
    if _should_ignore(event):
        return

    _enqueue(event, client)


@app.command(config.SLASH_COMMAND)
def handle_slash_command(ack: Any, command: dict, respond: Any, client: Any) -> None:
    """Handle slash command. All responses are ephemeral (only visible to the caller)."""
    ack()

    user_id = command.get("user_id", "")
    if config.ALLOWED_USER_IDS and user_id not in config.ALLOWED_USER_IDS:
        respond(text="This bot is not available to you.", response_type="ephemeral")
        return

    user_text = command.get("text", "").strip()
    if not user_text:
        respond(text="Usage: `/cursor <prompt>`", response_type="ephemeral")
        return

    _request_queue.put({
        "channel": command.get("channel_id", ""),
        "thread_ts": None,
        "user_text": user_text,
        "event_ts": None,
        "user": user_id,
        "client": client,
        "respond": respond,
        "ephemeral": True,
    })


def _should_ignore(event: dict) -> bool:
    if event.get("bot_id"):
        return True
    if event.get("subtype"):
        return True
    if event.get("user") == _bot_user_id:
        return True
    if config.ALLOWED_USER_IDS and event.get("user") not in config.ALLOWED_USER_IDS:
        return True
    return False


def _enqueue(event: dict, client: Any) -> None:
    channel = event["channel"]
    thread_ts = event.get("thread_ts", event["ts"])
    user_text = event.get("text", "").strip()

    # Strip the bot @mention from the text
    user_text = re.sub(r"<@[A-Z0-9]+>\s*", "", user_text).strip()

    if not user_text:
        client.chat_postMessage(
            channel=channel,
            thread_ts=thread_ts,
            text="Send me a prompt and I'll run it through the Cursor agent.",
        )
        return

    _request_queue.put({
        "channel": channel,
        "thread_ts": thread_ts,
        "user_text": user_text,
        "event_ts": event["ts"],
        "user": event.get("user", ""),
        "client": client,
    })


# ---------------------------------------------------------------------------
# Sequential worker — processes one agent request at a time
# ---------------------------------------------------------------------------

def _worker() -> None:
    while True:
        item = _request_queue.get()
        try:
            if item.get("ephemeral"):
                _process_slash_request(item)
            else:
                _process_request(item)
        except Exception:
            logger.exception("Unhandled error processing request")
            try:
                if item.get("ephemeral"):
                    item["respond"](text="Something went wrong. Check the bridge logs.", response_type="ephemeral")
                else:
                    item["client"].chat_postMessage(
                        channel=item["channel"],
                        thread_ts=item["thread_ts"],
                        text="Something went wrong. Check the bridge logs for details.",
                    )
            except Exception:
                logger.exception("Failed to post error message to Slack")
        finally:
            _request_queue.task_done()


def _process_slash_request(item: dict) -> None:
    """Handle /cursor slash commands with ephemeral (private) responses."""
    respond = item["respond"]
    user_text = item["user_text"]

    respond(text=":hourglass_flowing_sand: Working on it...", response_type="ephemeral")

    run = AgentRun(prompt=user_text)
    result: AgentResult = run.execute()

    if result.success:
        output = result.output.strip() or "(Agent completed with no output)"
        output = md_to_mrkdwn(output)
        for chunk in _chunk_text(output):
            respond(text=chunk, response_type="ephemeral")
    else:
        parts = [":x: Agent failed."]
        if result.timed_out:
            parts[0] = f":x: Agent timed out after {config.AGENT_TIMEOUT}s."
        if result.error:
            parts.append(f"```\n{_truncate_for_slack(result.error)}\n```")
        respond(text="\n\n".join(parts), response_type="ephemeral")


def _process_request(item: dict) -> None:
    client = item["client"]
    channel = item["channel"]
    thread_ts = item["thread_ts"]
    user_text = item["user_text"]

    # Acknowledge
    ack = client.chat_postMessage(
        channel=channel,
        thread_ts=thread_ts,
        text=":hourglass_flowing_sand: Working on it...",
    )
    progress_ts = ack["ts"]

    # Build thread context for multi-turn
    context = build_thread_context(client, channel, thread_ts, _bot_user_id)
    if context:
        full_prompt = f"{context}Current request: {user_text}"
    else:
        full_prompt = user_text

    # Progress callback — updates the "Working on it..." message
    def on_progress(snapshot: str) -> None:
        try:
            truncated = _truncate_for_slack(snapshot)
            client.chat_update(
                channel=channel,
                ts=progress_ts,
                text=f":hourglass_flowing_sand: Working on it...\n\n```\n{truncated}\n```",
            )
        except Exception:
            logger.debug("Failed to update progress message", exc_info=True)

    # Run the agent
    run = AgentRun(prompt=full_prompt, on_progress=on_progress)
    result: AgentResult = run.execute()

    # Post result
    if result.success:
        _post_result(client, channel, thread_ts, progress_ts, result)
    else:
        _post_error(client, channel, thread_ts, progress_ts, result)


def _post_result(
    client: Any,
    channel: str,
    thread_ts: str,
    progress_ts: str,
    result: AgentResult,
) -> None:
    output = result.output.strip()
    if not output:
        output = "(Agent completed with no output)"

    output = md_to_mrkdwn(output)

    # Remove the progress message
    try:
        client.chat_delete(channel=channel, ts=progress_ts)
    except Exception:
        pass

    for chunk in _chunk_text(output):
        client.chat_postMessage(
            channel=channel,
            thread_ts=thread_ts,
            text=chunk,
        )


def _post_error(
    client: Any,
    channel: str,
    thread_ts: str,
    progress_ts: str,
    result: AgentResult,
) -> None:
    parts = [":x: Agent failed."]
    if result.timed_out:
        parts[0] = f":x: Agent timed out after {config.AGENT_TIMEOUT}s."
    if result.error:
        parts.append(f"```\n{_truncate_for_slack(result.error)}\n```")
    if result.output.strip():
        parts.append(f"Partial output:\n```\n{_truncate_for_slack(result.output)}\n```")

    try:
        client.chat_delete(channel=channel, ts=progress_ts)
    except Exception:
        pass

    client.chat_postMessage(
        channel=channel,
        thread_ts=thread_ts,
        text="\n\n".join(parts),
    )


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

MAX_SLACK_MSG = 3900  # leave room under the 4000 char limit


def _truncate_for_slack(text: str, limit: int = MAX_SLACK_MSG) -> str:
    if len(text) <= limit:
        return text
    return "..." + text[-(limit - 3):]


def _chunk_text(text: str, limit: int = MAX_SLACK_MSG) -> list[str]:
    """Split long text into multiple Slack messages."""
    if len(text) <= limit:
        return [text]
    chunks = []
    while text:
        chunks.append(text[:limit])
        text = text[limit:]
    return chunks


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main() -> None:
    global _bot_user_id

    auth = app.client.auth_test()
    _bot_user_id = auth["user_id"]
    logger.info("Bot user ID: %s (%s)", _bot_user_id, auth.get("user", ""))

    worker_thread = threading.Thread(target=_worker, daemon=True)
    worker_thread.start()

    logger.info("Starting Socket Mode handler...")
    handler = SocketModeHandler(app, config.SLACK_APP_TOKEN)
    handler.start()


if __name__ == "__main__":
    main()
