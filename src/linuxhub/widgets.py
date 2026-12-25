"""Reusable Textual widgets and Rich renderables for LinuxHub."""

from __future__ import annotations

from rich.console import Group, RenderableType
from rich.rule import Rule
from rich.table import Table
from rich.text import Text
from textual.app import ComposeResult
from textual.containers import VerticalScroll
from textual.message import Message
from textual.widgets import Static

from .backends._parse import epoch_to_date
from .distro import Distro
from .models import Package
from .theme import PALETTE as P

_LOGO_LINES = [
    "  ██╗     ██╗███╗   ██╗██╗   ██╗██╗  ██╗██╗  ██╗██╗   ██╗██████╗ ",
    "  ██║     ██║████╗  ██║██║   ██║╚██╗██╔╝██║  ██║██║   ██║██╔══██╗",
    "  ██║     ██║██╔██╗ ██║██║   ██║ ╚███╔╝ ███████║██║   ██║██████╔╝",
    "  ██║     ██║██║╚██╗██║██║   ██║ ██╔██╗ ██╔══██║██║   ██║██╔══██╗",
    "  ███████╗██║██║ ╚████║╚██████╔╝██╔╝ ██╗██║  ██║╚██████╔╝██████╔╝",
    "  ╚══════╝╚═╝╚═╝  ╚═══╝ ╚═════╝ ╚═╝  ╚═╝╚═╝  ╚═╝ ╚═════╝ ╚═════╝ ",
]
_LOGO_COLORS = ("#38bdf8", "#4cc3f9", "#65c7f7", "#86b9f5", "#a78bfa", "#c084fc")


def render_logo() -> Text:
    """Gradient coloured block-letter logo."""
    text = Text(justify="center")
    for line, color in zip(_LOGO_LINES, _LOGO_COLORS):
        text.append(line + "\n", style=f"bold {color}")
    return text


def _link(url: str) -> Text:
    safe = url.replace(" ", "%20")
    return Text(url, style=f"underline {P['accent_soft']} link {safe}")


def _muted(value: str) -> Text:
    return Text(value or "—", style=P["muted"] if value else P["dim"])


def _add_row(grid: Table, label: str, value: RenderableType | str) -> None:
    grid.add_row(Text(label, style=P["dim"]), value if not isinstance(value, str) else Text(value, style=P["text"]))


def render_package_details(pkg: Package, backend_label: str, loading: bool = False) -> RenderableType:
    """Build the detail card shown on the right of Search / Installed."""
    out: list[RenderableType] = []
    extra = pkg.extra or {}

    title = Text()
    title.append(pkg.name, style=f"bold {P['text']}")
    if pkg.name != extra.get("display_name") and extra.get("display_name") and pkg.backend in ("flatpak", "winget"):
        title.append(f"  {extra['display_name']}", style=f"bold {P['muted']}")
    out.append(title)

    badges = Text()
    badges.append(f" {backend_label} ", style=f"bold {P['bg']} on {P['accent']}")
    if pkg.installed:
        badges.append("  ")
        version = f" {pkg.installed_version}" if pkg.installed_version else ""
        badges.append(f" ✓ installed{version} ", style=f"bold {P['bg']} on {P['green']}")
    if extra.get("demo"):
        badges.append("  ")
        badges.append(" demo data ", style=f"bold {P['bg']} on {P['violet']}")
    if loading:
        badges.append("  ")
        badges.append(" fetching details…", style=f"italic {P['muted']}")
    out.append(badges)
    out.append(Text(""))

    summary = str(extra.get("summary") or "").strip()
    body = pkg.description.strip()
    if not summary and body:
        summary = body.splitlines()[0]
    if summary:
        out.append(Text(summary, style=f"italic {P['muted']}"))
        out.append(Text(""))

    grid = Table.grid(padding=(0, 1, 0, 0))
    grid.add_column(no_wrap=True)
    version_text = Text(pkg.version or "—", style=P["text"] if pkg.version else P["dim"])
    if pkg.installed and pkg.installed_version and pkg.installed_version != pkg.version:
        version_text.append(f"   (installed: {pkg.installed_version})", style=P["amber"])
    category = str(extra.get("category") or "")
    if not category:
        from .categories import categorize

        category = categorize(pkg.name, pkg.description)
    _add_row(grid, "Version", version_text)
    _add_row(grid, "Category", Text(category, style=P["accent_soft"]))
    _add_row(grid, "Source", Text(pkg.source or "—", style=P["text"] if pkg.source else P["dim"]))
    _add_row(grid, "Author", Text(pkg.author, style=P["text"]) if pkg.author else _muted(""))
    if pkg.url:
        _add_row(grid, "Upstream", _link(pkg.url))
    else:
        _add_row(grid, "Upstream", _muted(""))
    page = str(extra.get("package_page") or "")
    if page and page != pkg.url:
        _add_row(grid, "Page", _link(page))

    if pkg.backend == "aur":
        popularity = Text(f"{pkg.popularity:.2f}", style=P["text"])
        popularity.append(f"  ·  {pkg.votes} votes", style=P["muted"])
        _add_row(grid, "Popularity", popularity)
        updated = epoch_to_date(extra.get("last_modified"))
        if updated:
            _add_row(grid, "Updated", Text(updated, style=P["text"]))
        if extra.get("out_of_date"):
            flagged = epoch_to_date(extra.get("out_of_date"))
            _add_row(grid, "Flagged", Text(f"out of date{' since ' + flagged if flagged else ''}", style=P["amber"]))
    if pkg.backend == "pacman":
        if extra.get("licenses"):
            _add_row(grid, "Licenses", Text(str(extra["licenses"]), style=P["text"]))
        sizes = []
        if extra.get("download_size"):
            sizes.append(f"download {extra['download_size']}")
        if extra.get("installed_size"):
            sizes.append(f"installed {extra['installed_size']}")
        if sizes:
            _add_row(grid, "Size", Text("  ·  ".join(sizes), style=P["muted"]))
    if pkg.backend == "apt":
        section = str(extra.get("section") or "")
        if section:
            _add_row(grid, "Section", Text(section, style=P["text"]))
        size = str(extra.get("installed_size") or "")
        if size.isdigit():
            from .backends._parse import human_size

            _add_row(grid, "Size", Text(human_size(int(size) * 1024), style=P["muted"]))
    if pkg.backend == "flatpak" and extra.get("license"):
        _add_row(grid, "License", Text(str(extra["license"]), style=P["text"]))
    if pkg.backend in ("winget", "dnf", "zypper"):
        if extra.get("publisher"):
            _add_row(grid, "Publisher", Text(str(extra["publisher"]), style=P["text"]))
        if extra.get("license"):
            _add_row(grid, "License", Text(str(extra["license"]), style=P["text"]))
    if pkg.backend == "snap":
        notes = str(extra.get("notes") or "")
        if notes and notes != "-":
            _add_row(grid, "Notes", Text(notes, style=P["text"]))
        if extra.get("license"):
            _add_row(grid, "License", Text(str(extra["license"]), style=P["text"])) 
    depends = str(extra.get("depends") or "").strip()
    if depends and depends not in ("None",):
        deps = depends.split()
        shown = ", ".join(deps[:6]) + (f"  +{len(deps) - 6} more" if len(deps) > 6 else "")
        _add_row(grid, "Depends", Text(shown, style=P["muted"]))
    out.append(grid)

    description = body
    long_description = str(extra.get("long_description") or "").strip()
    if long_description:
        description = long_description
    if description and description != summary:
        out.append(Text(""))
        out.append(Rule(style=P["border"], characters="─"))
        out.append(Text("DESCRIPTION", style=f"bold {P['dim']}"))
        if len(description) > 1400:
            description = description[:1400].rstrip() + " …"
        out.append(Text(description, style=P["text"]))
    return Group(*out)


