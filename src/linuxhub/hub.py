"""Aggregation layer: fan out one search across every detected package manager."""

from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass, field

from . import proc
from .backends import Backend, available_backends
from .backends.base import BackendError
from .categories import categorize
from .distro import Distro, detect_distro
from .models import Command, Package, Update

_INSTALLED_TTL = 45.0
_UPDATES_TTL = 45.0

#: Backends whose installed packages live in another backend's database.
_INSTALLED_ALIAS = {"aur": "pacman", "dpkg": "apt"}


@dataclass(slots=True)
class SearchOutcome:
    query: str
    packages: list[Package] = field(default_factory=list)
    errors: dict[str, str] = field(default_factory=dict)
    elapsed: float = 0.0
    searched: list[str] = field(default_factory=list)


class Hub:
    """Owns the active backends and cached installed/update listings."""

    def __init__(self, distro: Distro | None = None, backends: list[Backend] | None = None) -> None:
        self.distro = distro or detect_distro()
        if backends is None:
            self.backends: list[Backend] = available_backends(self.distro)
        else:
            self.backends = list(backends)
        self._installed: list[Package] | None = None
        self._installed_at = 0.0
        self._updates: list[Update] | None = None
        self._updates_at = 0.0
        self.installed_index: dict[str, dict[str, str]] = {}

    # ------------------------------------------------------------------ helpers
    @property
    def backend_ids(self) -> list[str]:
        return [backend.id for backend in self.backends]

    def labels(self) -> list[str]:
        return [getattr(backend, "label", backend.id) for backend in self.backends]

    def backend(self, backend_id: str) -> Backend | None:
        for backend in self.backends:
            if backend.id == backend_id:
                return backend
        return None

    def invalidate(self) -> None:
        """Drop cached installed/update listings after a package operation."""
        self._installed = None
        self._updates = None
        self._installed_at = 0.0
        self._updates_at = 0.0

    @staticmethod
    def _canonical(backend_id: str) -> str:
        return _INSTALLED_ALIAS.get(backend_id, backend_id)

    @staticmethod
    def tag_category(pkg: Package) -> Package:
        pkg.extra["category"] = categorize(pkg.name, pkg.description)
        return pkg

    def mark_installed(self, packages: list[Package]) -> list[Package]:
        """Set ``installed`` flags from the cached installed index (in place)."""
        if not self.installed_index:
            return packages
        for pkg in packages:
            info = self.installed_index.get(self._canonical(pkg.backend), {})
            version = info.get(pkg.name)
            if version is not None:
                pkg.installed = True
                if not pkg.installed_version:
                    pkg.installed_version = version
        return packages

    # ------------------------------------------------------------------- search
    async def search(self, query: str, timeout: float = 70.0) -> SearchOutcome:
        cleaned = " ".join(query.split())
        outcome = SearchOutcome(query=cleaned)
        if not cleaned or not self.backends:
            return outcome
        started = time.monotonic()

        async def query_one(backend: Backend) -> tuple[Backend, list[Package], str | None]:
            try:
                packages = await asyncio.wait_for(backend.search(cleaned), timeout=timeout)
                return backend, packages or [], None
            except asyncio.TimeoutError:
                return backend, [], f"timed out after {timeout:.0f}s"
            except BackendError as exc:
                return backend, [], str(exc) or "failed"
            except Exception as exc:  # noqa: BLE001 - one bad backend must not break the rest
                return backend, [], f"{type(exc).__name__}: {exc}"

        results = await asyncio.gather(*(query_one(backend) for backend in self.backends))
        collected: list[Package] = []
        seen: set[str] = set()
        for backend, packages, error in results:
            outcome.searched.append(backend.id)
            if error:
                outcome.errors[backend.id] = error
                continue
            for pkg in packages:
                if pkg.key in seen:
                    continue
                seen.add(pkg.key)
                collected.append(pkg)
        # Sort by backend order first so fast/relevant sources stay on top, but
        # keep package managers' own relevance ordering inside each backend.
        order = {backend.id: index for index, backend in enumerate(self.backends)}
        collected.sort(key=lambda pkg: order.get(pkg.backend, 999))
        self.mark_installed(collected)
        for pkg in collected:
            self.tag_category(pkg)
        outcome.packages = collected
        outcome.elapsed = time.monotonic() - started
        return outcome

    # ---------------------------------------------------------------- installed
    async def installed(self, refresh: bool = False, timeout: float = 120.0) -> list[Package]:
        now = time.monotonic()
        if not refresh and self._installed is not None and now - self._installed_at < _INSTALLED_TTL:
            return self._installed

        async def list_one(backend: Backend) -> list[Package]:
            try:
                return await asyncio.wait_for(backend.list_installed(), timeout=timeout)
            except Exception:  # noqa: BLE001
                return []

        collected: list[Package] = []
        seen: set[str] = set()
        for packages in await asyncio.gather(*(list_one(backend) for backend in self.backends)):
            for pkg in packages:
                if pkg.key in seen:
                    continue
                seen.add(pkg.key)
                pkg.installed = True
                self.tag_category(pkg)
                collected.append(pkg)
        order = {backend.id: index for index, backend in enumerate(self.backends)}
        collected.sort(key=lambda pkg: (order.get(pkg.backend, 999), pkg.name.casefold()))
        self._installed = collected
        self._installed_at = now
        index: dict[str, dict[str, str]] = {}
        for pkg in collected:
            canonical = self._canonical(pkg.backend)
            index.setdefault(canonical, {})[pkg.name] = pkg.installed_version or pkg.version
        # Alias entries too (e.g. AUR packages are in pacman -Qi).
        for alias, canonical in _INSTALLED_ALIAS.items():
            if canonical in index:
                index.setdefault(alias, {}).update(index[canonical])
        self.installed_index = index
        return collected

    # ------------------------------------------------------------------ updates
    async def updates(self, refresh: bool = False, timeout: float = 180.0) -> list[Update]:
        now = time.monotonic()
        if not refresh and self._updates is not None and now - self._updates_at < _UPDATES_TTL:
            return self._updates

        async def list_one(backend: Backend) -> list[Update]:
            try:
                return await asyncio.wait_for(backend.list_updates(), timeout=timeout)
            except Exception:  # noqa: BLE001
                return []

        collected: list[Update] = []
        seen: set[str] = set()
        for updates in await asyncio.gather(*(list_one(backend) for backend in self.backends)):
            for upd in updates:
                key = f"{upd.backend}:{upd.name}"
                if key in seen:
                    continue
                seen.add(key)
                collected.append(upd)
        order = {backend.id: index for index, backend in enumerate(self.backends)}
        collected.sort(key=lambda upd: (order.get(upd.backend, 999), upd.name.casefold()))
        self._updates = collected
        self._updates_at = now
        return collected

    # ------------------------------------------------------------------- detail
    async def info(self, pkg: Package) -> Package:
        backend = self.backend(pkg.backend)
        if backend is None:
            return pkg
        try:
            enriched = await asyncio.wait_for(backend.info(pkg), timeout=30.0)
        except Exception:  # noqa: BLE001
            return pkg
        if enriched is None:
            return pkg
        enriched.installed = enriched.installed or pkg.installed
        if not enriched.installed_version:
            enriched.installed_version = pkg.installed_version
        enriched.extra.setdefault("display_name", pkg.extra.get("display_name") or pkg.name)
        self.tag_category(enriched)
        return enriched

    # ------------------------------------------------------------------ actions
    def install_cmd(self, pkg: Package) -> Command | None:
        backend = self.backend(pkg.backend)
        if backend is None:
            return None
        return backend.install_cmd(pkg)

    def remove_cmd(self, pkg: Package) -> Command | None:
        backend = self.backend(pkg.backend)
        if backend is None:
            return None
        return backend.remove_cmd(pkg)

    def update_cmd(self, upd: Update) -> Command | None:
        backend = self.backend(upd.backend)
        if backend is None:
            return None
        try:
            return backend.update_cmd(upd)
        except NotImplementedError:
            return None

    def upgrade_all_cmds(self) -> list[tuple[str, Command]]:
        commands: list[tuple[str, Command]] = []
        for backend in self.backends:
            try:
                cmd = backend.upgrade_all_cmd()
            except Exception:  # noqa: BLE001
                cmd = None
            if cmd is not None:
                commands.append((backend.id, cmd))
        return commands


__all__ = ["Hub", "SearchOutcome", "BackendError", "proc"]
