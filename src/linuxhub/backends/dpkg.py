"""dpkg backend - search the local Debian package database.

On Debian-family systems apt already reports the dpkg database as the
*installed* set.  This backend adds the dpkg database to package **search**:
typing a tool you already have installed finds it even when no remote match
exists.  Package removal still goes through apt when it is available.

All results carry ``installed=True``; installing is a no-op for them and the
UI disables the install action.
"""

from __future__ import annotations

import shutil
import time

from .. import proc
from ..models import Command, Package
from .base import Backend, rank_packages

_FIELDS = (
    "${Package}\\t${Version}\\t${Status}\\t${binary:Summary}\\t"
    "${Maintainer}\\t${Homepage}\\t${Section}"
)
_CACHE_TTL = 30.0


def parse_dpkg_local(text: str) -> list[Package]:
    """Parse ``dpkg-query -W -f <_FIELDS>`` output into installed packages."""
    packages: list[Package] = []
    for line in text.splitlines():
        parts = line.split("\t")
        if not parts or not parts[0].strip():
            continue
        while len(parts) < 7:
            parts.append("")
        name, version, status, summary, maintainer, homepage, section = (p.strip() for p in parts[:7])
        if "install ok installed" not in status and status:
            continue
        packages.append(
            Package(
                backend="dpkg",
                name=name,
                version=version,
                installed=True,
                installed_version=version,
                description=summary,
                author=maintainer,
                url="" if homepage in ("", "unknown") else homepage,
                source="dpkg",
                extra={"section": section},
            )
        )
    return packages


class DpkgBackend(Backend):
    id = "dpkg"
    label = "dpkg"
    description = "Local Debian package database (installed packages, searchable)"

    _cache: list[Package] | None = None
    _cache_time: float = 0.0

    def __init__(self, distro=None) -> None:
        super().__init__(distro)
        self._cache = None
        self._cache_time = 0.0

    @classmethod
    def available(cls) -> bool:
        return shutil.which("dpkg-query") is not None

    async def _installed_packages(self, force: bool = False) -> list[Package]:
        now = time.monotonic()
        if not force and self._cache is not None and now - self._cache_time < _CACHE_TTL:
            return self._cache
        result = await proc.run(["dpkg-query", "-W", f"-f={_FIELDS}\n"], timeout=40)
        if not result.ok:
            return []
        self._cache = parse_dpkg_local(result.stdout)
        self._cache_time = now
        return self._cache

    async def search(self, query: str) -> list[Package]:
        tokens = [token.casefold() for token in query.split() if token]
        if not tokens:
            return []
        installed = await self._installed_packages()
        # A single token can also be matched by dpkg-query directly, but doing
        # the filter locally keeps multi-word queries and descriptions working.
        matches = [
            pkg
            for pkg in installed
            if all(token in f"{pkg.name} {pkg.description}".casefold() for token in tokens)
        ]
        return rank_packages(matches, query, limit=60)

    async def info(self, pkg: Package) -> Package:
        if pkg.url and pkg.description:
            return pkg
        installed = await self._installed_packages()
        for candidate in installed:
            if candidate.name == pkg.name:
                merged = Package(**{field: getattr(candidate, field) for field in candidate.__dataclass_fields__})
                merged.extra = dict(candidate.extra)
                if not merged.description:
                    merged.description = pkg.description
                return merged
        return pkg

    async def list_installed(self) -> list[Package]:
        # The apt backend reports this same database as its installed list on
        # Debian family systems; returning it again would double every row.
        return []

    async def list_updates(self) -> list:
        return []

    def install_cmd(self, pkg: Package) -> Command:
        # Installed packages should not need installing; keep a sane fallback
        # that uses apt so the command is still valid if called directly.
        return Command(
            ["env", "DEBIAN_FRONTEND=noninteractive", "apt-get", "install", "-y", pkg.name],
            sudo=True,
        )

    def remove_cmd(self, pkg: Package) -> Command:
        return Command(
            ["env", "DEBIAN_FRONTEND=noninteractive", "apt-get", "remove", "-y", pkg.name],
            sudo=True,
        )
