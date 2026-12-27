"""Claude Code CLI as a provider: `claude-cli:<model>`, e.g. `claude-cli:claude-haiku-5-5`.

Runs the user's own installed `claude` binary in print mode with its existing
login (no API key). The binary gets no tools, no settings files, no CLAUDE.md,
no MCP servers, no slash commands and no session saved, and a trimmed
environment without API keys. The request goes in on stdin as one
`stream-json` user message: screen frames as base64 image blocks, then the
conversation as text. Text deltas come back from `--output-format stream-json
--include-partial-messages`.

The CLI has no max-token flag, so `max_tokens` is ignored.
"""

from __future__ import annotations

import asyncio
import json
import os
import tempfile
from glob import glob
from pathlib import Path
from typing import AsyncIterator, Sequence

from . import chatgpt
from .base import BLIP_STATUS, Frame, Message, ProviderError, StreamTiming, ToolSpec

DEFAULT_SYSTEM = "You are Freefall's planner. Follow the instructions in the conversation exactly."
_LINE_LIMIT = 8 * 1024 * 1024  # the init line alone can be several KB
_EXIT_WAIT_S = 2.0  # for the CLI to finish by itself before it is killed
_reapers: set[asyncio.Task] = set()  # keeps the background waits alive


def find_binary(env: dict[str, str] | None = None, home: Path | None = None) -> str | None:
    """A trusted `claude`, or None. The app starts the brain with a short PATH,
    so the usual install folders and mise's Node installs are searched first."""
    env = dict(os.environ) if env is None else env
    home = home or Path.home()
    mise = sorted(glob(str(home / ".local/share/mise/installs/node/*/bin")), reverse=True)
    for folder in [*chatgpt._candidate_dirs(home), *mise, *chatgpt._path_dirs(env)]:
        for name in ("claude.exe", "claude.cmd") if os.name == "nt" else ("claude",):
            if found := chatgpt.trusted_executable(os.path.join(folder, name)):
                return found
    return None


def build_argv(binary: str, model: str, system: str) -> list[str]:
    return [
        binary,
        "-p",
        "--model",
        model,
        "--input-format",
        "stream-json",
        "--output-format",
        "stream-json",
        "--verbose",
        "--include-partial-messages",
        "--tools",
        "",
        "--no-session-persistence",
        "--disable-slash-commands",
        "--setting-sources",
        "",
        "--safe-mode",  # no CLAUDE.md, hooks, plugins or skills: they would steer the planner
        "--strict-mcp-config",  # none of the user's MCP servers
        "--system-prompt",
        system,
    ]


def build_prompt(messages: list[Message]) -> tuple[str, str]:
    """Return (system prompt, user prompt). Earlier turns are kept as a transcript."""
    system = "\n\n".join(m.content for m in messages if m.role == "system") or DEFAULT_SYSTEM
    turns = [m for m in messages if m.role != "system"]
    if len(turns) == 1 and turns[0].role == "user":
        return system, turns[0].content
    body = "\n\n".join(f"{'User' if m.role == 'user' else 'Assistant'}: {m.content}" for m in turns)
    return system, body


def build_input(messages: list[Message], images: Sequence[Frame]) -> tuple[str, bytes]:
    """Return (system prompt, one stream-json line for stdin). Images come before
    the text, as Anthropic recommends."""
    system, prompt = build_prompt(messages)
    content: list[dict] = [
        {"type": "image", "source": {"type": "base64", "media_type": f.mime, "data": f.b64()}} for f in images
    ]
    content.append({"type": "text", "text": prompt})
    line = {"type": "user", "message": {"role": "user", "content": content}}
    return system, (json.dumps(line) + "\n").encode("utf-8")


def _child_env(binary: str) -> dict[str, str]:
    """No keys: an API key would take priority over the CLI's own login and
    bill the Console account instead."""
    env = chatgpt.child_env(binary)
    if folder := os.environ.get("CLAUDE_CONFIG_DIR"):
        env["CLAUDE_CONFIG_DIR"] = folder
    # Each turn starts a CLI: without its background requests the first byte
    # comes about a second after the start, with them often after 2 to 4.
    env["CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC"] = "1"
    return env


