"""LinuxHub Textual application."""

from __future__ import annotations

import argparse
import asyncio
import sys
import time
from collections import Counter
from dataclasses import replace
from pathlib import Path

from rich.console import Group, RenderableType
from rich.table import Table as RichTable
from rich.text import Text
from textual import on
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.widgets import Button, DataTable, Footer, Input, Static, TabbedContent, TabPane

from . import __version__
from .backends import Backend, BackendError, backends_with_demo, detect_backends, rank_packages
from .categories import ALL, CATEGORIES, OTHER, categorize, matches_filter
from .distro import Distro, detect_distro
from .models import Command, Package, Update
from .screens import ConfirmScreen, HelpScreen, OperationScreen, PasswordScreen
from .sudo import SudoManager
from .theme import PALETTE as P
from .theme import THEME, THEME_NAME
from .widgets import Chip, DetailsPanel, render_welcome

GITHUB_URL = "https://github.com/Destan-rpiman/linuxhub"

BACKEND_COLORS = {
    "pacman": "#38bdf8",
    "aur": "#a78bfa",
    "apt": "#fb923c",
    "snap": "#facc15",
    "dnf": "#60a5fa",
    "zypper": "#4ade80",
    "flatpak": "#22d3ee",
    "winget": "#2dd4bf",
}
SHORT_LABELS = {
    "pacman": "pacman",
    "aur": "AUR",
    "apt": "APT",
    "snap": "snap",
    "dnf": "dnf",
    "zypper": "zypper",
    "flatpak": "flatpak",
    "winget": "winget",
}

SEARCH_DETAILS_EMPTY = "Select a package to see its author, source link and description."
INSTALLED_DETAILS_EMPTY = "Select an installed package to inspect it and remove it."
UPDATES_HINT = "Enter upgrades the selected package  ·  Upgrade All updates every source"


def _short(text: str, limit: int) -> str:
    flat = " ".join(str(text).split())
    if len(flat) <= limit:
        return flat
    return flat[: limit - 1].rstrip() + "…"