def render_welcome(distro: Distro, backend_labels: list[str], demo: bool = False) -> RenderableType:
    """Empty-state shown on the Search tab before the first query."""
    parts: list[RenderableType] = [render_logo(), Text("")]
    tagline = Text(justify="center")
    tagline.append("Package manager hub for Linux & Windows", style=f"bold {P['text']}")
    parts.append(tagline)
    parts.append(Text(""))

    env = Text(justify="center")
    env.append(distro.label, style=f"bold {P['accent']}")
    if backend_labels:
        env.append("   ·   ", style=P["dim"])
        env.append("  ".join(backend_labels), style=P["muted"])
    parts.append(env)
    if demo:
        parts.append(Text("demo mode — sample data for missing sources", style=f"italic {P['violet']}", justify="center"))
    parts.append(Text(""))
    parts.append(
        Text(
            "Type a package name above to search every source at once.\n"
            "Highlight a result to see its author, source link and description.",
            style=P["muted"],
            justify="center",
        )
    )
    parts.append(Text(""))
    shortcuts = Text(justify="center")
    for key, label in (
        ("Enter", "install"),
        ("Ctrl+2", "installed"),
        ("Ctrl+3", "updates"),
        ("F1", "help"),
    ):
        shortcuts.append(f" {key} ", style=f"bold {P['text']} on {P['panel_hi']}")
        shortcuts.append(f" {label}    ", style=P["muted"])
    parts.append(shortcuts)
    return Group(*parts)


class DetailsPanel(VerticalScroll):
    """Scrollable card that renders details of the highlighted package."""

    can_focus = False

    def compose(self) -> ComposeResult:
        yield Static(classes="details-body")

    def _body(self) -> Static:
        return self.query_one(".details-body", Static)

    def show_message(self, message: str | Text | RenderableType) -> None:
        self._body().update(Text(message, style=P["dim"]) if isinstance(message, str) else message)

    def show_package(self, pkg: Package, backend_label: str, loading: bool = False) -> None:
        self._body().update(render_package_details(pkg, backend_label, loading=loading))


class Chip(Static):
    """Clickable toggle used to include/exclude a backend from searches."""

    class Toggled(Message):
        def __init__(self, chip: "Chip", backend_id: str) -> None:
            self.chip = chip
            self.backend_id = backend_id
            super().__init__()

        @property
        def control(self) -> "Chip":
            return self.chip

    def __init__(self, backend_id: str, label: str, *, active: bool = True, demo: bool = False) -> None:
        super().__init__()
        self.backend_id = backend_id
        self._label = label
        self._active = active
        self._demo = demo

    def on_mount(self) -> None:
        self._sync()

    @property
    def active(self) -> bool:
        return self._active

    def set_active(self, active: bool) -> None:
        self._active = active
        self._sync()

    def _sync(self) -> None:
        self.set_class(self._active, "on")
        text = Text()
        text.append("● " if self._active else "○ ", style=P["accent"] if self._active else P["dim"])
        text.append(self._label, style=P["text"] if self._active else P["muted"])
        if self._demo:
            text.append(" demo", style=f"italic {P['violet']}")
        self.update(text)

    def on_click(self) -> None:
        self._active = not self._active
        self._sync()
        self.post_message(Chip.Toggled(self, self.backend_id))
