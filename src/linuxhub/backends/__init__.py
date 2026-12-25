"""Package-manager backends and the registry used to build the active set."""

from __future__ import annotations

from ..distro import Distro, detect_distro
from .apt import AptBackend
from .aur import AurBackend
from .base import Backend, BackendError, rank_packages
from .dnf import DnfBackend
from .dpkg import DpkgBackend
from .emerge import EmergeBackend
from .flatpak import FlatpakBackend
from .pacman import PacmanBackend
from .snap import SnapBackend
from .winget import WingetBackend
from .zypper import ZypperBackend

#: Every real backend class, in registry order.
BACKEND_CLASSES: tuple[type[Backend], ...] = (
    PacmanBackend,
    AurBackend,
    AptBackend,
    DpkgBackend,
    SnapBackend,
    DnfBackend,
    ZypperBackend,
    FlatpakBackend,
    EmergeBackend,
    WingetBackend,
)

#: Backends preferred per distro family (the rest keep registry order).
_FAMILY_ORDER: dict[str, tuple[str, ...]] = {
    "arch": ("pacman", "aur", "flatpak", "snap", "dnf", "zypper", "apt", "dpkg", "emerge", "winget"),
    "debian": ("apt", "dpkg", "snap", "flatpak", "pacman", "aur", "dnf", "zypper", "emerge", "winget"),
    "fedora": ("dnf", "flatpak", "snap", "pacman", "aur", "apt", "dpkg", "zypper", "emerge", "winget"),
    "suse": ("zypper", "flatpak", "snap", "dnf", "pacman", "aur", "apt", "dpkg", "emerge", "winget"),
    "gentoo": ("emerge", "flatpak", "snap", "pacman", "aur", "apt", "dpkg", "dnf", "zypper", "winget"),
    "windows": ("winget",),
}


def detect_backends(distro: Distro | None = None) -> list[Backend]:
    """Instantiate every backend whose package manager exists on this machine."""
    if distro is None:
        distro = detect_distro()
    instances: list[Backend] = []
    for cls in BACKEND_CLASSES:
        try:
            if not cls.available():
                continue
            instances.append(cls(distro))
        except Exception:  # noqa: BLE001 - a broken probe must not stop the app
            continue
    order = _FAMILY_ORDER.get(distro.family, ())
    if order:
        rank = {backend_id: index for index, backend_id in enumerate(order)}
        instances.sort(key=lambda backend: (rank.get(backend.id, len(order)), backend.id))
    return instances


def backends_with_demo(distro: Distro | None = None) -> list[Backend]:
    """Return the read-only demo catalog (one backend per supported source)."""
    from ..demo import demo_backends

    if distro is None:
        distro = detect_distro()
    return list(demo_backends(distro))  # type: ignore[return-value]


def backend_status(distro: Distro | None = None) -> list[tuple[str, str, bool, str]]:
    """Return ``(id, label, available, description)`` for every known backend."""
    rows: list[tuple[str, str, bool, str]] = []
    for cls in BACKEND_CLASSES:
        try:
            ok = bool(cls.available())
        except Exception:  # noqa: BLE001
            ok = False
        rows.append((cls.id, getattr(cls, "label", cls.id), ok, getattr(cls, "description", "")))
    return rows


__all__ = [
    "Backend",
    "BackendError",
    "BACKEND_CLASSES",
    "detect_backends",
    "backends_with_demo",
    "backend_status",
    "rank_packages",
]
