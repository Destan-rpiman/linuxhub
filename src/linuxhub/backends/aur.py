"""AUR backend — search through the AUR RPC, install through yay/paru."""

from __future__ import annotations

import asyncio
import json
import re
import shutil
import urllib.error
import urllib.parse
import urllib.request

from .. import __version__, proc
from ..models import Command, Package, Update
from .base import Backend, BackendError, rank_packages

AUR_RPC = "https://aur.archlinux.org/rpc/v5"
USER_AGENT = f"linuxhub/{__version__} (+https://github.com/Destan-rpiman/linuxhub)"

_QUA_RE = re.compile(r"^(\S+)\s+(\S+)\s+->\s+(\S+)(?:\s+\[[^\]]*\])?\s*$")


def _http_json(url: str, timeout: float = 15.0) -> dict:
    request = urllib.request.Request(
        url,
        headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310 - fixed https host
        return json.loads(response.read().decode("utf-8", "replace"))


def aur_item_to_package(item: dict) -> Package:
    """Convert one AUR RPC result object into a :class:`Package`."""
    name = str(item.get("Name") or "")
    package_base = str(item.get("PackageBase") or name)
    return Package(
        backend="aur",
        name=name,
        version=str(item.get("Version") or ""),
        description=str(item.get("Description") or ""),
        source="AUR",
        author=str(item.get("Maintainer") or "orphan"),
        url=str(item.get("URL") or ""),
        votes=int(item.get("NumVotes") or 0),
        popularity=float(item.get("Popularity") or 0.0),
        extra={
            "package_page": f"https://aur.archlinux.org/packages/{package_base}",
            "package_base": package_base,
            "out_of_date": item.get("OutOfDate"),
            "last_modified": item.get("LastModified"),
            "first_submitted": item.get("FirstSubmitted"),
            "id": item.get("ID"),
        },
    )


def parse_aur_search(payload: dict) -> list[Package]:
    """Parse an AUR RPC ``search`` response."""
    results = payload.get("results") or []
    return [aur_item_to_package(item) for item in results if isinstance(item, dict)]


def parse_aur_info(payload: dict) -> Package | None:
    """Parse an AUR RPC ``info`` response (first result)."""
    packages = parse_aur_search(payload)
    return packages[0] if packages else None


def parse_aur_upgrades(text: str) -> list[tuple[str, str, str]]:
    """Parse ``yay -Qua`` / ``paru -Qua`` lines: ``name old -> new [age]``."""
    updates: list[tuple[str, str, str]] = []
    for raw in text.splitlines():
        match = _QUA_RE.match(raw.strip())
        if match:
            updates.append((match.group(1), match.group(2), match.group(3)))
    return updates


class AurBackend(Backend):
    id = "aur"
    label = "AUR"
    description = "Arch User Repository (via yay / paru)"

    def __init__(self, distro=None) -> None:
        super().__init__(distro)
        self.helper = shutil.which("yay") or shutil.which("paru")
        if self.helper:
            self.label = f"AUR ({self.helper.rsplit('/', 1)[-1]})"

    @classmethod
    def available(cls) -> bool:
        return bool(shutil.which("yay") or shutil.which("paru"))

    async def search(self, query: str) -> list[Package]:
        query = query.strip()
        if not query:
            return []
        url = f"{AUR_RPC}/search/{urllib.parse.quote(query, safe='')}?by=name-desc"
        try:
            payload = await asyncio.to_thread(_http_json, url, 15.0)
        except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
            raise BackendError(f"AUR RPC unreachable: {exc}") from exc
        packages = rank_packages(parse_aur_search(payload), query, limit=50)
        if packages and shutil.which("pacman"):
            installed = await proc.run(["pacman", "-Q"], timeout=15)
            if installed.ok:
                versions = {
                    line.split()[0]: line.split()[1]
                    for line in installed.stdout.splitlines()
                    if len(line.split()) >= 2
                }
                for pkg in packages:
                    if pkg.name in versions:
                        pkg.installed = True
                        pkg.installed_version = versions[pkg.name]
        return packages

    async def info(self, pkg: Package) -> Package:
        query = urllib.parse.urlencode({"arg[]": pkg.name})
        try:
            payload = await asyncio.to_thread(_http_json, f"{AUR_RPC}/info?{query}", 15.0)
        except (urllib.error.URLError, TimeoutError, OSError, ValueError):
            return pkg
        parsed = parse_aur_info(payload)
        if parsed is None:
            return pkg
        parsed.installed = pkg.installed
        parsed.installed_version = pkg.installed_version
        return parsed

    def install_cmd(self, pkg: Package) -> Command:
        helper = self.helper or "yay"
        return Command([helper, "-S", "--noconfirm", "--needed", pkg.name], sudo=False)

    def remove_cmd(self, pkg: Package) -> Command:
        # Foreign packages are ordinary pacman packages once installed.
        return Command(["pacman", "-Rns", "--noconfirm", pkg.name], sudo=True)

    def update_cmd(self, upd: Update) -> Command:
        helper = self.helper or "yay"
        return Command([helper, "-S", "--noconfirm", upd.name], sudo=False)

    def upgrade_all_cmd(self) -> Command | None:
        helper = self.helper or "yay"
        return Command([helper, "-Syu", "--noconfirm"], sudo=False)

    async def list_updates(self) -> list[Update]:
        if not self.helper:
            return []
        result = await proc.run([self.helper, "-Qua", "--color", "never"], timeout=60)
        if result.returncode != 0:
            return []
        return [
            Update(backend="aur", name=name, current_version=old, new_version=new, source="AUR")
            for name, old, new in parse_aur_upgrades(result.stdout)
        ]
