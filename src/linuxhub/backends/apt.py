"""APT backend — Debian, Ubuntu, Linux Mint and derivatives (dpkg database)."""

from __future__ import annotations

import asyncio
import re
import shutil

from .. import proc
from ..models import Command, Package, Update
from ._parse import split_blocks
from .base import Backend, BackendError, rank_packages

_UPGRADABLE_RE = re.compile(
    r"^(?P<name>[^/\s]+)/(?P<repo>\S+)\s+(?P<new>\S+)\s+(?P<arch>\S+)\s+"
    r"\[upgradable from: (?P<cur>[^\]]+)\]"
)
_DPKG_FORMAT = "${Package}\t${Version}\t${binary:Summary}\n"


def parse_apt_search(text: str) -> list[Package]:
    """Parse ``apt-cache search`` lines (``name - description``)."""
    packages: list[Package] = []
    for line in text.splitlines():
        name, sep, description = line.partition(" - ")
        name = name.strip()
        if not sep or not name or " " in name or "/" in name:
            continue
        packages.append(
            Package(
                backend="apt",
                name=name,
                description=description.strip(),
                source="apt",
                extra={"section": ""},
            )
        )
    return packages


def _description_parts(raw: str) -> tuple[str, str]:
    lines = raw.splitlines()
    if not lines:
        return "", ""
    short = lines[0].strip()
    paragraphs: list[str] = []
    current: list[str] = []
    for line in lines[1:]:
        text = line.strip()
        if text in (".", ""):
            if current:
                paragraphs.append(" ".join(current))
                current = []
            continue
        current.append(text)
    if current:
        paragraphs.append(" ".join(current))
    return short, "\n\n".join(paragraphs)


def parse_apt_show(text: str) -> Package | None:
    """Parse the first paragraph of ``apt-cache show`` output."""
    blocks = split_blocks(text)
    if not blocks:
        return None
    fields: dict[str, str] = {}
    current: str | None = None
    for raw in blocks[0].splitlines():
        if raw[:1] in (" ", "\t"):
            if current is not None:
                fields[current] += "\n" + raw.rstrip()
            continue
        key, sep, value = raw.partition(":")
        if not sep:
            current = None
            continue
        current = key.strip()
        fields[current] = value.strip()
    name = fields.get("Package")
    if not name:
        return None
    short, long_description = _description_parts(fields.get("Description", ""))
    return Package(
        backend="apt",
        name=name,
        version=fields.get("Version", ""),
        description=short,
        source=fields.get("Section") or "apt",
        author=fields.get("Maintainer", ""),
        url=fields.get("Homepage", ""),
        extra={
            "long_description": long_description,
            "section": fields.get("Section", ""),
            "depends": fields.get("Depends", ""),
            "installed_size": fields.get("Installed-Size", ""),
            "priority": fields.get("Priority", ""),
        },
    )


def parse_apt_upgradable(text: str) -> list[Update]:
    """Parse ``apt list --upgradable`` output."""
    updates: list[Update] = []
    for line in text.splitlines():
        match = _UPGRADABLE_RE.match(line.strip())
        if not match:
            continue
        updates.append(
            Update(
                backend="apt",
                name=match.group("name"),
                current_version=match.group("cur"),
                new_version=match.group("new"),
                source=match.group("repo"),
            )
        )
    return updates


def parse_dpkg_query(text: str) -> list[Package]:
    """Parse ``dpkg-query -W -f '${Package}\\t${Version}\\t${binary:Summary}\\n'``."""
    packages: list[Package] = []
    for line in text.splitlines():
        parts = line.split("\t")
        if not parts or not parts[0].strip():
            continue
        name = parts[0].strip()
        version = parts[1].strip() if len(parts) > 1 else ""
        summary = parts[2].strip() if len(parts) > 2 else ""
        packages.append(
            Package(
                backend="apt",
                name=name,
                version=version,
                installed=True,
                installed_version=version,
                description=summary,
                source="dpkg",
            )
        )
    return packages


class AptBackend(Backend):
    id = "apt"
    label = "APT (dpkg)"
    description = "Debian / Ubuntu / Mint packages and the dpkg database"

    @classmethod
    def available(cls) -> bool:
        return shutil.which("apt-cache") is not None and shutil.which("apt-get") is not None

    def _package_page(self, name: str) -> str:
        identifier = self.distro.id if self.distro else ""
        if identifier == "debian" or (self.distro and self.distro.family == "debian" and identifier == "debian"):
            return f"https://packages.debian.org/search?keywords={name}"
        if self.distro and self.distro.family == "debian":
            return f"https://packages.ubuntu.com/search?keywords={name}"
        return ""

    async def search(self, query: str) -> list[Package]:
        terms = [token for token in query.split() if token]
        if not terms:
            return []
        result = await proc.run(["apt-cache", "search", re.escape(terms[0])], timeout=25)
        if result.returncode != 0:
            message = result.stderr.strip()
            if message:
                raise BackendError(message.splitlines()[-1])
            return []
        packages = parse_apt_search(result.stdout)
        if len(terms) > 1:
            rest = [token.casefold() for token in terms[1:]]
            packages = [
                pkg
                for pkg in packages
                if all(token in f"{pkg.name} {pkg.description}".casefold() for token in rest)
            ]
        return rank_packages(packages, query, limit=80)

    async def info(self, pkg: Package) -> Package:
        result = await proc.run(["apt-cache", "show", pkg.name], timeout=20)
        parsed = parse_apt_show(result.stdout) if result.ok else None
        if parsed is None:
            return pkg
        parsed.source = pkg.source if pkg.installed else (parsed.source or "apt")
        if not parsed.description:
            parsed.description = pkg.description
        page = self._package_page(pkg.name)
        if page:
            parsed.extra["package_page"] = page
        status = await proc.run(
            ["dpkg-query", "-W", "-f=${Status}\t${Version}", pkg.name],
            timeout=10,
        )
        if status.ok and "install ok installed" in status.stdout:
            parsed.installed = True
            parts = status.stdout.split("\t")
            parsed.installed_version = parts[-1].strip() if len(parts) > 1 else parsed.version
        return parsed

    def install_cmd(self, pkg: Package) -> Command:
        return Command(
            ["env", "DEBIAN_FRONTEND=noninteractive", "apt-get", "install", "-y", pkg.name],
            sudo=True,
        )

    def remove_cmd(self, pkg: Package) -> Command:
        return Command(
            ["env", "DEBIAN_FRONTEND=noninteractive", "apt-get", "remove", "-y", pkg.name],
            sudo=True,
        )

    def update_cmd(self, upd: Update) -> Command:
        return Command(
            ["env", "DEBIAN_FRONTEND=noninteractive", "apt-get", "install", "--only-upgrade", "-y", upd.name],
            sudo=True,
        )

    def upgrade_all_cmd(self) -> Command | None:
        return Command(
            ["env", "DEBIAN_FRONTEND=noninteractive", "apt-get", "upgrade", "-y"],
            sudo=True,
        )

    async def list_installed(self) -> list[Package]:
        if not shutil.which("dpkg-query"):
            return []
        result = await proc.run(["dpkg-query", "-W", f"-f={_DPKG_FORMAT}"], timeout=45)
        if not result.ok:
            return []
        return parse_dpkg_query(result.stdout)

    async def list_updates(self) -> list[Update]:
        apt_list = shutil.which("apt")
        if not apt_list:
            return []
        result = await proc.run(["apt", "list", "--upgradable"], timeout=45)
        if not result.stdout.strip():
            return []
        return parse_apt_upgradable(result.stdout)
