"""Portage / emerge backend - Gentoo and derivatives."""

from __future__ import annotations

import re
import shutil
from pathlib import Path

from .. import proc
from ..models import Command, Package, Update
from .base import Backend, BackendError, rank_packages

_VARDB = Path("/var/db/pkg")
_CPV_RE = re.compile(r"^(?P<cat>[^/]+)/(?P<pkg>.+)-(?P<version>\d[^-]*(?:-r\d+)?)$")
_PRETEND_RE = re.compile(r"^\[ebuild\s+(?P<flags>[^\]]+)\]\s+(?P<rest>.+)$")
_BRACKET_RE = re.compile(r"\[([^\]]+)\]")


def parse_cpv(cpv: str) -> tuple[str, str] | None:
    """Split ``category/package-1.2.3-r1`` into ``(category/package, version)``."""
    match = _CPV_RE.match(cpv.strip())
    if not match:
        return None
    return f"{match.group('cat')}/{match.group('pkg')}", match.group("version")


def parse_emerge_search(text: str) -> list[Package]:
    """Parse ``emerge --search`` blocks into packages."""
    packages: list[Package] = []
    current: Package | None = None

    def flush() -> None:
        nonlocal current
        if current is not None:
            packages.append(current)
            current = None

    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        if line.startswith("*"):
            header = line.lstrip("*").strip()
            atom = header.split()[0] if header.split() else ""
            if "/" in atom and not atom.startswith("-"):
                flush()
                current = Package(backend="emerge", name=atom, source="gentoo", installed=False)
                continue
        if current is None:
            continue
        lower = line.lower()
        if lower.startswith("latest version available:"):
            current.version = line.split(":", 1)[1].strip()
        elif lower.startswith("latest version installed:"):
            value = line.split(":", 1)[1].strip()
            if "not installed" in value.lower() or not value:
                current.installed = False
            else:
                current.installed = True
                current.installed_version = value
        elif lower.startswith("homepage:"):
            url = line.split(":", 1)[1].strip()
            current.url = "" if url.lower() in ("", "(none)") else url
        elif lower.startswith("description:"):
            current.description = line.split(":", 1)[1].strip()
        elif lower.startswith("license:"):
            current.extra["license"] = line.split(":", 1)[1].strip()
        elif lower.startswith("maintainer:"):
            current.author = line.split(":", 1)[1].strip()
    flush()
    return packages


def parse_emerge_pretend(text: str) -> list[Update]:
    """Parse ``emerge --pretend --update --deep @world`` update lines.

    Handles both the classic ``[ebuild U] cat/pkg-new [old]`` form and the
    arrow form ``[ebuild U] cat/pkg-old -> cat/pkg-new``.
    """
    updates: list[Update] = []
    seen: set[str] = set()
    for raw in text.splitlines():
        match = _PRETEND_RE.match(raw.strip())
        if not match:
            continue
        flags = match.group("flags")
        if "U" not in flags:
            continue
        rest = match.group("rest").strip()
        tokens = rest.split()
        if not tokens:
            continue

        old_cpv = ""
        new_cpv = tokens[0]
        if "->" in tokens:
            arrow = tokens.index("->")
            if arrow > 0:
                old_cpv = tokens[arrow - 1]
            if arrow + 1 < len(tokens):
                new_cpv = tokens[arrow + 1]
        else:
            bracket = _BRACKET_RE.search(rest)
            if bracket:
                # Portage prints either ``[4.2.0]`` (version only) or a full
                # ``[category/package-4.2.0]`` atom. Keep both distinguishable.
                old_cpv = bracket.group(1).strip().split()[0]

        new = parse_cpv(new_cpv)
        if not new:
            continue
        name, new_version = new
        old_version = ""
        if old_cpv:
            parsed_old = parse_cpv(old_cpv)
            if parsed_old:
                old_version = parsed_old[1]
            elif old_cpv and "/" not in old_cpv:
                old_version = old_cpv
        if not old_version:
            old_version = "installed"
        if name in seen:
            continue
        seen.add(name)
        updates.append(
            Update(backend="emerge", name=name, current_version=old_version, new_version=new_version, source="gentoo")
        )
    return updates


def parse_qlist(text: str) -> list[Package]:
    """Parse ``qlist -ICv`` output (one CPV per line)."""
    packages: list[Package] = []
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        parsed = parse_cpv(line)
        if not parsed:
            continue
        name, version = parsed
        packages.append(
            Package(
                backend="emerge",
                name=name,
                version=version,
                installed=True,
                installed_version=version,
                source="gentoo",
            )
        )
    return packages