async def _reap(proc: asyncio.subprocess.Process) -> None:
    try:
        async with asyncio.timeout(_EXIT_WAIT_S):
            await proc.wait()
    except TimeoutError:
        pass
    finally:  # also when the event loop closes during the wait
        if proc.returncode is None:
            try:
                proc.kill()
            except ProcessLookupError:
                pass
    await proc.wait()


def _finish(proc: asyncio.subprocess.Process, *, stop: bool) -> None:
    """Let the CLI exit in the background: neither the next turn nor a Stop
    waits for it. stop: it is still answering, so ask it to quit now."""
    if proc.returncode is not None:
        return
    if stop:
        try:
            proc.terminate()
        except ProcessLookupError:
            pass
    task = asyncio.create_task(_reap(proc))
    _reapers.add(task)
    task.add_done_callback(_reapers.discard)


class ClaudeCLIProvider:
    supports_images = True
    supports_audio_in = False

    def __init__(self, model: str, binary: str | None):
        self.model = model
        self.name = f"claude-cli:{model}"
        self._binary = binary
        self.timing = StreamTiming()

    async def stream(
        self,
        messages: list[Message],
        *,
        images: Sequence[Frame] = (),
        tools: Sequence[ToolSpec] = (),
        max_tokens: int = 800,
    ) -> AsyncIterator[str]:
        binary = self._binary or find_binary()
        if not binary:
            raise ProviderError("the claude CLI was not found; install Claude Code or set PATH")
        self.timing = StreamTiming()
        system, stdin_line = build_input(messages, images)
        try:
            proc = await asyncio.create_subprocess_exec(
                *build_argv(binary, self.model, system),
                stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                env=_child_env(binary),
                cwd=tempfile.gettempdir(),
                limit=_LINE_LIMIT,
            )
        except OSError as exc:
            raise ProviderError(f"could not start the claude CLI: {exc.strerror or exc}") from exc
        assert proc.stdin and proc.stdout and proc.stderr
        result_error: str | None = None
        got_result = False
        status: int | None = None
        try:
            try:
                proc.stdin.write(stdin_line)
                await proc.stdin.drain()
                proc.stdin.close()
            except (BrokenPipeError, ConnectionResetError):
                pass  # it quit early: its output or exit code below says why
            self.timing.mark_headers()
            async for raw in proc.stdout:
                line = raw.strip()
                if not line:
                    continue
                try:
                    ev = json.loads(line)
                except json.JSONDecodeError:
                    continue
                kind = ev.get("type")
                if kind == "stream_event":
                    event = ev.get("event", {})
                    if event.get("type") == "content_block_delta":
                        delta = event.get("delta", {})
                        text = delta.get("text") if delta.get("type") == "text_delta" else None
                        if text:
                            self.timing.mark_token()
                            yield text
                elif kind == "result":
                    usage = ev.get("usage", {}) or {}
                    self.timing.input_tokens = usage.get("input_tokens")
                    self.timing.output_tokens = usage.get("output_tokens")
                    if ev.get("is_error"):
                        result_error = str(ev.get("result") or "unknown error")
                        code = ev.get("api_error_status")
                        code = 503 if code == 529 else code  # Anthropic's own "overloaded"
                        # Busy or failing servers are retried. A refused login is
                        # not passed on: its advice would be to re-enter a key.
                        status = code if code in BLIP_STATUS else None
                    got_result = True
                    break  # the result line is the last one; the reply is complete
            if not got_result:
                await proc.wait()  # its output ended: the exit code says why
        finally:
            _finish(proc, stop=not got_result)
        if result_error is not None:
            raise ProviderError(f"Claude CLI error: {result_error}", status=status)
        # Once the result line arrived the reply is complete, however it exits.
        # Without one the reply was cut off, even with exit code 0.
        if not got_result:
            err = (await proc.stderr.read()).decode("utf-8", "replace").strip()
            raise ProviderError(f"Claude CLI exited with code {proc.returncode}: {err[:300]}")
        self.timing.mark_done()


def create(model: str, config) -> ClaudeCLIProvider:
    return ClaudeCLIProvider(model, find_binary())
