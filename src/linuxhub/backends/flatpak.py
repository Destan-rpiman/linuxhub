"""Flatpak backend — Flathub search with Flatpak CLI management."""

from __future__ import annotations

import asyncio
import json
import shutil
import urllib.error
import urllib.request

from .. import __version__, proc
from ..distro import strip_html
from ..models import Command, Package, Update
from .base import Backend, BackendError, rank_packages

FLATHUB_API = "https://flathub.org/api/v2"
USER_AGENT = f"linuxhub/{__version__} (+https://github.com/Destan-rpiman/linuxhub)"


def _http_json(url: str, timeout: float = 12.0) -> dict:
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
    with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310 - fixed https host
        return json.loads(response.read().decode("utf-8", "replace"))


def _from_columns(app_id: str, name: str, version: str, description: str, source: str = "flatpak") -> Package:
    return Package(
        backend="flatpak",
        name=app_id,
        version=version,
        description=description,
        source=source or "flathub",
        extra={"display_name": name},
    )


def parse_flatpak_search_json(text: str) -> list[Package]:
    """Parse ``flatpak search -j`` output."""
    try:
        data = json.loads(text)
    except ValueError:
        return []
    if not isinstance(data, list):
        return []
    packages: list[Package] = []
    for item in data:
        if not isinstance(item, dict):
            continue
        app_id = str(item.get("application_id") or "")
        if not app_id:
            continue
        packages.append(
            _from_columns(
                app_id,
                str(item.get("name") or ""),
                str(item.get("version") or ""),
                str(item.get("description") or ""),
                str(item.get("remotes") or "flathub").split(",")[0].strip(),
            )
        )
    return packages


def parse_flatpak_search_columns(text: str) -> list[Package]:
    """Parse ``flatpak search --columns=application,name,version,description``."""
    packages: list[Package] = []
    for line in text.splitlines():
        if not line.strip():
            continue
        parts = line.split("\t")
        if len(parts) < 4:
            continue
        app_id, name, version, description = parts[0].strip(), parts[1].strip(), parts[2].strip(), parts[3].strip()
        if not app_id:
            continue
        packages.append(_from_columns(app_id, name, version, description))
    return packages


def parse_flatpak_list(text: str) -> list[Package]:
    """Parse ``flatpak list --app --columns=application,name,version,origin``."""
    packages: list[Package] = []
    for line in text.splitlines():
        if not line.strip():
            continue
        parts = line.split("\t")
        if len(parts) < 4:
            continue
        app_id, display_name, version, origin = (part.strip() for part in parts[:4])
        if not app_id:
            continue
        packages.append(
            Package(
                backend="flatpak",
                name=app_id,
                version=version,
                description=display_name,
                source=origin or "flatpak",
                installed=True,
                installed_version=version,
                extra={"display_name": display_name},
            )
        )
    return packages


def parse_flatpak_updates(text: str) -> list[tuple[str, str]]:
    """Parse ``flatpak remote-ls --updates --app --columns=application,version``."""
    updates: list[tuple[str, str]] = []
    for line in text.splitlines():
        if not line.strip():
            continue
        parts = line.split("\t")
        if len(parts) < 2:
            continue
        app_id, version = parts[0].strip(), parts[1].strip()
        if app_id:
            updates.append((app_id, version))
    return updates


