"""Modal screens: confirm, sudo password, streaming operation output, help."""

from __future__ import annotations

import asyncio

from rich.console import RenderableType
from rich.text import Text
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.screen import ModalScreen
from textual.widgets import Button, Input, LoadingIndicator, RichLog, Static

from .models import Command
from .sudo import SudoManager
from .theme import PALETTE as P


class ConfirmScreen(ModalScreen[bool]):
    """Yes/no dialog that shows exactly what is about to run."""

    BINDINGS = [
        Binding("escape", "cancel", "Cancel", show=False),
        Binding("y", "confirm", "Confirm", show=False),
    ]

    def __init__(
        self,
        title: str,
        body: RenderableType,
        commands: list[Command],
        confirm_label: str,
        *,
        danger: bool = False,
        note: str = "",
    ) -> None:
        super().__init__()
        self._title = title
        self._body = body
        self._commands = commands
        self._confirm_label = confirm_label
        self._danger = danger
        self._note = note

    def compose(self) -> ComposeResult:
        with Vertical(classes="dialog", id="confirm-dialog"):
            yield Static(self._title, classes="dialog-title")
            yield Static(self._body, classes="dialog-body")
            for cmd in self._commands:
                yield Static(Text(f"$ {cmd.display}", style=P["accent_soft"]), classes="dialog-command")
            if self._note:
                yield Static(self._note, classes="dialog-note")
            with Horizontal(classes="dialog-buttons"):
                yield Button(self._confirm_label, variant="error" if self._danger else "primary", id="confirm")
                yield Button("Cancel", variant="default", id="cancel")
            yield Static("y  confirm      Esc  cancel", classes="dialog-hint")

    def on_mount(self) -> None:
        self.query_one("#cancel", Button).focus()

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "confirm":
            self.dismiss(True)
        else:
            self.dismiss(False)

    def action_confirm(self) -> None:
        self.dismiss(True)

    def action_cancel(self) -> None:
        self.dismiss(False)


class PasswordScreen(ModalScreen[bool]):
    """Collects a sudo password and validates it with ``sudo -S -v``."""

    BINDINGS = [Binding("escape", "cancel", "Cancel", show=False)]

    def __init__(self, command_text: str, sudo: SudoManager) -> None:
        super().__init__()
        self._command_text = command_text
        self._sudo = sudo
        self._busy = False

    def compose(self) -> ComposeResult:
        with Vertical(classes="dialog", id="password-dialog"):
            yield Static("Administrator password required", classes="dialog-title")
            yield Static(
                "LinuxHub runs privileged package operations with sudo. "
                "Your password is only sent to sudo and is never stored on disk.",
                classes="dialog-note",
            )
            yield Static(Text(f"$ {self._command_text}", style=P["accent_soft"]), classes="dialog-command")
            yield Input(id="password-input", password=True, placeholder="Enter your sudo password")
            yield Static("", id="password-error", classes="dialog-error")
            with Horizontal(classes="dialog-buttons"):
                yield Button("Authenticate", variant="primary", id="auth")
                yield Button("Cancel", variant="default", id="cancel")

    def on_mount(self) -> None:
        self.query_one("#password-input", Input).focus()

    def on_input_submitted(self, event: Input.Submitted) -> None:
        event.stop()
        self._submit()

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "auth":
            self._submit()
        else:
            self.dismiss(False)

    def action_cancel(self) -> None:
        if not self._busy:
            self.dismiss(False)

    def _submit(self) -> None:
        if self._busy:
            return
        password_input = self.query_one("#password-input", Input)
        password = password_input.value
        error = self.query_one("#password-error", Static)
        if not password:
            error.update("Please enter your password.")
            return
        self._busy = True
        error.update("")
        button = self.query_one("#auth", Button)
        button.disabled = True
        button.label = "Checking…"
        self.run_worker(self._validate(password), exclusive=True)

    async def _validate(self, password: str) -> None:
        ok, message = await self._sudo.validate(password)
        self._busy = False
        button = self.query_one("#auth", Button)
        button.disabled = False
        button.label = "Authenticate"
        if ok:
            self.dismiss(True)
            return
        lowered = message.lower()
        if "incorrect" in lowered or "sorry" in lowered or "try again" in lowered:
            friendly = "Incorrect password — please try again."
        elif "not in the sudoers" in lowered or "not allowed" in lowered:
            friendly = "This user is not allowed to run sudo."
        else:
            friendly = message or "sudo authentication failed."
        try:
            self.query_one("#password-error", Static).update(friendly)
            password_input = self.query_one("#password-input", Input)
            password_input.value = ""
            password_input.focus()
        except Exception:  # pragma: no cover - screen was dismissed meanwhile
            pass


