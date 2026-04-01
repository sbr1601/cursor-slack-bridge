"""Reads Slack thread history and builds a conversation transcript for the agent."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from slack_sdk import WebClient

logger = logging.getLogger(__name__)


def build_thread_context(
    client: WebClient,
    channel: str,
    thread_ts: str,
    bot_user_id: str,
) -> str:
    """Fetch all messages in a thread and return a formatted transcript.

    The transcript is intended to be prepended to the agent prompt so
    the Cursor CLI agent understands prior conversation turns.
    """
    try:
        result = client.conversations_replies(channel=channel, ts=thread_ts, limit=100)
        messages = result.get("messages", [])
    except Exception:
        logger.exception("Failed to fetch thread replies")
        return ""

    if len(messages) <= 1:
        return ""

    lines: list[str] = []
    for msg in messages[:-1]:  # exclude the triggering message itself
        user_id = msg.get("user", "")
        text = msg.get("text", "").strip()
        if not text:
            continue

        if user_id == bot_user_id:
            lines.append(f"[bot] {text}")
        else:
            display = _resolve_display_name(client, user_id)
            lines.append(f"[user: {display}] {text}")

    if not lines:
        return ""

    transcript = "\n".join(lines)
    return (
        f"--- Slack Thread Context ---\n"
        f"{transcript}\n"
        f"--- End Thread Context ---\n\n"
    )


_user_cache: dict[str, str] = {}


def _resolve_display_name(client: WebClient, user_id: str) -> str:
    if user_id in _user_cache:
        return _user_cache[user_id]
    try:
        info = client.users_info(user=user_id)
        profile = info["user"]["profile"]
        name = profile.get("display_name") or profile.get("real_name") or user_id
    except Exception:
        name = user_id
    _user_cache[user_id] = name
    return name
