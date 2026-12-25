"""Async subprocess helpers used by every backend."""

from __future__ import annotations

import asyncio
import codecs
import os
import re
import shlex
import signal
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass

#: Extra environment used for machine-parsed queries (stable English output).
QUERY_ENV_EXTRA = {
    "LC_ALL": "C",
    "LANG": "C",
    "NO_COLOR": "1",
    "CLICOLOR": "0",
    "CLICOLOR_FORCE": "0",
}

_LINE_SPLIT = re.compile(r"\r\n|\r|\n")


@dataclass(slots=True)
class ProcResult:
    returncode: int
    stdout: str = ""
    stderr: str = ""

    @property
    def ok(self) -> bool:
        return self.returncode == 0

    @property
    def output(self) -> str:
        """Combined stdout and stderr, stdout first."""
        return "\n".join(part for part in (self.stdout.strip("\n"), self.stderr.strip("\n")) if part)


def build_env(extra: Mapping[str, str] | None = None, c_locale: bool = True) -> dict[str, str]:
    env = os.environ.copy()
    if c_locale:
        env.update(QUERY_ENV_EXTRA)
    if extra:
        env.update(extra)
    return env


async def run(
    argv: Iterable[str],
    *,
    timeout: float = 30.0,
    input: str | None = None,
    env: Mapping[str, str] | None = None,
    c_locale: bool = True,
    cwd: str | None = None,
) -> ProcResult:
    """Run a command and capture its output.

    Never raises for a non-zero exit code; missing binaries return 127 and
    timeouts return 124 so callers can treat every outcome as data.
    """
    args = [str(part) for part in argv]
    try:
        process = await asyncio.create_subprocess_exec(
            *args,
            stdin=asyncio.subprocess.PIPE if input is not None else asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            env=build_env(env, c_locale),
            cwd=cwd,
            start_new_session=(os.name == "posix"),
        )
    except FileNotFoundError:
        return ProcResult(127, "", f"{args[0] if args else 'command'}: command not found")
    except OSError as exc:
        return ProcResult(126, "", str(exc))

    try:
        out, err = await asyncio.wait_for(
            process.communicate(input.encode("utf-8") if input is not None else None),
            timeout=timeout,
        )
    except asyncio.TimeoutError:
        _kill(process)
        await _reap(process)
        return ProcResult(124, "", f"timed out after {timeout:.0f}s: {shlex.join(args)}")
    except asyncio.CancelledError:
        _kill(process)
        await _reap(process)
        raise

    code = process.returncode if process.returncode is not None else -1
    return ProcResult(code, out.decode("utf-8", "replace"), err.decode("utf-8", "replace"))


async def run_lines(
    argv: Iterable[str],
    on_line: Callable[[str], None],
    *,
    env: Mapping[str, str] | None = None,
    c_locale: bool = False,
    cwd: str | None = None,
) -> int:
    """Run a command, streaming combined stdout/stderr to ``on_line``.

    Chunks are split on ``\\n`` and ``\\r`` so progress bars arrive as they
    are drawn. Cancelling the awaiting task terminates the whole process
    group (needed for package managers that spawn helpers).
    """
    args = [str(part) for part in argv]
    try:
        process = await asyncio.create_subprocess_exec(
            *args,
            stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
            env=build_env(env, c_locale),
            cwd=cwd,
            start_new_session=(os.name == "posix"),
        )
    except FileNotFoundError:
        on_line(f"{args[0] if args else 'command'}: command not found")
        return 127
    except OSError as exc:
        on_line(str(exc))
        return 126

    decoder = codecs.getincrementaldecoder("utf-8")("replace")
    buffer = ""

    def emit(text: str) -> None:
        for part in _LINE_SPLIT.split(text):
            if part.strip():
                on_line(part.rstrip())

    async def pump() -> None:
        nonlocal buffer
        assert process.stdout is not None
        while True:
            chunk = await process.stdout.read(8192)
            if not chunk:
                break
            buffer += decoder.decode(chunk)
            parts = _LINE_SPLIT.split(buffer)
            buffer = parts.pop()
            for part in parts:
                if part.strip():
                    on_line(part.rstrip())
        buffer += decoder.decode(b"", final=True)
        emit(buffer)

    try:
        await pump()
        return await process.wait()
    except asyncio.CancelledError:
        _terminate(process)
        try:
            await asyncio.wait_for(process.wait(), timeout=3)
        except (asyncio.TimeoutError, ProcessLookupError):
            _kill(process)
            await _reap(process)
        raise


def _signal_process(process: asyncio.subprocess.Process, sig: int, fallback: str) -> None:
    """Signal a child process without ever signalling our own process group."""
    if process.returncode is not None:
        return
    if os.name == "posix":
        try:
            pgid = os.getpgid(process.pid)
            if pgid != os.getpgrp():
                os.killpg(pgid, sig)
                return
        except (ProcessLookupError, PermissionError, OSError):
            pass
    try:
        if fallback == "terminate":
            process.terminate()
        else:
            process.kill()
    except ProcessLookupError:
        pass


def _terminate(process: asyncio.subprocess.Process) -> None:
    _signal_process(process, signal.SIGTERM, "terminate")


def _kill(process: asyncio.subprocess.Process) -> None:
    _signal_process(process, signal.SIGKILL, "kill")


async def _reap(process: asyncio.subprocess.Process) -> None:
    try:
        await asyncio.wait_for(process.wait(), timeout=2)
    except (asyncio.TimeoutError, ProcessLookupError):
        pass
