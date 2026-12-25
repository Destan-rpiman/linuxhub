"""pacman backend — Arch Linux official repositories."""

from __future__ import annotations

import asyncio
import re
import shutil

from .. import proc
from ..models import Command, Package, Update
from ._parse import parse_key_values, split_blocks
from .base import Backend, BackendError, rank_packages

#: Repositories hosted on archlinux.org (used to build package page URLs).
_ARCH_WEB_REPOS = {
    "core",
    "extra",
    "multilib",
    "core-testing",
    "extra-testing",
    "multilib-testing",
    "core-staging",
    "extra-staging",
    "multilib-staging",
    "kde-unstable",
    "gnome-unstable",
}

_INSTALLED_TAG = re.compile(r"\[installed(?::\s*([^\]]+))?\]")


def parse_pacman_search(text: str) -> list[Package]:
    """Parse ``pacman -Ss`` output into packages.

    Header lines look like ``repo/name version (groups) [installed]`` and the
    description is on the following indented line(s).
    """
    packages: list[Package] = []
    for raw in text.splitlines():
        if not raw.strip():
            continue
        if raw[0] in " \t":
            if packages:
                addition = raw.strip()
                if addition:
                    packages[-1].description = f"{packages[-1].description} {addition}".strip()
            continue
        match = re.match(r"^(\S+)/(\S+)\s+(\S+)(.*)$", raw)
        if not match:
            continue
        repo, name, version, rest = match.groups()
        installed = False
        installed_version = ""
        tag = _INSTALLED_TAG.search(rest)
        groups: list[str] = []
        if tag:
            installed = True
            installed_version = tag.group(1) or version
            rest = rest[: tag.start()] + rest[tag.end() :]
        group_match = re.search(r"\(([^)]*)\)", rest)
        if group_match:
            groups = group_match.group(1).split()
        packages.append(
            Package(
                backend="pacman",
                name=name,
                version=version,
                source=repo,
                installed=installed,
                installed_version=installed_version,
                extra={"groups": groups},
            )
        )
    return packages


def _block_to_package(block: str) -> Package | None:
    fields = parse_key_values(block)
    name = fields.get("Name")
    if not name:
        return None
    repo = fields.get("Repository", "")
    installed_block = "Install Date" in fields or "Install Reason" in fields
    if installed_block:
        repo = ""
    arch = fields.get("Architecture", "")
    url = fields.get("URL", "")
    if url == "None":
        url = ""
    packager = fields.get("Packager", "")
    if packager in ("None", "Unknown Packager"):
        packager = ""
    extra: dict[str, object] = {
        "arch": arch,
        "licenses": fields.get("Licenses", ""),
        "download_size": fields.get("Download Size", ""),
        "installed_size": fields.get("Installed Size", ""),
        "depends": fields.get("Depends On", ""),
        "install_date": fields.get("Install Date", ""),
        "install_reason": fields.get("Install Reason", ""),
        "required_by": fields.get("Required By", ""),
    }
    if repo in _ARCH_WEB_REPOS:
        extra["repo"] = repo
        extra["package_page"] = f"https://archlinux.org/packages/{repo}/{arch}/{name}/"
    version = fields.get("Version", "")
    return Package(
        backend="pacman",
        name=name,
        version=version,
        description=fields.get("Description", ""),
        source=repo or "local",
        author=packager,
        url=url,
        installed=installed_block,
        installed_version=version if installed_block else "",
        extra=extra,
    )


def parse_pacman_info(text: str) -> Package | None:
    """Parse a single ``pacman -Si`` / ``pacman -Qi`` block."""
    blocks = split_blocks(text)
    if not blocks:
        return None
    return _block_to_package(blocks[0])


def parse_pacman_qi(text: str) -> list[Package]:
    """Parse the multi-block output of ``pacman -Qi``."""
    packages: list[Package] = []
    for block in split_blocks(text):
        pkg = _block_to_package(block)
        if pkg is not None:
            packages.append(pkg)
    return packages


