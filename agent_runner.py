"""Subprocess wrapper for the Cursor CLI agent."""

from __future__ import annotations

import json
import logging
import os
import re
import shutil
import subprocess
import time
from dataclasses import dataclass, field
from typing import Callable

import config

logger = logging.getLogger(__name__)
AGENT_CLI_CANDIDATES = [
    "agent",
    os.path.expanduser("~/.local/bin/agent"),
]


def _collapse_blank_lines(text: str) -> str:
    """Collapse runs of 2+ blank lines into a single blank line."""
    return re.sub(r"\n{3,}", "\n\n", text).strip()


@dataclass
class AgentResult:
    success: bool
    output: str
    error: str = ""
    timed_out: bool = False


@dataclass
class AgentRun:
    prompt: str
    on_progress: Callable[[str], None] | None = None
    model: str = ""
    timeout: int = 0
    _last_progress_time: float = field(default=0.0, init=False, repr=False)
    _final_result: str = field(default="", init=False, repr=False)
    _assistant_texts: list[str] = field(default_factory=list, init=False, repr=False)
    _progress_hint: str = field(default="", init=False, repr=False)

    def execute(self) -> AgentResult:
        cmd = self._build_command()
        timeout = self.timeout or config.AGENT_TIMEOUT

        logger.info("Running agent: %s", " ".join(cmd))

        try:
            proc = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                cwd=config.WORKSPACE_PATH,
                text=True,
                env=self._build_env(),
            )
        except FileNotFoundError:
            return AgentResult(
                success=False,
                output="",
                error="Cursor Agent CLI (`agent`) not found. Install with: curl https://cursor.com/install -fsSL | bash",
            )

        self._last_progress_time = time.time()
        deadline = time.time() + timeout

        while proc.poll() is None:
            if time.time() > deadline:
                proc.kill()
                proc.wait()
                return AgentResult(
                    success=False,
                    output=self._get_output(),
                    error=f"Agent timed out after {timeout}s",
                    timed_out=True,
                )
            self._read_stream(proc)
            time.sleep(0.25)

        self._read_stream(proc)

        stderr = (proc.stderr.read() or "").strip() if proc.stderr else ""
        output = self._get_output()

        if proc.returncode != 0:
            return AgentResult(
                success=False,
                output=output,
                error=stderr or f"Agent exited with code {proc.returncode}",
            )

        return AgentResult(success=True, output=output)

    def _get_output(self) -> str:
        if self._final_result:
            raw = self._final_result.strip()
        else:
            raw = "\n".join(t for t in self._assistant_texts if t.strip())
        return _collapse_blank_lines(raw)

    def _build_command(self) -> list[str]:
        agent_cli = self._find_agent_cli()
        cmd = [
            agent_cli,
            "-p",
            "--force",
            "--trust",
            "--approve-mcps",
            "--output-format", "stream-json",
        ]
        model = self.model or config.AGENT_MODEL
        if model:
            cmd.extend(["--model", model])
        cmd.append("--")
        cmd.append(self.prompt)
        return cmd

    def _build_env(self) -> dict[str, str]:
        env = os.environ.copy()
        local_bin = os.path.expanduser("~/.local/bin")
        current_path = env.get("PATH", "")
        if local_bin not in current_path.split(":"):
            env["PATH"] = f"{local_bin}:{current_path}" if current_path else local_bin
        if config.CURSOR_API_KEY:
            env["CURSOR_API_KEY"] = config.CURSOR_API_KEY
        return env

    def _find_agent_cli(self) -> str:
        for candidate in AGENT_CLI_CANDIDATES:
            if os.path.isabs(candidate):
                if os.path.exists(candidate):
                    return candidate
            elif shutil.which(candidate, path=self._build_env().get("PATH")):
                return candidate
        return "agent"

    def _read_stream(self, proc: subprocess.Popen) -> None:
        if not proc.stdout:
            return

        import select
        while select.select([proc.stdout], [], [], 0)[0]:
            line = proc.stdout.readline()
            if not line:
                break
            self._process_line(line.strip())

    def _process_line(self, raw: str) -> None:
        if not raw:
            return

        try:
            data = json.loads(raw)
        except json.JSONDecodeError:
            return

        if not isinstance(data, dict):
            return

        msg_type = data.get("type", "")

        if msg_type == "result" and data.get("subtype") == "success":
            self._final_result = data.get("result", "")
            return

        if msg_type == "assistant":
            content_parts = data.get("message", {}).get("content", [])
            for part in content_parts:
                if part.get("type") == "text":
                    text = part.get("text", "").strip()
                    if text:
                        self._assistant_texts.append(text)
            self._maybe_fire_progress()
            return

        if msg_type == "tool_call":
            name = data.get("tool_name", data.get("name", ""))
            if name:
                self._progress_hint = f"Using {name}..."
                self._maybe_fire_progress()

    @staticmethod
    def _strip_tool_noise(text: str) -> str:
        """Remove [tool: ...] lines that leaked into output."""
        return re.sub(r"^\[tool: .+\]\s*$", "", text, flags=re.MULTILINE)

    def _maybe_fire_progress(self) -> None:
        if not self.on_progress:
            return
        now = time.time()
        if now - self._last_progress_time >= config.PROGRESS_INTERVAL:
            self._last_progress_time = now
            hint = self._progress_hint or ""
            if self._assistant_texts:
                last_text = self._assistant_texts[-1]
                hint = last_text[-300:] if len(last_text) > 300 else last_text
            if hint.strip():
                self.on_progress(hint)