class FlatpakBackend(Backend):
    id = "flatpak"
    label = "flatpak"
    description = "Flathub applications and runtimes"

    @classmethod
    def available(cls) -> bool:
        return shutil.which("flatpak") is not None

    async def search(self, query: str) -> list[Package]:
        query = query.strip()
        if not query:
            return []
        result = await proc.run(["flatpak", "search", "-j", query], timeout=50)
        packages: list[Package] = []
        if result.ok and result.stdout.strip():
            packages = parse_flatpak_search_json(result.stdout)
        elif result.returncode != 0:
            output = (result.stderr or result.stdout).lower()
            if "no matches" in output or "not found" in output:
                return []
            # Older flatpak versions lack -j: fall back to --columns output.
            fallback = await proc.run(
                ["flatpak", "search", "--columns=application,name,version,description", query],
                timeout=50,
            )
            if fallback.ok:
                packages = parse_flatpak_search_columns(fallback.stdout)
            elif (fallback.stderr or "").strip():
                raise BackendError(fallback.stderr.strip().splitlines()[-1])
        if not packages:
            return []
        packages = rank_packages(packages, query, limit=50)
        installed = await proc.run(["flatpak", "list", "--app", "--columns=application,version"], timeout=25)
        if installed.ok and installed.stdout.strip():
            versions: dict[str, str] = {}
            for line in installed.stdout.splitlines():
                parts = line.split("\t")
                if parts and parts[0].strip():
                    versions[parts[0].strip()] = parts[1].strip() if len(parts) > 1 else ""
            for pkg in packages:
                if pkg.name in versions:
                    pkg.installed = True
                    pkg.installed_version = versions[pkg.name]
        return packages

    async def info(self, pkg: Package) -> Package:
        try:
            data = await asyncio.to_thread(_http_json, f"{FLATHUB_API}/appstream/{pkg.name}", 12.0)
        except (urllib.error.URLError, TimeoutError, OSError, ValueError):
            return pkg
        if not isinstance(data, dict):
            return pkg
        urls = data.get("urls") if isinstance(data.get("urls"), dict) else {}
        page = f"https://flathub.org/apps/{pkg.name}"
        description = strip_html(str(data.get("description") or "")) or pkg.description
        enriched = Package(
            backend="flatpak",
            name=pkg.name,
            version=pkg.version,
            description=description,
            source=pkg.source or "flathub",
            author=str(data.get("developer_name") or ""),
            url=str(urls.get("homepage") or urls.get("bugtracker") or page),
            installed=pkg.installed,
            installed_version=pkg.installed_version,
            extra={
                **pkg.extra,
                "display_name": str(data.get("name") or pkg.extra.get("display_name") or ""),
                "license": str(data.get("project_license") or ""),
                "summary": str(data.get("summary") or ""),
                "package_page": page,
            },
        )
        return enriched

    def install_cmd(self, pkg: Package) -> Command:
        return Command(["flatpak", "install", "-y", "--noninteractive", pkg.name], sudo=True)

    def remove_cmd(self, pkg: Package) -> Command:
        return Command(["flatpak", "uninstall", "-y", "--noninteractive", pkg.name], sudo=True)

    def update_cmd(self, upd: Update) -> Command:
        return Command(["flatpak", "update", "-y", "--noninteractive", upd.name], sudo=True)

    def upgrade_all_cmd(self) -> Command | None:
        return Command(["flatpak", "update", "-y", "--noninteractive"], sudo=True)

    async def list_installed(self) -> list[Package]:
        result = await proc.run(
            ["flatpak", "list", "--app", "--columns=application,name,version,origin"],
            timeout=25,
        )
        if not result.ok:
            return []
        return parse_flatpak_list(result.stdout)

    async def list_updates(self) -> list[Update]:
        result = await proc.run(
            ["flatpak", "remote-ls", "--updates", "--app", "--columns=application,version"],
            timeout=50,
        )
        if not result.ok or not result.stdout.strip():
            return []
        rows = parse_flatpak_updates(result.stdout)
        if not rows:
            return []
        current: dict[str, str] = {}
        installed = await proc.run(
            ["flatpak", "list", "--app", "--columns=application,version"],
            timeout=25,
        )
        if installed.ok:
            for line in installed.stdout.splitlines():
                parts = line.split("\t")
                if parts and parts[0].strip():
                    current[parts[0].strip()] = parts[1].strip() if len(parts) > 1 else ""
        return [
            Update(
                backend="flatpak",
                name=app_id,
                current_version=current.get(app_id, ""),
                new_version=version,
                source="flathub",
            )
            for app_id, version in rows
        ]