class LinuxHubApp(App[int]):
    """The LinuxHub TUI."""

    TITLE = "LinuxHub"
    SUB_TITLE = "package manager hub"
    CSS_PATH = str(Path(__file__).with_name("linuxhub.tcss"))
    ENABLE_COMMAND_PALETTE = False

    SEARCH_DEBOUNCE = 0.35
    SEARCH_TIMEOUT = 60.0
    DETAILS_TIMEOUT = 35.0
    INSTALLED_TIMEOUT = 90.0
    UPDATES_TIMEOUT = 120.0

    BINDINGS = [
        Binding("ctrl+q", "quit", "Quit", show=False, priority=True),
        Binding("q", "quit", "Quit", show=True),
        Binding("f1", "help", "Help", show=True),
        Binding("f5", "refresh", "Refresh", show=True),
        Binding("ctrl+1", "switch_tab('search')", "Search", show=False),
        Binding("ctrl+2", "switch_tab('installed')", "Installed", show=False),
        Binding("ctrl+3", "switch_tab('updates')", "Updates", show=False),
        Binding("slash", "focus_search", "Search", show=False),
        Binding("a", "upgrade_all", "Upgrade all", show=False),
        Binding("question_mark", "help", "Help", show=False),
    ]

    def __init__(
        self,
        backends: list[Backend] | None = None,
        *,
        demo: bool = False,
        sudo_manager: SudoManager | None = None,
        prefill_query: str = "",
        distro: Distro | None = None,
    ) -> None:
        super().__init__()
        self.register_theme(THEME)
        self.theme = THEME_NAME
        self.distro = distro or detect_distro()
        self.demo_mode = demo
        self.sudo = sudo_manager or SudoManager()
        if backends is None:
            backends = backends_with_demo(self.distro) if demo else detect_backends(self.distro)
        self.backends: list[Backend] = list(backends)
        self._backend_map: dict[str, Backend] = {backend.id: backend for backend in self.backends}
        self._enabled_backends: set[str] = {backend.id for backend in self.backends}
        self.prefill_query = prefill_query

        # Search state
        self._search_seq = 0
        self._current_query = ""
        self._search_results: list[Package] = []
        self._search_index: dict[str, Package] = {}
        self._search_order: list[str] = []
        self._current_search_pkg: Package | None = None
        self._last_search_elapsed = 0.0
        self._last_search_errors: list[str] = []
        self._category_filter: str = ALL

        # Installed state
        self._installed_seq = 0
        self._installed: list[Package] = []
        self._installed_index: dict[str, Package] = {}
        self._installed_loaded = False
        self._installed_elapsed = 0.0
        self._installed_errors: list[str] = []
        self._current_installed_pkg: Package | None = None

        # Updates state
        self._updates_seq = 0
        self._updates: list[Update] = []
        self._updates_index: dict[str, Update] = {}
        self._updates_order: list[str] = []
        self._updates_loaded = False
        self._updates_elapsed = 0.0
        self._updates_errors: list[str] = []
        self._current_update: Update | None = None

        # Shared caches / flags
        self._detail_cache: dict[str, Package] = {}
        self._flow_active = False

    # ------------------------------------------------------------------ layout

    def compose(self) -> ComposeResult:
        with Horizontal(id="topbar"):
            yield Static(self._brand_renderable(), id="brand")
            yield Static(self._env_renderable(), id="env")
        with TabbedContent(initial="search", id="tabs"):
            with TabPane("Search", id="search"):
                yield from self._compose_search_pane()
            with TabPane("Installed", id="installed"):
                yield from self._compose_installed_pane()
            with TabPane("Updates", id="updates"):
                yield from self._compose_updates_pane()
        yield Footer()

    def _compose_search_pane(self):
        yield Horizontal(
            Input(
                id="search-input",
                placeholder="Search packages…  try “firefox”, “image editor”, “neovim”",
            ),
            Button("Search", id="search-button", variant="primary"),
            id="search-bar",
        )
        yield Horizontal(id="chips")
        yield Horizontal(id="category-chips")
        with Horizontal(id="search-body"):
            with Vertical(id="results-wrap"):
                yield DataTable(id="results", cursor_type="row", zebra_stripes=True)
                yield Static(id="search-empty", classes="empty-state")
            with Vertical(id="search-side"):
                yield DetailsPanel(id="search-details")
                with Horizontal(id="search-actions"):
                    yield Button("Install", id="install-button", variant="success", disabled=True)
                    yield Button("Copy link", id="copy-link-button", variant="default", disabled=True)
        yield Static(id="search-status")

    def _compose_installed_pane(self):
        yield Horizontal(
            Input(id="installed-filter", placeholder="Filter installed packages…  (Tab moves to the list)"),
            Button("Remove", id="remove-button", variant="error", disabled=True),
            Button("Refresh", id="installed-refresh", variant="default"),
            id="installed-bar",
        )
        with Horizontal(id="installed-body"):
            with Vertical(id="installed-wrap"):
                yield DataTable(id="installed-table", cursor_type="row", zebra_stripes=True)
                yield Static(id="installed-empty", classes="empty-state")
            with Vertical(id="installed-side"):
                yield DetailsPanel(id="installed-details")
        yield Static(id="installed-status")

    def _compose_updates_pane(self):
        yield Horizontal(
            Static(id="updates-summary"),
            Button("Upgrade Selected", id="upgrade-button", variant="primary", disabled=True),
            Button("Upgrade All", id="upgrade-all-button", variant="success", disabled=True),
            Button("Refresh", id="updates-refresh", variant="default"),
            id="updates-bar",
        )
        with Vertical(id="updates-wrap"):
            yield DataTable(id="updates-table", cursor_type="row", zebra_stripes=True)
            yield Static(id="updates-empty", classes="empty-state")
        yield Static(id="updates-status")

    # ------------------------------------------------------------- render bits

    def _detail_label(self, backend_id: str) -> str:
        backend = self._backend_map.get(backend_id)
        return backend.label if backend else backend_id

    def _brand_renderable(self) -> Text:
        text = Text()
        text.append("◆ ", style=f"bold {P['accent']}")
        text.append("LinuxHub", style=f"bold {P['text']}")
        text.append(f"  v{__version__}", style=P["dim"])
        return text

    def _env_renderable(self) -> Text:
        text = Text(justify="right")
        text.append(self.distro.label, style=f"bold {P['accent_soft']}")
        labels = [backend.label + (" · demo" if backend.is_demo else "") for backend in self.backends]
        if labels:
            text.append("   ·   ", style=P["dim"])
            text.append("  ".join(labels), style=P["muted"])
        else:
            text.append("   ·   no package manager detected", style=P["amber"])
        return text

    def _set_details_message(self, panel_id: str, message: str) -> None:
        self.query_one(f"#{panel_id}", DetailsPanel).show_message(message)

    def _set_search_status(self, text: RenderableType | None) -> None:
        self.query_one("#search-status", Static).update(text if text is not None else Text(""))

    # ------------------------------------------------------------------- mount

    def on_mount(self) -> None:
        pairs = (
            ("#results", [("Source", "source"), ("Package", "name"), ("Version", "version"), ("Category", "category"), ("Description", "description")]),
            ("#installed-table", [("Package", "name"), ("Version", "version"), ("Source", "source"), ("Summary", "description")]),
            ("#updates-table", [("Package", "name"), ("Current", "current"), ("Available", "available"), ("Source", "source"), ("Repo", "repo")]),
        )
        for selector, columns in pairs:
            table = self.query_one(selector, DataTable)
            table.add_columns(*columns)
            table.display = False

        chips = self.query_one("#chips", Horizontal)
        for backend in self.backends:
            chips.mount(Chip(backend.id, backend.label, active=True, demo=backend.is_demo))
        category_chips = self.query_one("#category-chips", Horizontal)
        for label in (ALL, *CATEGORIES, OTHER):
            category_chips.mount(Chip(f"cat:{label}", label, active=(label == ALL)))

        self._render_search_idle()
        self.query_one("#installed-empty", Static).update(
            Text("Open this tab to load the installed packages.", style=P["muted"], justify="center")
        )
        self.query_one("#installed-empty", Static).display = True
        self._set_details_message("installed-details", INSTALLED_DETAILS_EMPTY)
        self.query_one("#updates-empty", Static).update(
            Text("Open this tab to check for updates.", style=P["muted"], justify="center")
        )
        self.query_one("#updates-empty", Static).display = True
        self.query_one("#updates-summary", Static).update(Text("Updates", style=f"bold {P['text']}"))
        self.query_one("#updates-status", Static).update(Text(UPDATES_HINT, style=P["dim"]))

        search_input = self.query_one("#search-input", Input)
        if self.prefill_query:
            search_input.value = self.prefill_query
        search_input.focus()

    def _render_search_idle(self) -> None:
        self._search_results = []
        self._search_index = {}
        self._search_order = []
        self._current_search_pkg = None
        self._set_details_message("search-details", SEARCH_DETAILS_EMPTY)
        self._update_search_actions()
        self.query_one("#results", DataTable).display = False
        empty = self.query_one("#search-empty", Static)
        empty.display = True
        empty.update(render_welcome(self.distro, [b.label for b in self.backends], demo=self.demo_mode))
        self._set_search_status(Text(""))

    # ------------------------------------------------------------------ search

    @on(Input.Changed, "#search-input")
    def _on_search_changed(self, event: Input.Changed) -> None:
        query = event.value.strip()
        self._current_query = query
        self._search_seq += 1
        seq = self._search_seq
        if not query:
            self.run_worker(self._stop_search(), group="search", exclusive=True)
            return
        self.run_worker(self._debounced_search(query, seq), group="search", exclusive=True)

    async def _stop_search(self) -> None:
        # Exclusive worker group cancellation already stops in-flight searches;
        # this just resets the UI to the welcome state.
        await asyncio.sleep(0)
        if self._current_query:
            return
        self._render_search_idle()

    async def _debounced_search(self, query: str, seq: int) -> None:
        await asyncio.sleep(self.SEARCH_DEBOUNCE)
        if seq != self._search_seq:
            return
        await self._run_search(query, seq)

    def _start_search_now(self) -> None:
        query = self.query_one("#search-input", Input).value.strip()
        self._current_query = query
        if not query:
            self._render_search_idle()
            return
        self._search_seq += 1
        self.run_worker(self._run_search(query, self._search_seq), group="search", exclusive=True)

    def _merge_results(self, by_backend: dict[str, list[Package]], query: str) -> list[Package]:
        combined: list[Package] = []
        for backend in self.backends:
            combined.extend(by_backend.get(backend.id, []))
        tagged: list[Package] = []
        for pkg in combined:
            category = categorize(pkg.name, pkg.description)
            try:
                pkg.extra["category"] = category
            except Exception:  # pragma: no cover - defensive against custom packages
                pass
            tagged.append(pkg)
        return rank_packages(tagged, query, limit=300)

    def _package_category(self, pkg: Package) -> str:
        category = pkg.extra.get("category") if isinstance(pkg.extra, dict) else None
        return str(category or categorize(pkg.name, pkg.description))

    def _filtered_results(self) -> list[Package]:
        if self._category_filter == ALL:
            return self._search_results
        return [
            pkg
            for pkg in self._search_results
            if matches_filter(self._package_category(pkg), self._category_filter)
        ]

    async def _run_search(self, query: str, seq: int) -> None:
        backends = [backend for backend in self.backends if backend.id in self._enabled_backends]
        started = time.monotonic()
        status = self.query_one("#search-status", Static)
        empty = self.query_one("#search-empty", Static)
        table = self.query_one("#results", DataTable)

        if not backends:
            self._search_results = []
            self._search_index = {}
            self._search_order = []
            table.display = False
            empty.display = True
            empty.update(
                Text(
                    "No sources enabled.\nClick a source chip above to include it in searches.",
                    style=P["amber"],
                    justify="center",
                )
            )
            self._set_search_status(Text("0 sources enabled", style=P["amber"]))
            self._set_details_message("search-details", SEARCH_DETAILS_EMPTY)
            self._update_search_actions()
            return

        self._search_results = []
        self._search_index = {}
        self._search_order = []
        self._current_search_pkg = None
        table.display = False
        empty.display = True
        empty.update(Text(f"Searching {len(backends)} sources for “{query}”…", style=P["muted"], justify="center"))
        status.update(Text(f"Searching {len(backends)} sources…", style=P["muted"]))
        self._set_details_message("search-details", SEARCH_DETAILS_EMPTY)
        self._update_search_actions()

        by_backend: dict[str, list[Package]] = {}
        errors: list[str] = []
        answered = 0

        async def one(backend: Backend) -> None:
            nonlocal answered
            try:
                found = await asyncio.wait_for(backend.search(query), timeout=self.SEARCH_TIMEOUT)
            except asyncio.TimeoutError:
                found = []
                errors.append(f"{SHORT_LABELS.get(backend.id, backend.label)} timed out")
            except BackendError as exc:
                found = []
                errors.append(f"{SHORT_LABELS.get(backend.id, backend.label)}: {exc}")
            except asyncio.CancelledError:
                raise
            except Exception as exc:  # a broken source must not break the others
                found = []
                errors.append(f"{SHORT_LABELS.get(backend.id, backend.label)}: {exc}")
            if seq != self._search_seq:
                return
            by_backend[backend.id] = found
            answered += 1
            self._search_results = self._merge_results(by_backend, query)
            self._render_search_results(final=False, query=query)
            status.update(
                Text(
                    f"Searching…  {len(self._search_results)} results  ·  {answered}/{len(backends)} sources answered",
                    style=P["muted"],
                )
            )

        tasks = [asyncio.create_task(one(backend)) for backend in backends]
        try:
            await asyncio.gather(*tasks)
        except asyncio.CancelledError:
            for task in tasks:
                task.cancel()
            raise
        if seq != self._search_seq:
            return
        self._last_search_elapsed = time.monotonic() - started
        self._last_search_errors = errors
        self._render_search_results(final=True, query=query)
        self._set_final_search_status(elapsed=self._last_search_elapsed, errors=errors, sources=len(backends))

    def _set_final_search_status(self, *, elapsed: float, errors: list[str], sources: int) -> None:
        text = Text()
        count = len(self._filtered_results())
        text.append(f"{count} package{'s' if count != 1 else ''}", style=f"bold {P['text'] if count else P['muted']}")
        if self._category_filter != ALL:
            total = len(self._search_results)
            text.append(f"  ·  filter {self._category_filter}", style=P["accent_soft"])
            if total != count:
                text.append(f" ({count} of {total})", style=P["muted"])
        text.append(f"  ·  {sources} source{'s' if sources != 1 else ''}  ·  {elapsed:.2f}s", style=P["muted"])
        if errors:
            text.append("   ⚠ " + "; ".join(errors), style=P["amber"])
        self._set_search_status(text)

    def _result_cells(self, pkg: Package) -> tuple:
        color = BACKEND_COLORS.get(pkg.backend, P["accent"])
        source = Text(SHORT_LABELS.get(pkg.backend, pkg.backend), style=f"bold {color}")
        name = Text(pkg.name, style=f"bold {P['text']}")
        if pkg.installed:
            name.append("  ✓", style=f"bold {P['green']}")
        version = Text(pkg.version or "—", style=P["text"] if pkg.version else P["dim"])
        category = Text(self._package_category(pkg), style=P["accent_soft"])
        description = Text(_short(pkg.description, 68), style=P["muted"] if pkg.description else P["dim"])
        return source, name, version, category, description

    def _no_results_renderable(self, query: str) -> RenderableType:
        if self._search_results and self._category_filter != ALL:
            group: list[RenderableType] = [
                Text(f"No {self._category_filter} packages found", style=f"bold {P['text']}", justify="center"),
                Text(f"The search for “{query}” returned {len(self._search_results)} package(s), none in this category.", style=P["muted"], justify="center"),
                Text("Pick another category chip (or All) above the results.", style=P["dim"], justify="center"),
            ]
            return Group(*group)
        group = [
            Text("No packages found", style=f"bold {P['text']}", justify="center"),
            Text(f"Nothing matched “{query}” in the enabled sources.", style=P["muted"], justify="center"),
            Text("Try fewer words, check the spelling, or enable more sources above.", style=P["dim"], justify="center"),
        ]
        if self._last_search_errors:
            group.append(Text(""))
            for error in self._last_search_errors:
                group.append(Text(f"⚠ {error}", style=P["amber"], justify="center"))
        return Group(*group)

    def _render_search_results(self, *, final: bool, query: str = "") -> None:
        table = self.query_one("#results", DataTable)
        empty = self.query_one("#search-empty", Static)
        current_key = self._current_search_pkg.key if self._current_search_pkg is not None else None
        table.clear()
        self._search_index = {}
        self._search_order = []
        results = self._filtered_results()
        if not results:
            table.display = False
            empty.display = True
            if final:
                empty.update(self._no_results_renderable(query or self._current_query))
            return

        table.display = True
        empty.display = False
        for pkg in results:
            if pkg.key in self._search_index:
                continue
            self._search_index[pkg.key] = pkg
            self._search_order.append(pkg.key)
            try:
                table.add_row(*self._result_cells(pkg), key=pkg.key)
            except Exception:
                # Duplicate keys can happen if a source returns the same name twice.
                self._search_order.pop()
                self._search_index.pop(pkg.key, None)
                continue
        if not self._search_order:
            table.display = False
            empty.display = True
            if final:
                empty.update(self._no_results_renderable(query or self._current_query))
            return
        target = self._search_order.index(current_key) if current_key in self._search_order else 0
        table.move_cursor(row=target)
        target_key = self._search_order[target]
        if self._current_search_pkg is None or self._current_search_pkg.key != target_key:
            self._show_search_pkg(self._search_index[target_key])

    @on(DataTable.RowHighlighted, "#results")
    def _on_result_highlighted(self, event: DataTable.RowHighlighted) -> None:
        event.stop()
        pkg = self._search_index.get(event.row_key.value)
        if pkg is None:
            return
        if self._current_search_pkg is not None and self._current_search_pkg.key == pkg.key:
            return
        self._show_search_pkg(pkg)

    @on(DataTable.RowSelected, "#results")
    def _on_result_selected(self, event: DataTable.RowSelected) -> None:
        event.stop()
        pkg = self._search_index.get(event.row_key.value) or self._current_search_pkg
        if pkg is not None:
            self._start_install(pkg)

    def _show_search_pkg(self, pkg: Package) -> None:
        self._current_search_pkg = pkg
        cached = self._detail_cache.get(pkg.key)
        shown = cached if cached is not None else pkg
        self.query_one("#search-details", DetailsPanel).show_package(
            shown, self._detail_label(pkg.backend), loading=cached is None
        )
        self._update_search_actions()
        if cached is None:
            self.run_worker(self._details_worker(pkg, "search"), group="details", exclusive=True)

    def _update_search_actions(self) -> None:
        pkg = self._current_search_pkg
        try:
            install_button = self.query_one("#install-button", Button)
            copy_button = self.query_one("#copy-link-button", Button)
        except Exception:
            return
        install_button.disabled = pkg is None
        link = ""
        if pkg is not None:
            link = pkg.url or str(pkg.extra.get("package_page") or "")
        copy_button.disabled = not link

    async def _fetch_enriched(self, pkg: Package) -> Package:
        cached = self._detail_cache.get(pkg.key)
        if cached is not None:
            if pkg.installed and (not cached.installed or not cached.installed_version):
                cached = replace(
                    cached,
                    installed=True,
                    installed_version=cached.installed_version or pkg.installed_version or pkg.version,
                )
                self._detail_cache[pkg.key] = cached
            return cached
        backend = self._backend_map.get(pkg.backend)
        enriched = pkg
        if backend is not None:
            try:
                enriched = await asyncio.wait_for(backend.info(pkg), timeout=self.DETAILS_TIMEOUT)
            except asyncio.CancelledError:
                raise
            except Exception:
                enriched = pkg
        if pkg.installed and not enriched.installed:
            enriched = replace(
                enriched,
                installed=True,
                installed_version=enriched.installed_version or pkg.installed_version or pkg.version,
            )
        self._detail_cache[pkg.key] = enriched
        return enriched

    async def _details_worker(self, pkg: Package, target: str) -> None:
        enriched = await self._fetch_enriched(pkg)
        if pkg.key in self._search_index:
            self._search_index[pkg.key] = enriched
            for index, item in enumerate(self._search_results):
                if item.key == pkg.key:
                    self._search_results[index] = enriched
                    break
        if target == "search" and self._current_search_pkg is not None and self._current_search_pkg.key == pkg.key:
            self._current_search_pkg = enriched
            self.query_one("#search-details", DetailsPanel).show_package(enriched, self._detail_label(pkg.backend))
            self._update_search_actions()
        elif target == "installed" and self._current_installed_pkg is not None and self._current_installed_pkg.key == pkg.key:
            self._current_installed_pkg = enriched
            self.query_one("#installed-details", DetailsPanel).show_package(
                enriched, self._detail_label(pkg.backend)
            )

    # ----------------------------------------------------------- search actions

    @on(Button.Pressed, "#search-button")
    def _on_search_button(self) -> None:
        self._start_search_now()

    @on(Button.Pressed, "#install-button")
    def _on_install_button(self) -> None:
        if self._current_search_pkg is not None:
            self._start_install(self._current_search_pkg)

    @on(Button.Pressed, "#copy-link-button")
    def _on_copy_link(self) -> None:
        pkg = self._current_search_pkg
        if pkg is None:
            return
        link = pkg.url or str(pkg.extra.get("package_page") or "")
        if not link:
            return
        self.copy_to_clipboard(link)
        self.notify(f"Copied {link}", title="Source link", timeout=3)

    @on(Chip.Toggled)
    def _on_chip_toggled(self, event: Chip.Toggled) -> None:
        chip = event.control
        if chip is None:
            return
        if event.backend_id.startswith("cat:"):
            chosen = event.backend_id.split(":", 1)[1]
            for sibling in self.query("#category-chips Chip"):
                sibling.set_active(sibling is chip)
            self._category_filter = chosen
            if self._current_query:
                self._render_search_results(final=True, query=self._current_query)
                self._set_final_search_status(
                    elapsed=self._last_search_elapsed,
                    errors=self._last_search_errors,
                    sources=len([b for b in self.backends if b.id in self._enabled_backends]),
                )
            return
        if chip.active:
            self._enabled_backends.add(event.backend_id)
        else:
            self._enabled_backends.discard(event.backend_id)
        if self._current_query:
            self._start_search_now()

    # ----------------------------------------------------------------- flows

    def _run_flow(self, coro) -> None:
        if self._flow_active:
            coro.close()
            self.notify("An operation is already in progress.", severity="warning")
            return
        self._flow_active = True
        self.run_worker(self._wrap_flow(coro), group="flow")

    async def _wrap_flow(self, coro) -> None:
        try:
            await coro
        except Exception as exc:  # pragma: no cover - defensive UI guard
            self.notify(f"Unexpected error: {exc}", title="Error", severity="error", timeout=8)
        finally:
            self._flow_active = False

    async def _ensure_sudo(self, command: Command) -> bool:
        if not command.sudo:
            return True
        if await self.sudo.has_cached():
            return True
        result = await self.push_screen_wait(PasswordScreen(command.display, self.sudo))
        return bool(result)

    def _confirm_body(self, pkg: Package, backend: Backend, action: str) -> RenderableType:
        text = Text()
        text.append(pkg.name, style=f"bold {P['text']}")
        if pkg.version:
            text.append(f"  {pkg.version}", style=P["muted"])
        text.append("\n")
        text.append(f"{backend.label}  ·  {pkg.source or 'unknown source'}", style=P["muted"])
        if pkg.description:
            text.append("\n" + _short(pkg.description, 150), style=P["text"])
        if action == "Install" and pkg.installed and pkg.installed_version:
            text.append(f"\nAlready installed ({pkg.installed_version}) — this will reinstall or upgrade it.", style=P["amber"])
        return text

    def _start_install(self, pkg: Package) -> None:
        backend = self._backend_map.get(pkg.backend)
        if backend is None:
            return
        if backend.is_demo:
            self.notify(
                "This package comes from a demo source, so installing is disabled. "
                "Run without --demo on a matching system to use it for real.",
                title="Demo source",
                severity="warning",
                timeout=6,
            )
            return
        try:
            command = backend.install_cmd(pkg)
        except NotImplementedError:
            self.notify("This source does not support installing.", severity="warning")
            return
        self._run_flow(self._install_flow(pkg, backend, command))

    async def _install_flow(self, pkg: Package, backend: Backend, command: Command) -> None:
        body = self._confirm_body(pkg, backend, "Install")
        confirmed = await self.push_screen_wait(
            ConfirmScreen(f"Install {pkg.name}?", body, [command], "Install")
        )
        if not confirmed:
            return
        if not await self._ensure_sudo(command):
            return
        code = await self.push_screen_wait(OperationScreen(f"Installing {pkg.name}…", [command], self.sudo))
        if code == 0:
            self._after_install(pkg)
            self.notify(f"{pkg.name} installed.", title="Success", timeout=4)
        elif code is not None:
            self.notify(f"Installing {pkg.name} failed (exit code {code}).", title="Failed", severity="error", timeout=6)

    def _start_remove(self, pkg: Package) -> None:
        backend = self._backend_map.get(pkg.backend)
        if backend is None:
            return
        if backend.is_demo:
            self.notify("This package comes from a demo source, so removing is disabled.", title="Demo source", severity="warning", timeout=5)
            return
        try:
            command = backend.remove_cmd(pkg)
        except NotImplementedError:
            self.notify("This source does not support removing.", severity="warning")
            return
        self._run_flow(self._remove_flow(pkg, backend, command))

    async def _remove_flow(self, pkg: Package, backend: Backend, command: Command) -> None:
        body = self._confirm_body(pkg, backend, "Remove")
        note = "This deletes the package from your system. Dependencies that are no longer needed may be removed too."
        confirmed = await self.push_screen_wait(
            ConfirmScreen(f"Remove {pkg.name}?", body, [command], "Remove", danger=True, note=note)
        )
        if not confirmed:
            return
        if not await self._ensure_sudo(command):
            return
        code = await self.push_screen_wait(OperationScreen(f"Removing {pkg.name}…", [command], self.sudo))
        if code == 0:
            self._after_remove(pkg)
            self.notify(f"{pkg.name} removed.", title="Success", timeout=4)
        elif code is not None:
            self.notify(f"Removing {pkg.name} failed (exit code {code}).", title="Failed", severity="error", timeout=6)

    def _start_upgrade(self, upd: Update) -> None:
        backend = self._backend_map.get(upd.backend)
        if backend is None:
            return
        if backend.is_demo:
            self.notify("This update comes from a demo source, so upgrading is disabled.", title="Demo source", severity="warning", timeout=5)
            return
        command = backend.update_cmd(upd)
        self._run_flow(self._upgrade_flow(upd, backend, command))

    def _update_body(self, upd: Update, backend: Backend, count: int = 1) -> RenderableType:
        text = Text()
        text.append(upd.name, style=f"bold {P['text']}")
        if upd.current_version or upd.new_version:
            text.append("\n")
            text.append(upd.current_version or "?", style=P["muted"])
            text.append("  →  ", style=P["accent"])
            text.append(upd.new_version or "?", style=f"bold {P['green']}")
        text.append("\n")
        text.append(f"{backend.label}  ·  {upd.source or 'unknown source'}", style=P["muted"])
        if count > 1:
            text.append(f"\n{count} packages will be upgraded.", style=P["text"])
        return text

    async def _upgrade_flow(self, upd: Update, backend: Backend, command: Command) -> None:
        body = self._update_body(upd, backend)
        confirmed = await self.push_screen_wait(
            ConfirmScreen(f"Upgrade {upd.name}?", body, [command], "Upgrade")
        )
        if not confirmed:
            return
        if not await self._ensure_sudo(command):
            return
        code = await self.push_screen_wait(OperationScreen(f"Upgrading {upd.name}…", [command], self.sudo))
        if code == 0:
            self._after_upgrade(upd)
            self.notify(f"{upd.name} upgraded.", title="Success", timeout=4)
        elif code is not None:
            self.notify(f"Upgrading {upd.name} failed (exit code {code}).", title="Failed", severity="error", timeout=6)

    def _start_upgrade_all(self) -> None:
        if not self._updates:
            self.notify("There is nothing to upgrade.", severity="information", timeout=3)
            return
        commands: list[Command] = []
        skipped_demo = 0
        count = 0
        for backend in self.backends:
            backend_updates = [upd for upd in self._updates if upd.backend == backend.id]
            if not backend_updates:
                continue
            if backend.is_demo:
                skipped_demo += len(backend_updates)
                continue
            cmd = backend.upgrade_all_cmd()
            if cmd is not None:
                commands.append(cmd)
                count += len(backend_updates)
            else:
                for upd in backend_updates:
                    try:
                        commands.append(backend.update_cmd(upd))
                        count += 1
                    except NotImplementedError:
                        continue
        if not commands:
            message = "Only demo updates are available — run without --demo to upgrade for real."
            self.notify(message, title="Demo source", severity="warning" if skipped_demo else "information", timeout=5)
            return
        text = Text()
        text.append(f"{count} package{'s' if count != 1 else ''} will be upgraded.", style=f"bold {P['text']}")
        text.append("\nLinuxHub runs one upgrade command per source.", style=P["muted"])
        if skipped_demo:
            text.append(f"\n{skipped_demo} demo update{'s' if skipped_demo != 1 else ''} will be skipped.", style=P["violet"])
        note = "Commands run one after another; if one fails the remaining ones are skipped."
        self._run_flow(self._upgrade_all_flow(text, commands, note, count))

    async def _upgrade_all_flow(self, body: RenderableType, commands: list[Command], note: str, count: int) -> None:
        confirmed = await self.push_screen_wait(
            ConfirmScreen(f"Upgrade all packages? ({count})", body, commands, "Upgrade All", note=note)
        )
        if not confirmed:
            return
        needs_sudo = any(command.sudo for command in commands)
        if needs_sudo and not await self._ensure_sudo(commands[0]):
            return
        code = await self.push_screen_wait(OperationScreen("Upgrading packages…", commands, self.sudo))
        if code == 0:
            self._after_upgrade_all()
            self.notify("All packages upgraded.", title="Success", timeout=4)
        elif code is not None:
            self.notify(f"Upgrade failed (exit code {code}).", title="Failed", severity="error", timeout=6)

    # ------------------------------------------------------------ after actions

    def _match_search_installed(self, name: str, backend_id: str, installed: bool) -> None:
        def same(item: Package) -> bool:
            if item.name != name:
                return False
            if item.backend == backend_id:
                return True
            # pacman and AUR share the same installed package database on Arch.
            return {item.backend, backend_id} <= {"pacman", "aur"}

        for index, item in enumerate(self._search_results):
            if same(item):
                item.installed = installed
                item.installed_version = item.version if installed else ""
        for key, item in self._search_index.items():
            if same(item):
                item.installed = installed
                item.installed_version = item.version if installed else ""
                if key in self._detail_cache:
                    cached = self._detail_cache[key]
                    cached.installed = installed
                    cached.installed_version = item.version if installed else ""

    def _after_install(self, pkg: Package) -> None:
        self._detail_cache.clear()
        self._match_search_installed(pkg.name, pkg.backend, True)
        if self._search_results:
            self._render_search_results(final=True, query=self._current_query)
            self._set_final_search_status(
                elapsed=self._last_search_elapsed,
                errors=self._last_search_errors,
                sources=len([b for b in self.backends if b.id in self._enabled_backends]),
            )
        if self._current_search_pkg is not None and self._current_search_pkg.key in self._search_index:
            self._show_search_pkg(self._search_index[self._current_search_pkg.key])
        self._installed_loaded = False
        self._updates_loaded = False
        if self._tab_active() == "installed":
            self._reload_installed(show_loading=False)
        elif self._tab_active() == "updates":
            self._reload_updates(show_loading=False)

    def _after_remove(self, pkg: Package) -> None:
        self._detail_cache.clear()
        self._installed = [item for item in self._installed if not (item.name == pkg.name and item.backend == pkg.backend)]
        self._match_search_installed(pkg.name, pkg.backend, False)
        self._installed_loaded = True
        self._updates_loaded = False
        self._render_installed_table()
        self._set_details_message("installed-details", INSTALLED_DETAILS_EMPTY)
        self._current_installed_pkg = None
        self.query_one("#remove-button", Button).disabled = True
        self._reload_installed(show_loading=False)

    def _after_upgrade(self, upd: Update) -> None:
        self._detail_cache.clear()
        self._reload_updates(show_loading=False)
        self._installed_loaded = False
        if self._tab_active() == "installed":
            self._reload_installed(show_loading=False)

    def _after_upgrade_all(self) -> None:
        self._detail_cache.clear()
        self._reload_updates(show_loading=False)
        self._installed_loaded = False
        if self._tab_active() == "installed":
            self._reload_installed(show_loading=False)

    def _tab_active(self) -> str:
        try:
            tabs = self.query_one("#tabs", TabbedContent)
            return tabs.active or ""
        except Exception:
            return "search"

    # ---------------------------------------------------------------- installed

    @on(TabbedContent.TabActivated)
    def _on_tab_activated(self, event: TabbedContent.TabActivated) -> None:
        pane_id = event.pane.id if event.pane is not None else ""
        if pane_id == "search":
            try:
                self.query_one("#search-input", Input).focus()
            except Exception:
                pass
        elif pane_id == "installed":
            if not self._installed_loaded:
                self._reload_installed(show_loading=True)
            else:
                self.query_one("#installed-filter", Input).focus()
        elif pane_id == "updates":
            if not self._updates_loaded:
                self._reload_updates(show_loading=True)
            else:
                self.query_one("#updates-table", DataTable).focus()

    def _reload_installed(self, *, show_loading: bool) -> None:
        self._installed_seq += 1
        seq = self._installed_seq
        self.run_worker(self._reload_installed_worker(seq, show_loading), group="installed", exclusive=True)

    async def _reload_installed_worker(self, seq: int, show_loading: bool) -> None:
        started = time.monotonic()
        table = self.query_one("#installed-table", DataTable)
        empty = self.query_one("#installed-empty", Static)
        status = self.query_one("#installed-status", Static)
        if show_loading:
            table.display = False
            empty.display = True
            empty.update(Text("Loading installed packages…", style=P["muted"], justify="center"))
            status.update(Text("Loading installed packages from all sources…", style=P["muted"]))
            self._set_details_message("installed-details", INSTALLED_DETAILS_EMPTY)
            self.query_one("#remove-button", Button).disabled = True
            self._current_installed_pkg = None

        results: list[Package] = []
        errors: list[str] = []

        async def one(backend: Backend) -> None:
            try:
                found = await asyncio.wait_for(backend.list_installed(), timeout=self.INSTALLED_TIMEOUT)
            except asyncio.CancelledError:
                raise
            except asyncio.TimeoutError:
                found = []
                errors.append(f"{SHORT_LABELS.get(backend.id, backend.label)} timed out")
            except Exception as exc:
                found = []
                errors.append(f"{SHORT_LABELS.get(backend.id, backend.label)}: {exc}")
            if seq != self._installed_seq:
                return
            results.extend(found)

        tasks = [asyncio.create_task(one(backend)) for backend in self.backends]
        try:
            await asyncio.gather(*tasks)
        except asyncio.CancelledError:
            for task in tasks:
                task.cancel()
            raise
        if seq != self._installed_seq:
            return
        self._installed = sorted(results, key=lambda item: (item.name.casefold(), item.backend))
        self._installed_elapsed = time.monotonic() - started
        self._installed_errors = errors
        self._installed_loaded = True
        self._render_installed_table()

    def _installed_cells(self, pkg: Package) -> tuple:
        name = Text(pkg.name, style=f"bold {P['text']}")
        version = Text(pkg.version or "—", style=P["muted"])
        color = BACKEND_COLORS.get(pkg.backend, P["accent"])
        source = Text(pkg.source or pkg.backend, style=color)
        summary = Text(_short(pkg.description, 64) if pkg.description else "—", style=P["muted"] if pkg.description else P["dim"])
        return name, version, source, summary

    def _render_installed_table(self) -> None:
        table = self.query_one("#installed-table", DataTable)
        empty = self.query_one("#installed-empty", Static)
        status = self.query_one("#installed-status", Static)
        filter_input = self.query_one("#installed-filter", Input)
        needle = filter_input.value.strip().casefold()
        items = [
            pkg
            for pkg in self._installed
            if not needle
            or needle in f"{pkg.name} {pkg.version} {pkg.source} {pkg.description}".casefold()
        ]
        table.clear()
        self._installed_index = {}
        self._current_installed_pkg = None
        self.query_one("#remove-button", Button).disabled = True
        for pkg in items:
            self._installed_index[pkg.key] = pkg
            try:
                table.add_row(*self._installed_cells(pkg), key=pkg.key)
            except Exception:
                self._installed_index.pop(pkg.key, None)
        if items:
            table.display = True
            empty.display = False
            table.move_cursor(row=0)
            first = items[0]
            self._show_installed_pkg(first)
        else:
            table.display = False
            empty.display = True
            if self._installed:
                empty.update(
                    Text(
                        f"No installed package matches “{filter_input.value.strip()}”.\nClear the filter to see all {len(self._installed)} packages.",
                        style=P["muted"],
                        justify="center",
                    )
                )
            else:
                empty.update(Text("No installed packages found in any source.", style=P["muted"], justify="center"))
            self._set_details_message("installed-details", INSTALLED_DETAILS_EMPTY)

        text = Text()
        total = len(self._installed)
        text.append(f"{total} package{'s' if total != 1 else ''} installed", style=f"bold {P['text'] if total else P['muted']}")
        if needle:
            text.append(f"  ·  showing {len(items)}", style=P["muted"])
        counts = Counter(SHORT_LABELS.get(pkg.backend, pkg.backend) for pkg in self._installed)
        if counts:
            text.append("  ·  " + "  ".join(f"{label} {count}" for label, count in counts.most_common()), style=P["muted"])
        text.append(f"  ·  {self._installed_elapsed:.2f}s", style=P["dim"])
        if self._installed_errors:
            text.append("   ⚠ " + "; ".join(self._installed_errors), style=P["amber"])
        status.update(text)

    def _show_installed_pkg(self, pkg: Package) -> None:
        self._current_installed_pkg = pkg
        self.query_one("#remove-button", Button).disabled = False
        cached = self._detail_cache.get(pkg.key)
        shown = cached if cached is not None else pkg
        self.query_one("#installed-details", DetailsPanel).show_package(
            shown, self._detail_label(pkg.backend), loading=cached is None
        )
        if cached is None:
            self.run_worker(self._details_worker(pkg, "installed"), group="details", exclusive=True)

    @on(Input.Changed, "#installed-filter")
    def _on_installed_filter_changed(self, event: Input.Changed) -> None:
        event.stop()
        if self._installed_loaded:
            self._render_installed_table()

    @on(DataTable.RowHighlighted, "#installed-table")
    def _on_installed_highlighted(self, event: DataTable.RowHighlighted) -> None:
        event.stop()
        pkg = self._installed_index.get(event.row_key.value)
        if pkg is None:
            return
        if self._current_installed_pkg is not None and self._current_installed_pkg.key == pkg.key:
            return
        self._show_installed_pkg(pkg)

    @on(DataTable.RowSelected, "#installed-table")
    def _on_installed_selected(self, event: DataTable.RowSelected) -> None:
        event.stop()
        pkg = self._installed_index.get(event.row_key.value) or self._current_installed_pkg
        if pkg is not None:
            self._start_remove(pkg)

    @on(Button.Pressed, "#remove-button")
    def _on_remove_button(self) -> None:
        if self._current_installed_pkg is not None:
            self._start_remove(self._current_installed_pkg)

    @on(Button.Pressed, "#installed-refresh")
    def _on_installed_refresh(self) -> None:
        self._reload_installed(show_loading=True)

    # ------------------------------------------------------------------ updates

    def _reload_updates(self, *, show_loading: bool) -> None:
        self._updates_seq += 1
        seq = self._updates_seq
        self.run_worker(self._reload_updates_worker(seq, show_loading), group="updates", exclusive=True)

    async def _reload_updates_worker(self, seq: int, show_loading: bool) -> None:
        started = time.monotonic()
        table = self.query_one("#updates-table", DataTable)
        empty = self.query_one("#updates-empty", Static)
        status = self.query_one("#updates-status", Static)
        summary = self.query_one("#updates-summary", Static)
        if show_loading:
            table.display = False
            empty.display = True
            empty.update(Text("Checking for updates…", style=P["muted"], justify="center"))
            summary.update(Text("Checking for updates…", style=P["muted"]))
            status.update(Text("Checking every source for upgrades…", style=P["muted"]))
            self.query_one("#upgrade-button", Button).disabled = True
            self.query_one("#upgrade-all-button", Button).disabled = True
            self._current_update = None

        results: list[Update] = []
        errors: list[str] = []

        async def one(backend: Backend) -> None:
            try:
                found = await asyncio.wait_for(backend.list_updates(), timeout=self.UPDATES_TIMEOUT)
            except asyncio.CancelledError:
                raise
            except asyncio.TimeoutError:
                found = []
                errors.append(f"{SHORT_LABELS.get(backend.id, backend.label)} timed out")
            except Exception as exc:
                found = []
                errors.append(f"{SHORT_LABELS.get(backend.id, backend.label)}: {exc}")
            if seq != self._updates_seq:
                return
            results.extend(found)

        tasks = [asyncio.create_task(one(backend)) for backend in self.backends]
        try:
            await asyncio.gather(*tasks)
        except asyncio.CancelledError:
            for task in tasks:
                task.cancel()
            raise
        if seq != self._updates_seq:
            return
        self._updates = sorted(results, key=lambda item: (item.name.casefold(), item.backend))
        self._updates_elapsed = time.monotonic() - started
        self._updates_errors = errors
        self._updates_loaded = True
        self._render_updates_table()

    def _update_cells(self, upd: Update) -> tuple:
        name = Text(upd.name, style=f"bold {P['text']}")
        current = Text(upd.current_version or "—", style=P["muted"])
        available = Text(upd.new_version or "—", style=f"bold {P['green']}")
        color = BACKEND_COLORS.get(upd.backend, P["accent"])
        source = Text(SHORT_LABELS.get(upd.backend, upd.backend), style=f"bold {color}")
        repo = Text(upd.source or "—", style=P["muted"] if upd.source else P["dim"])
        return name, current, available, source, repo

    def _render_updates_table(self) -> None:
        table = self.query_one("#updates-table", DataTable)
        empty = self.query_one("#updates-empty", Static)
        status = self.query_one("#updates-status", Static)
        summary = self.query_one("#updates-summary", Static)
        table.clear()
        self._updates_index = {}
        self._updates_order = []
        self._current_update = None
        for upd in self._updates:
            self._updates_index[upd.key] = upd
            self._updates_order.append(upd.key)
            try:
                table.add_row(*self._update_cells(upd), key=upd.key)
            except Exception:
                self._updates_index.pop(upd.key, None)
                self._updates_order.pop()
        if self._updates:
            table.display = True
            empty.display = False
            table.move_cursor(row=0)
            count = len(self._updates)
            summary.update(Text(f"↑ {count} update{'s' if count != 1 else ''} available", style=f"bold {P['text']}"))
            if self._current_update is None:
                self._current_update = self._updates[0]
                self._show_update_status(self._updates[0])
        else:
            table.display = False
            empty.display = True
            empty.update(self._updates_empty_renderable())
            summary.update(Text("✓ Everything is up to date", style=f"bold {P['green']}"))
            status.update(Text(UPDATES_HINT, style=P["dim"]))
        has_updates = bool(self._updates)
        self.query_one("#upgrade-button", Button).disabled = not has_updates
        self.query_one("#upgrade-all-button", Button).disabled = not has_updates

    def _updates_empty_renderable(self) -> RenderableType:
        group: list[RenderableType] = [
            Text("✓  Everything is up to date", style=f"bold {P['green']}", justify="center"),
            Text("No upgrades were found in the enabled sources.", style=P["muted"], justify="center"),
        ]
        if self._updates_errors:
            group.append(Text(""))
            for error in self._updates_errors:
                group.append(Text(f"⚠ {error}", style=P["amber"], justify="center"))
        return Group(*group)

    def _show_update_status(self, upd: Update) -> None:
        text = Text()
        color = BACKEND_COLORS.get(upd.backend, P["accent"])
        text.append(upd.name, style=f"bold {P['text']}")
        text.append(f"  {upd.current_version or '?'} → {upd.new_version or '?'}", style=P["muted"])
        text.append(f"   ·   {SHORT_LABELS.get(upd.backend, upd.backend)}", style=color)
        if upd.source:
            text.append(f"  ·  {upd.source}", style=P["dim"])
        text.append("      Enter upgrades  ·  a upgrades all", style=P["dim"])
        self.query_one("#updates-status", Static).update(text)

    @on(DataTable.RowHighlighted, "#updates-table")
    def _on_update_highlighted(self, event: DataTable.RowHighlighted) -> None:
        event.stop()
        upd = self._updates_index.get(event.row_key.value)
        if upd is None:
            return
        self._current_update = upd
        self._show_update_status(upd)

    @on(DataTable.RowSelected, "#updates-table")
    def _on_update_selected(self, event: DataTable.RowSelected) -> None:
        event.stop()
        upd = self._updates_index.get(event.row_key.value) or self._current_update
        if upd is not None:
            self._start_upgrade(upd)

    @on(Button.Pressed, "#upgrade-button")
    def _on_upgrade_button(self) -> None:
        if self._current_update is not None:
            self._start_upgrade(self._current_update)

    @on(Button.Pressed, "#upgrade-all-button")
    def _on_upgrade_all_button(self) -> None:
        self._start_upgrade_all()

    @on(Button.Pressed, "#updates-refresh")
    def _on_updates_refresh(self) -> None:
        self._reload_updates(show_loading=True)

    # ------------------------------------------------------------------ actions

    def action_switch_tab(self, tab: str) -> None:
        try:
            self.query_one("#tabs", TabbedContent).active = tab
        except Exception:
            pass

    def action_focus_search(self) -> None:
        self.action_switch_tab("search")
        try:
            self.query_one("#search-input", Input).focus()
        except Exception:
            pass

    def action_refresh(self) -> None:
        active = self._tab_active()
        if active == "installed":
            self._reload_installed(show_loading=True)
        elif active == "updates":
            self._reload_updates(show_loading=True)
        else:
            if self._current_query:
                self._start_search_now()
            else:
                self._render_search_idle()

    def action_upgrade_all(self) -> None:
        if self._tab_active() == "updates" and self._updates:
            self._start_upgrade_all()

    def action_help(self) -> None:
        self.push_screen(HelpScreen(self._help_content()))

    # --------------------------------------------------------------------- help

    def _help_content(self) -> RenderableType:
        parts: list[RenderableType] = []
        head = Text()
        head.append("◆ LinuxHub", style=f"bold {P['text']}")
        head.append(f"  v{__version__}", style=P["dim"])
        parts.append(head)
        parts.append(Text("Search once, install from anywhere — pacman, AUR, apt/dpkg, snap, dnf, zypper, flatpak, emerge, winget.", style=P["muted"]))
        parts.append(Text("Use the category chips under the source chips to filter results: Games, Utilities, WM's, Modelling (and Other).", style=P["muted"]))
        parts.append(Text(""))

        shortcuts = RichTable.grid(padding=(0, 2, 0, 0))
        shortcuts.add_column(no_wrap=True)
        shortcuts.add_column()
        rows = [
            ("Ctrl+1 / Ctrl+2 / Ctrl+3", "Switch between Search, Installed and Updates"),
            ("/", "Jump to the search box"),
            ("Enter", "Search: install  ·  Installed: remove  ·  Updates: upgrade"),
            ("a", "Updates tab: upgrade everything (also the Upgrade All button)"),
            ("y / Esc", "Confirm / cancel a dialog"),
            ("F5", "Refresh the current tab"),
            ("F1 or ?", "Show this help"),
            ("q", "Quit"),
        ]
        for key, description in rows:
            shortcuts.add_row(Text(key, style=f"bold {P['accent_soft']}"), Text(description, style=P["text"]))
        parts.append(shortcuts)
        parts.append(Text(""))

        sources = RichTable.grid(padding=(0, 2, 0, 0))
        sources.add_column(no_wrap=True)
        sources.add_column(no_wrap=True)
        sources.add_column()
        sources.add_row(
            Text("Source", style=f"bold {P['dim']}"),
            Text("Status", style=f"bold {P['dim']}"),
            Text("What it manages", style=f"bold {P['dim']}"),
        )
        for backend in self.backends:
            color = BACKEND_COLORS.get(backend.id, P["accent"])
            status = "demo (read-only)" if backend.is_demo else "available"
            sources.add_row(
                Text(backend.label, style=f"bold {color}"),
                Text(status, style=P["violet"] if backend.is_demo else P["green"]),
                Text(backend.description, style=P["muted"]),
            )
        parts.append(sources)
        parts.append(Text(""))
        parts.append(
            Text(
                "Every operation shows the exact command it will run and asks for confirmation first. "
                "Privileged commands use sudo; your password goes only to sudo and is never saved to disk.",
                style=P["muted"],
            )
        )
        parts.append(Text(""))
        footer = Text()
        footer.append("Detected: ", style=P["dim"])
        footer.append(self.distro.label, style=f"bold {P['accent_soft']}")
        footer.append(f"   ·   {GITHUB_URL}", style=f"underline {P['violet']} link {GITHUB_URL}")
        parts.append(footer)
        return Group(*parts)


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="linuxhub",
        description="LinuxHub — terminal package manager hub for Linux and Windows.",
    )
    parser.add_argument("query", nargs="?", default="", help="optional package name to search for on startup")
    parser.add_argument(
        "--demo",
        action="store_true",
        help="show sample results from every supported source (demo sources are read-only)",
    )
    parser.add_argument("--version", action="version", version=f"linuxhub {__version__}")
    parser.add_argument(
        "--check",
        action="store_true",
        help="print detected distribution and package managers, then exit",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    distro = detect_distro()
    if args.check:
        print(f"LinuxHub {__version__}")
        print(f"Distribution : {distro.label}  (id={distro.id}, family={distro.family})")
        backends = detect_backends(distro)
        if backends:
            print("Sources      :")
            for backend in backends:
                print(f"  - {backend.id:<8} {backend.label:<12} {backend.description}")
        else:
            print("Sources      : none detected (supported: pacman, AUR via yay/paru, apt/dpkg, snap, dnf, zypper, flatpak, winget)")
        return 0
    app = LinuxHubApp(demo=args.demo, prefill_query=args.query, distro=distro)
    app.run()
    return 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