def _read_metadata(directory: Path) -> tuple[str, str]:
    description = ""
    homepage = ""
    try:
        description = (directory / "DESCRIPTION").read_text(encoding="utf-8", errors="replace").strip()
    except OSError:
        pass
    try:
        homepage = (directory / "HOMEPAGE").read_text(encoding="utf-8", errors="replace").strip()
    except OSError:
        pass
    if homepage:
        homepage = homepage.split()[0]
    return description, homepage


def scan_vardb(root: Path = _VARDB) -> list[Package]:
    """Read installed packages straight from Portage's ``/var/db/pkg`` tree."""
    packages: list[Package] = []
    if not root.is_dir():
        return packages
    try:
        categories = sorted(child for child in root.iterdir() if child.is_dir())
    except OSError:
        return packages
    for cat_dir in categories:
        try:
            entries = sorted(child for child in cat_dir.iterdir() if child.is_dir())
        except OSError:
            continue
        for entry in entries:
            parsed = parse_cpv(f"{cat_dir.name}/{entry.name}")
            if not parsed:
                continue
            name, version = parsed
            description, homepage = _read_metadata(entry)
            packages.append(
                Package(
                    backend="emerge",
                    name=name,
                    version=version,
                    installed=True,
                    installed_version=version,
                    description=description,
                    url=homepage,
                    source="gentoo",
                )
            )
    return packages


class EmergeBackend(Backend):
    id = "emerge"
    label = "emerge"
    description = "Gentoo Portage (emerge)"

    @classmethod
    def available(cls) -> bool:
        return shutil.which("emerge") is not None

    async def search(self, query: str) -> list[Package]:
        tokens = [token for token in query.split() if token]
        if not tokens:
            return []
        first = re.escape(tokens[0])
        result = await proc.run(
            ["emerge", "--search", "--nospinner", "--color=n", first], timeout=90
        )
        if result.returncode != 0:
            message = (result.stderr or result.stdout).strip()
            if message and "no" not in message.lower():
                raise BackendError(message.splitlines()[-1])
            return []
        packages = parse_emerge_search(result.stdout)
        if len(tokens) > 1:
            rest = [token.casefold() for token in tokens[1:]]
            packages = [
                pkg
                for pkg in packages
                if all(token in f"{pkg.name} {pkg.description}".casefold() for token in rest)
            ]
        for pkg in packages:
            if not pkg.description:
                parsed = parse_cpv(pkg.name)
                if parsed and parsed[1]:
                    pass
            pkg.extra.setdefault("package_page", f"https://packages.gentoo.org/packages/{pkg.name}")
        return rank_packages(packages, query, limit=80)

    async def info(self, pkg: Package) -> Package:
        if pkg.description or pkg.url:
            return pkg
        parsed = parse_cpv(pkg.name)
        if parsed and _VARDB.is_dir():
            version = pkg.installed_version or pkg.version or parsed[1]
            for candidate in (f"{parsed[0]}-{version}",):
                directory = _VARDB / candidate
                if directory.is_dir():
                    description, homepage = _read_metadata(directory)
                    pkg.description = description or pkg.description
                    pkg.url = homepage or pkg.url
        if not pkg.extra.get("package_page"):
            pkg.extra["package_page"] = f"https://packages.gentoo.org/packages/{pkg.name}"
        return pkg

    def install_cmd(self, pkg: Package) -> Command:
        return Command(["emerge", "--ask=n", pkg.name], sudo=True)

    def remove_cmd(self, pkg: Package) -> Command:
        return Command(["emerge", "--ask=n", "--unmerge", pkg.name], sudo=True)

    def update_cmd(self, upd: Update) -> Command:
        return Command(["emerge", "--ask=n", "--update", "--deep", "--newuse", upd.name], sudo=True)

    def upgrade_all_cmd(self) -> Command | None:
        return Command(["emerge", "--ask=n", "--update", "--deep", "--newuse", "@world"], sudo=True)

    async def list_installed(self) -> list[Package]:
        packages = scan_vardb()
        if packages:
            return packages
        if shutil.which("qlist"):
            result = await proc.run(["qlist", "-ICv"], timeout=45)
            if result.ok:
                return parse_qlist(result.stdout)
        return []

    async def list_updates(self) -> list[Update]:
        result = await proc.run(
            ["emerge", "--pretend", "--update", "--deep", "--newuse", "@world", "--color=n", "--nospinner"],
            timeout=180,
        )
        if result.returncode not in (0, 1) or not result.stdout:
            return []
        return parse_emerge_pretend(result.stdout)
