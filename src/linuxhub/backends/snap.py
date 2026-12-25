"""Snap backend — snapd store (Ubuntu, Mint, Fedora, ...)."""

from __future__ import annotations

import re
import shutil

from .. import proc
from ..models import Command, Package, Update
from ._parse import parse_columns_table, parse_fixed_table
from .base import Backend, BackendError, rank_packages

_FIND_HEADERS = ["Name", "Version", "Publisher", "Notes", "Summary"]
_LIST_HEADERS = ["Name", "Version", "Rev", "Tracking", "Publisher", "Notes"]
_REFRESH_HEADERS = ["Name", "Version", "Rev", "Channel", "Publisher", "Notes"]
_TOP_KEY = re.compile(r"^([a-z][a-z0-9-]*):\s*(.*)$")


def parse_snap_find(text: str) -> list[Package]:
    """Parse ``snap find`` table output."""
    rows = parse_fixed_table(text, _FIND_HEADERS)
    packages: list[Package] = []
    for row in rows:
        name = row.get("Name", "").strip()
        if not name or name == "Name" or " " in name:
            continue
        packages.append(
            Package(
                backend="snap",
                name=name,
                version=row.get("Version", ""),
                description=row.get("Summary", ""),
                source="snap",
                author=row.get("Publisher", ""),
                extra={"notes": row.get("Notes", "")},
            )
        )
    return packages


def parse_snap_info(text: str) -> dict[str, str]:
    """Parse the YAML-ish ``snap info`` output into top-level fields."""
    fields: dict[str, str] = {}
    current: str | None = None
    for raw in text.splitlines():
        if not raw.strip():
            continue
        if raw[0].isspace():
            if current is not None:
                addition = raw.strip()
                existing = fields[current]
                fields[current] = f"{existing}\n{addition}" if existing else addition
            continue
        match = _TOP_KEY.match(raw)
        if not match:
            current = None
            continue
        key, value = match.group(1), match.group(2).strip()
        fields[key] = value
        current = key
    return fields


def parse_snap_list(text: str) -> list[Package]:
    """Parse ``snap list`` output."""
    rows = parse_columns_table(text, _LIST_HEADERS)
    packages: list[Package] = []
    for row in rows:
        name = row.get("Name", "").strip()
        if not name or name == "Name" or " " in name:
            continue
        packages.append(
            Package(
                backend="snap",
                name=name,
                version=row.get("Version", ""),
                source=row.get("Tracking", "") or "snap",
                author=row.get("Publisher", ""),
                installed=True,
                installed_version=row.get("Version", ""),
                extra={"rev": row.get("Rev", ""), "notes": row.get("Notes", "")},
            )
        )
    return packages


def parse_snap_refresh_list(text: str) -> list[tuple[str, str]]:
    """Parse ``snap refresh --list`` into ``(name, new_version)`` pairs."""
    rows = parse_columns_table(text, _REFRESH_HEADERS)
    updates: list[tuple[str, str]] = []
    for row in rows:
        name = row.get("Name", "").strip()
        if not name or name == "Name" or " " in name:
            continue
        updates.append((name, row.get("Version", "")))
    return updates


class SnapBackend(Backend):
    id = "snap"
    label = "snap"
    description = "Snap Store (snapd)"

    @classmethod
    def available(cls) -> bool:
        return shutil.which("snap") is not None

    async def _installed_versions(self) -> dict[str, str]:
        result = await proc.run(["snap", "list"], timeout=20)
        if not result.ok:
            return {}
        return {pkg.name: pkg.version for pkg in parse_snap_list(result.stdout)}

    async def search(self, query: str) -> list[Package]:
        result = await proc.run(["snap", "find", query], timeout=40)
        if result.returncode != 0:
            message = (result.stderr or result.stdout).strip()
            if "no matching snaps" in message.lower():
                return []
            if message:
                raise BackendError(message.splitlines()[-1])
            return []
        packages = rank_packages(parse_snap_find(result.stdout), query, limit=50)
        if packages:
            installed = await self._installed_versions()
            for pkg in packages:
                if pkg.name in installed:
                    pkg.installed = True
                    pkg.installed_version = installed[pkg.name]
        return packages

    async def info(self, pkg: Package) -> Package:
        result = await proc.run(["snap", "info", pkg.name], timeout=25)
        if not result.ok:
            return pkg
        fields = parse_snap_info(result.stdout)
        if not fields:
            return pkg
        description = fields.get("description", "") or pkg.description
        enriched = Package(
            backend="snap",
            name=fields.get("name", pkg.name),
            version=pkg.version,
            description=description,
            source="snap",
            author=fields.get("publisher", "") or pkg.author,
            url=fields.get("store-url", "") or fields.get("contact", "") or pkg.url,
            installed=pkg.installed or bool(fields.get("installed")),
            installed_version=pkg.installed_version,
            extra={
                **pkg.extra,
                "snap_id": fields.get("snap-id", ""),
                "license": fields.get("license", ""),
                "contact": fields.get("contact", ""),
                "package_page": f"https://snapcraft.io/{pkg.name}",
            },
        )
        if fields.get("installed"):
            enriched.installed = True
            match = re.match(r"(\S+)", fields["installed"])
            if match and not enriched.installed_version:
                enriched.installed_version = match.group(1)
        return enriched

    def install_cmd(self, pkg: Package) -> Command:
        return Command(["snap", "install", pkg.name], sudo=True)

    def remove_cmd(self, pkg: Package) -> Command:
        return Command(["snap", "remove", pkg.name], sudo=True)

    def update_cmd(self, upd: Update) -> Command:
        return Command(["snap", "refresh", upd.name], sudo=True)

    def upgrade_all_cmd(self) -> Command | None:
        return Command(["snap", "refresh"], sudo=True)

    async def list_installed(self) -> list[Package]:
        result = await proc.run(["snap", "list"], timeout=25)
        if not result.ok:
            return []
        return parse_snap_list(result.stdout)

    async def list_updates(self) -> list[Update]:
        result = await proc.run(["snap", "refresh", "--list"], timeout=45)
        if not result.ok or not result.stdout.strip():
            return []
        refreshed = parse_snap_refresh_list(result.stdout)
        if not refreshed:
            return []
        current = await self._installed_versions()
        return [
            Update(
                backend="snap",
                name=name,
                current_version=current.get(name, ""),
                new_version=version,
                source="snap",
            )
            for name, version in refreshed
        ]
