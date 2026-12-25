"""zypper backend — openSUSE and SUSE Linux Enterprise."""

from __future__ import annotations

import shutil

from .. import proc
from ..models import Command, Package, Update
from ._parse import parse_key_values, parse_pipe_table
from .base import Backend, BackendError, rank_packages


def parse_zypper_search(text: str) -> list[Package]:
    """Parse ``zypper search`` output (``S | Name | Summary | Type``)."""
    rows = parse_pipe_table(text, ["S", "Name", "Summary", "Type"])
    packages: list[Package] = []
    for row in rows:
        name = row.get("name", "").strip()
        pkg_type = row.get("type", "").strip().lower()
        if not name or name.lower() == "name" or " " in name:
            continue
        if pkg_type and pkg_type != "package":
            continue
        status = row.get("s", "").strip().lower()
        packages.append(
            Package(
                backend="zypper",
                name=name,
                description=row.get("summary", "").strip(),
                source="zypper",
                installed=status.startswith("i"),
                extra={"type": pkg_type},
            )
        )
    return packages


def parse_zypper_info(text: str) -> Package | None:
    """Parse ``zypper info`` field output."""
    fields = parse_key_values(text)
    name = fields.get("Name")
    if not name:
        return None
    return Package(
        backend="zypper",
        name=name,
        version=fields.get("Version", ""),
        description=fields.get("Description", "") or fields.get("Summary", ""),
        source=fields.get("Repository", "") or "zypper",
        author=fields.get("Maintainer", "") or fields.get("Packager", ""),
        url=fields.get("URL", ""),
        extra={
            "summary": fields.get("Summary", ""),
            "arch": fields.get("Architecture", "") or fields.get("Arch", ""),
            "license": fields.get("License", ""),
        },
    )


def parse_zypper_installed(text: str) -> list[Package]:
    """Parse ``zypper search -i -s`` output."""
    rows = parse_pipe_table(text, ["S", "Name", "Version", "Arch", "Repository"])
    packages: list[Package] = []
    for row in rows:
        status = row.get("s", "").strip().lower()
        name = row.get("name", "").strip()
        if not status.startswith("i") or not name or name.lower() == "name" or " " in name:
            continue
        version = row.get("version", "").strip()
        packages.append(
            Package(
                backend="zypper",
                name=name,
                version=version,
                source=row.get("repository", "").strip(),
                installed=True,
                installed_version=version,
                extra={"arch": row.get("arch", "").strip(), "type": row.get("type", "").strip()},
            )
        )
    return packages


def parse_zypper_updates(text: str) -> list[Update]:
    """Parse ``zypper list-updates`` output."""
    rows = parse_pipe_table(text, ["S", "Repository", "Name", "Current Version", "Available Version"])
    updates: list[Update] = []
    for row in rows:
        name = row.get("name", "").strip()
        if not name or name.lower() == "name" or " " in name:
            continue
        updates.append(
            Update(
                backend="zypper",
                name=name,
                current_version=row.get("current version", "").strip(),
                new_version=row.get("available version", "").strip(),
                source=row.get("repository", "").strip(),
            )
        )
    return updates


class ZypperBackend(Backend):
    id = "zypper"
    label = "zypper"
    description = "openSUSE / SUSE Linux Enterprise repositories"

    @classmethod
    def available(cls) -> bool:
        return shutil.which("zypper") is not None

    async def search(self, query: str) -> list[Package]:
        terms = [token for token in query.split() if token]
        if not terms:
            return []
        result = await proc.run(
            ["zypper", "--non-interactive", "--no-color", "search", *terms],
            timeout=45,
        )
        if result.returncode != 0:
            message = (result.stderr or result.stdout).strip()
            if message:
                raise BackendError(message.splitlines()[-1])
            return []
        return rank_packages(parse_zypper_search(result.stdout), query, limit=80)

    async def info(self, pkg: Package) -> Package:
        result = await proc.run(
            ["zypper", "--non-interactive", "--no-color", "info", pkg.name],
            timeout=30,
        )
        parsed = parse_zypper_info(result.stdout) if result.ok else None
        if parsed is None:
            return pkg
        parsed.installed = pkg.installed
        parsed.installed_version = pkg.installed_version
        parsed.extra["package_page"] = f"https://software.opensuse.org/package/{pkg.name}"
        return parsed

    def install_cmd(self, pkg: Package) -> Command:
        return Command(["zypper", "--non-interactive", "install", pkg.name], sudo=True)

    def remove_cmd(self, pkg: Package) -> Command:
        return Command(["zypper", "--non-interactive", "remove", pkg.name], sudo=True)

    def update_cmd(self, upd: Update) -> Command:
        return Command(["zypper", "--non-interactive", "update", upd.name], sudo=True)

    def upgrade_all_cmd(self) -> Command | None:
        return Command(["zypper", "--non-interactive", "update"], sudo=True)

    async def list_installed(self) -> list[Package]:
        result = await proc.run(
            ["zypper", "--non-interactive", "--no-color", "search", "-i", "-s"],
            timeout=45,
        )
        if not result.ok:
            return []
        return parse_zypper_installed(result.stdout)

    async def list_updates(self) -> list[Update]:
        result = await proc.run(
            ["zypper", "--non-interactive", "--no-color", "list-updates"],
            timeout=45,
        )
        if not result.ok:
            return []
        return parse_zypper_updates(result.stdout)
