"""sudo credential handling for privileged package operations."""

from __future__ import annotations

import asyncio
import contextlib
from collections.abc import Callable

from . import proc
from .models import Command

#: How often the cached sudo timestamp is refreshed while a command runs.
KEEPALIVE_SECONDS = 40.0


class SudoManager:
    """Validates a sudo password once, then relies on sudo's timestamp cache.

    The password is only ever written to ``sudo -S -v``'s stdin; package
    manager commands are executed as ``sudo -n ...`` so they can never block
    waiting for input, and a background task refreshes the timestamp while a
    long operation (e.g. an AUR build) is running.
    """

    def __init__(self) -> None:
        self._password: str | None = None

    @property
    def has_password(self) -> bool:
        return self._password is not None

    async def has_cached(self) -> bool:
        """True when sudo can run commands right now without a password."""
        result = await proc.run(["sudo", "-n", "true"], timeout=10, c_locale=False)
        return result.returncode == 0

    async def validate(self, password: str) -> tuple[bool, str]:
        """Check *password* with ``sudo -S -v``. Returns ``(ok, error)``."""
        if not password:
            return False, "Password cannot be empty."
        result = await proc.run(
            ["sudo", "-S", "-p", "", "-v"],
            input=password + "\n",
            timeout=20,
            c_locale=False,
        )
        if result.returncode == 0:
            self._password = password
            return True, ""
        # Let sudo finish logging the failed attempt before another try.
        await asyncio.sleep(0.3)
        message = (result.stderr or result.stdout or "").strip()
        message = " ".join(line.strip() for line in message.splitlines() if line.strip())
        return False, message or "sudo authentication failed."

    def forget(self) -> None:
        self._password = None

    async def run_command(self, command: Command, on_line: Callable[[str], None]) -> int:
        """Run *command*, streaming output lines to *on_line*; return exit code."""
        argv = ["sudo", "-n", *command.argv] if command.sudo else list(command.argv)
        keepalive: asyncio.Task[None] | None = None
        if command.sudo:
            keepalive = asyncio.create_task(self._keepalive())
        try:
            return await proc.run_lines(argv, on_line)
        finally:
            if keepalive is not None:
                keepalive.cancel()
                with contextlib.suppress(asyncio.CancelledError, Exception):
                    await keepalive

    async def _keepalive(self) -> None:
        while True:
            await asyncio.sleep(KEEPALIVE_SECONDS)
            await proc.run(["sudo", "-n", "-v"], timeout=10, c_locale=False)
