"""Backend interface every package manager integration implements."""

from __future__ import annotations

from abc import ABC, abstractmethod

from ..distro import Distro
from ..models import Command, Package, Update


class BackendError(Exception):
    """Raised when a backend command fails in a way worth showing the user."""


class Backend(ABC):
    """A package source (pacman, AUR, apt, snap, dnf, zypper, flatpak, winget)."""

    #: Short unique identifier, also used as the ``Package.backend`` value.
    id: str = ""
    #: Human readable label shown in chips, tables and dialogs.
    label: str = ""
    #: One-line description shown in the header / help screen.
    description: str = ""
    #: Demo backends set this; operations are disabled for them.
    is_demo: bool = False

    def __init__(self, distro: Distro | None = None) -> None:
        self.distro = distro

    @classmethod
    @abstractmethod
    def available(cls) -> bool:
        """Return True when this package manager exists on the system."""

    async def search(self, query: str) -> list[Package]:
        """Search the source. Returns packages sorted by relevance."""
        return []

    async def info(self, pkg: Package) -> Package:
        """Return a copy of *pkg* enriched with author/url/description."""
        return pkg

    @abstractmethod
    def install_cmd(self, pkg: Package) -> Command:
        """Command that installs *pkg*."""

    @abstractmethod
    def remove_cmd(self, pkg: Package) -> Command:
        """Command that removes *pkg*."""

    async def list_installed(self) -> list[Package]:
        """Return installed packages managed by this backend."""
        return []

    async def list_updates(self) -> list[Update]:
        """Return upgradable packages managed by this backend."""
        return []

    def update_cmd(self, upd: Update) -> Command:
        """Command that upgrades a single package."""
        raise NotImplementedError

    def upgrade_all_cmd(self) -> Command | None:
        """Command that upgrades everything this backend manages (if supported)."""
        return None


def rank_packages(packages: list[Package], query: str, limit: int = 80) -> list[Package]:
    """Sort search results by relevance to *query* and drop duplicates.

    Ordering: exact name, name prefix, name substring, all tokens in name,
    all tokens in name+description, then everything else. Ties are broken by
    popularity/votes (AUR), shorter names and finally alphabetically.
    """
    q = " ".join(query.casefold().split())
    if not q:
        return []
    tokens = q.split()

    def score(pkg: Package) -> tuple:
        name = pkg.name.casefold()
        haystack = f"{name} {pkg.description.casefold()}"
        if name == q:
            rank = 0
        elif name.startswith(q):
            rank = 1
        elif q in name:
            rank = 2
        elif all(token in name for token in tokens):
            rank = 3
        elif all(token in haystack for token in tokens):
            rank = 4
        else:
            rank = 5
        return (rank, -pkg.popularity, -pkg.votes, len(name), name)

    seen: set[str] = set()
    ordered: list[Package] = []
    for pkg in sorted(packages, key=score):
        if pkg.key in seen:
            continue
        seen.add(pkg.key)
        ordered.append(pkg)
        if len(ordered) >= limit:
            break
    return ordered
