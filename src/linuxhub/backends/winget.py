"""winget backend - Windows Package Manager.

winget is only present on Windows, but every parser here is pure and unit
tested against captured output.  Column positions are taken from the table
header so names containing spaces keep working.
"""

from __future__ import annotations

import re
import shutil

from .. import proc
from ..models import Command, Package, Update
from ._parse import parse_columns_table, parse_key_values, strip_ansi
from .base import Backend, BackendError, rank_packages

_KNOWN_HEADERS = ["Name", "Id", "Version", "Available", "Match", "Source"]
_FOUND_RE = re.compile(r"^Found\s+(?P<name>.+?)\s+\[(?P<id>[^\]]+)\]\s*$", re.MULTILINE)


def _clean(text: str) -> str:
    # Progress spinners arrive with carriage returns and ANSI sequences.
    return strip_ansi(text).replace("\r\n", "\n").replace("\r", "\n")


def parse_winget_table(text: str) -> list[dict[str, str]]:
    return parse_columns_table(_clean(text), _KNOWN_HEADERS, first="Name")


def parse_winget_search(text: str) -> list[Package]:
    """Parse ``winget search`` table rows into packages (name is the package Id)."""
    packages: list[Package] = []
    for row in parse_winget_table(text):
        identifier = (row.get("Id") or "").strip()
        display_name = (row.get("Name") or "").strip()
        if not identifier and not display_name:
            continue
        source = (row.get("Source") or "winget").strip() or "winget"
        packages.append(
            Package(
                backend="winget",
                name=identifier or display_name,
                version=(row.get("Version") or "").strip(),
                source=source,
                extra={"display_name": display_name or identifier, "match": (row.get("Match") or "").strip()},
            )
        )
    return packages


def parse_winget_show(text: str) -> Package | None:
    """Parse ``winget show --id X`` output."""
    cleaned = _clean(text)
    found = _FOUND_RE.search(cleaned)
    identifier = ""
    display_name = ""
    if found:
        display_name = found.group("name").strip()
        identifier = found.group("id").strip()
    # Drop the "Found ..." line so key/value parsing starts at "Version:".
    body = _FOUND_RE.sub("", cleaned, count=1).strip()
    fields = parse_key_values(body)
    version = fields.get("Version", "")
    if not identifier:
        identifier = fields.get("Package Identifier") or fields.get("Id") or display_name
    if not identifier:
        return None
    author = fields.get("Author") or fields.get("Publisher", "")
    homepage = fields.get("Homepage") or fields.get("Publisher Url", "")
    description = fields.get("Description", "") or fields.get("Short Description", "")
    if not display_name:
        display_name = identifier
    return Package(
        backend="winget",
        name=identifier,
        version=version,
        description=" ".join(description.split()),
        author=author,
        url=homepage,
        source=fields.get("Source", "winget") or "winget",
        extra={"display_name": display_name, "fields": fields},
    )


def parse_winget_list(text: str) -> list[Package]:
    """Parse ``winget list`` rows into installed packages."""
    packages: list[Package] = []
    seen: set[str] = set()
    for row in parse_winget_table(text):
        display_name = (row.get("Name") or "").strip()
        identifier = (row.get("Id") or "").strip()
        key = identifier or display_name
        if not key or key in seen:
            continue
        seen.add(key)
        version = (row.get("Version") or "").strip()
        available = (row.get("Available") or "").strip()
        source = (row.get("Source") or "winget").strip() or "winget"
        extra = {"display_name": display_name or identifier}
        if available:
            extra["available"] = available
        packages.append(
            Package(
                backend="winget",
                name=key,
                version=version,
                installed=True,
                installed_version=version,
                source=source,
                extra=extra,
            )
        )
    return packages


def parse_winget_upgrades(text: str) -> list[Update]:
    """Parse ``winget upgrade`` rows into updates."""
    updates: list[Update] = []
    seen: set[str] = set()
    for row in parse_winget_table(text):
        display_name = (row.get("Name") or "").strip()
        identifier = (row.get("Id") or "").strip() or display_name
        if not identifier or identifier in seen:
            continue
        current = (row.get("Version") or "").strip()
        available = (row.get("Available") or "").strip()
        source = (row.get("Source") or "winget").strip() or "winget"
        if not available:
            continue
        seen.add(identifier)
        updates.append(
            Update(
                backend="winget",
                name=identifier,
                current_version=current,
                new_version=available,
                source=source,
            )
        )
    return updates


class WingetBackend(Backend):
    id = "winget"
    label = "winget"
    description = "Windows Package Manager"

    @classmethod
    def available(cls) -> bool:
        return shutil.which("winget") is not None

    async def search(self, query: str) -> list[Package]:
        if not query.strip():
            return []
        result = await proc.run(
            [
                "winget",
                "search",
                "--query",
                query,
                "--source",
                "winget",
                "--accept-source-agreements",
                "--disable-interactivity",
            ],
            timeout=60,
            c_locale=False,
        )
        if result.returncode != 0 and not result.stdout.strip():
            message = (result.stderr or result.stdout).strip()
            if message:
                raise BackendError(message.splitlines()[-1])
            return []
        return rank_packages(parse_winget_search(result.stdout), query, limit=80)

    async def info(self, pkg: Package) -> Package:
        result = await proc.run(
            [
                "winget",
                "show",
                "--id",
                pkg.name,
                "--exact",
                "--accept-source-agreements",
                "--disable-interactivity",
            ],
            timeout=60,
            c_locale=False,
        )
        parsed = parse_winget_show(result.stdout) if result.ok else None
        if parsed is None:
            return pkg
        parsed.installed = pkg.installed
        parsed.installed_version = pkg.installed_version
        display_name = pkg.extra.get("display_name")
        if display_name:
            parsed.extra["display_name"] = display_name
        return parsed

    def install_cmd(self, pkg: Package) -> Command:
        return Command(
            [
                "winget",
                "install",
                "--id",
                pkg.name,
                "--exact",
                "--accept-package-agreements",
                "--accept-source-agreements",
                "--disable-interactivity",
            ],
            sudo=False,
        )

    def remove_cmd(self, pkg: Package) -> Command:
        return Command(
            ["winget", "uninstall", "--id", pkg.name, "--exact", "--disable-interactivity"],
            sudo=False,
        )

    def update_cmd(self, upd: Update) -> Command:
        return Command(
            [
                "winget",
                "upgrade",
                "--id",
                upd.name,
                "--exact",
                "--accept-package-agreements",
                "--accept-source-agreements",
                "--disable-interactivity",
            ],
            sudo=False,
        )

    def upgrade_all_cmd(self) -> Command | None:
        return Command(
            [
                "winget",
                "upgrade",
                "--all",
                "--accept-package-agreements",
                "--accept-source-agreements",
                "--disable-interactivity",
            ],
            sudo=False,
        )

    async def list_installed(self) -> list[Package]:
        result = await proc.run(
            ["winget", "list", "--accept-source-agreements", "--disable-interactivity"],
            timeout=90,
            c_locale=False,
        )
        if not result.ok:
            return []
        return parse_winget_list(result.stdout)

    async def list_updates(self) -> list[Update]:
        result = await proc.run(
            ["winget", "upgrade", "--accept-source-agreements", "--disable-interactivity"],
            timeout=120,
            c_locale=False,
        )
        if not result.stdout.strip():
            return []
        return parse_winget_upgrades(result.stdout)