class OperationScreen(ModalScreen[int]):
    """Runs one or more commands with sudo, streaming output into a log."""

    BINDINGS = [Binding("escape", "close_or_cancel", "Close / Cancel", show=False)]

    def __init__(self, title: str, commands: list[Command], sudo: SudoManager) -> None:
        super().__init__()
        self._title = title
        self._commands = commands
        self._sudo = sudo
        self._op_running = True
        self._exit_code = -1
        self._worker = None

    def compose(self) -> ComposeResult:
        with Vertical(classes="dialog", id="op-dialog"):
            yield Static(self._title, classes="dialog-title", id="op-title")
            yield RichLog(id="op-log", markup=False, highlight=False, wrap=True, auto_scroll=True)
            with Horizontal(id="op-footer"):
                yield LoadingIndicator(id="op-spinner")
                yield Static("Running…  (Esc cancels)", id="op-status", classes="dialog-note")
                yield Button("Close", id="op-close", variant="primary", disabled=True)

    def on_mount(self) -> None:
        self._worker = self.run_worker(self._execute(), exclusive=True, group="operation")

    async def _execute(self) -> None:
        log = self.query_one("#op-log", RichLog)
        last_code = 0
        try:
            for cmd in self._commands:
                log.write(Text(f"$ {cmd.display}", style=f"bold {P['accent_soft']}"))
                code = await self._sudo.run_command(cmd, lambda line: log.write(Text(line)))
                last_code = code
                if code != 0:
                    break
        except asyncio.CancelledError:
            try:
                log.write(Text("— cancelled by user —", style=f"bold {P['amber']}"))
                self._finish(-2, cancelled=True)
            except Exception:
                pass
            raise
        if last_code == 0:
            log.write(Text(""))
            log.write(Text("✓ Finished successfully.", style=f"bold {P['green']}"))
        else:
            log.write(Text(""))
            log.write(Text(f"✗ Command failed with exit code {last_code}.", style=f"bold {P['red']}"))
        self._finish(last_code)

    def _finish(self, code: int, *, cancelled: bool = False) -> None:
        self._op_running = False
        self._exit_code = code
        spinner = self.query_one("#op-spinner", LoadingIndicator)
        spinner.display = False
        status = self.query_one("#op-status", Static)
        if code == 0:
            status.update(Text("✓ Completed successfully", style=f"bold {P['green']}"))
        elif cancelled:
            status.update(Text("Cancelled", style=f"bold {P['amber']}"))
        else:
            status.update(Text(f"✗ Failed (exit code {code})", style=f"bold {P['red']}"))
        close = self.query_one("#op-close", Button)
        close.disabled = False
        close.focus()

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "op-close" and not self._op_running:
            self.dismiss(self._exit_code)

    def action_close_or_cancel(self) -> None:
        if self._op_running:
            if self._worker is not None:
                self._worker.cancel()
        else:
            self.dismiss(self._exit_code)


class HelpScreen(ModalScreen[None]):
    """Keyboard shortcut reference and about box."""

    BINDINGS = [
        Binding("escape", "close", "Close", show=False),
        Binding("enter", "close", "Close", show=False),
    ]

    def __init__(self, content: RenderableType) -> None:
        super().__init__()
        self._content = content

    def compose(self) -> ComposeResult:
        with Vertical(classes="dialog", id="help-dialog"):
            with VerticalScroll(id="help-scroll"):
                yield Static(self._content, id="help-body")
            with Horizontal(classes="dialog-buttons"):
                yield Button("Close", variant="primary", id="help-close")

    def on_mount(self) -> None:
        self.query_one("#help-close", Button).focus()

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "help-close":
            self.dismiss(None)

    def action_close(self) -> None:
        self.dismiss(None)