def parse_pacman_q(text: str) -> dict[str, str]:
    """Parse ``pacman -Q`` lines (``name version``) into a dict."""
    result: dict[str, str] = {}
    for line in text.splitlines():
        parts = line.split()
        if len(parts) >= 2:
            result[parts[0]] = parts[1]
    return result


def parse_pacman_qu(text: str) -> list[tuple[str, str, str]]:
    """Parse ``pacman -Qu`` lines: ``name old -> new``."""
    updates: list[tuple[str, str, str]] = []
    for line in text.splitlines():
        match = re.match(r"^(\S+)\s+(\S+)\s+->\s+(\S+)", line.strip())
        if match:
            updates.append((match.group(1), match.group(2), match.group(3)))
    return updates


class PacmanBackend(Backend):
    id = "pacman"
    label = "pacman"
    description = "Arch Linux official repositories"

    @classmethod
    def available(cls) -> bool:
        return shutil.which("pacman") is not None

    async def search(self, query: str) -> list[Package]:
        tokens = [re.escape(token) for token in query.split() if token]
        if not tokens:
            return []
        result = await proc.run(["pacman", "-Ss", "--color", "never", *tokens], timeout=25)
        if result.returncode != 0:
            message = (result.stderr or result.stdout).strip()
            if "no matches" in message.lower() or not message:
                return []
            raise BackendError(message.splitlines()[-1])
        return rank_packages(parse_pacman_search(result.stdout), query, limit=80)

    async def info(self, pkg: Package) -> Package:
        result = await proc.run(["pacman", "-Si", "--color", "never", pkg.name], timeout=15)
        if result.returncode == 0:
            parsed = parse_pacman_info(result.stdout)
            if parsed:
                parsed.installed = pkg.installed
                parsed.installed_version = pkg.installed_version
                if not parsed.description:
                    parsed.description = pkg.description
                return parsed
        local = await proc.run(["pacman", "-Qi", "--color", "never", pkg.name], timeout=15)
        if local.returncode == 0:
            parsed = parse_pacman_info(local.stdout)
            if parsed:
                parsed.installed = True
                parsed.installed_version = parsed.version
                parsed.source = pkg.source or "local"
                return parsed
        return pkg

    def install_cmd(self, pkg: Package) -> Command:
        return Command(["pacman", "-S", "--noconfirm", "--needed", pkg.name], sudo=True)

    def remove_cmd(self, pkg: Package) -> Command:
        return Command(["pacman", "-Rns", "--noconfirm", pkg.name], sudo=True)

    def update_cmd(self, upd: Update) -> Command:
        return Command(["pacman", "-S", "--noconfirm", upd.name], sudo=True)

    def upgrade_all_cmd(self) -> Command | None:
        return Command(["pacman", "-Syu", "--noconfirm"], sudo=True)

    async def list_installed(self) -> list[Package]:
        qi, qm = await asyncio.gather(
            proc.run(["pacman", "-Qi", "--color", "never"], timeout=45),
            proc.run(["pacman", "-Qm"], timeout=20),
        )
        if qi.returncode != 0 or not qi.stdout.strip():
            return []
        foreign = set(parse_pacman_q(qm.stdout))
        packages = parse_pacman_qi(qi.stdout)
        for pkg in packages:
            pkg.installed = True
            pkg.installed_version = pkg.version
            if pkg.name in foreign:
                pkg.source = "AUR / foreign"
                pkg.extra["foreign"] = True
            else:
                pkg.source = "pacman"
        return packages

    async def list_updates(self) -> list[Update]:
        result = await proc.run(["pacman", "-Qu", "--color", "never"], timeout=30)
        if result.returncode != 0:
            return []
        return [
            Update(backend="pacman", name=name, current_version=old, new_version=new, source="pacman")
            for name, old, new in parse_pacman_qu(result.stdout)
        ]
