"""Built-in demo catalog used by ``linuxhub --demo`` and by the test-suite.

Every supported source gets a read-only demo backend (``is_demo = True``) with
a handful of realistic packages spread over every category.  Nothing here
touches the system package managers.
"""

from __future__ import annotations

import sys
from dataclasses import replace

from .models import Command, Package, Update

# (backend id, label, description, [(name, version, description, author, url, installed), ...])
_CATALOG: dict[str, dict] = {
    "pacman": {
        "label": "pacman",
        "description": "Arch Linux official repositories (demo)",
        "packages": [
            ("steam", "1.0.0.81-2", "Valve's digital distribution platform for games", "Valve Corporation", "https://store.steampowered.com", True),
            ("htop", "3.3.0-1", "Interactive process viewer and system monitor for the terminal", "Hisham Muhammad", "https://htop.dev", True),
            ("neovim", "0.10.2-1", "Hyperextensible Vim-based text editor", "Neovim contributors", "https://neovim.io", True),
            ("i3-wm", "4.23-1", "Improved tiling window manager for X11", "Michael Stapelberg", "https://i3wm.org", True),
            ("blender", "4.3.2-1", "3D creation suite for modelling, animation and rendering", "Blender Foundation", "https://www.blender.org", True),
            ("librewolf", "1.0.0-1", "Privacy-focused web browser based on Firefox", "LibreWolf", "https://librewolf.net", False),
            ("keepassxc", "2.7.9-1", "Cross-platform community-driven password manager", "KeePassXC Team", "https://keepassxc.org", False),
            ("mullvad-vpn", "2024.7-1", "VPN service based on WireGuard", "Mullvad", "https://mullvad.net", False),
        ],
        "updates": [("steam", "1.0.0.80-1", "1.0.0.81-2"), ("htop", "3.2.2-1", "3.3.0-1"), ("neovim", "0.10.1-1", "0.10.2-1")],
    },
    "aur": {
        "label": "AUR",
        "description": "Arch User Repository (demo)",
        "packages": [
            ("lutris", "0.5.18-1", "Open gaming platform and game launcher for Linux", "Lutris Team", "https://lutris.net", False),
            ("hyprland", "0.45.2-1", "Dynamic tiling Wayland compositor with eye candy", "Vaxry", "https://hyprland.org", False),
            ("waybar", "0.11.0-1", "Customizable Wayland bar for Sway and wlroots compositors", "Alexays", "https://github.com/Alexays/Waybar", False),
            ("supertuxkart", "1.4-2", "Free 3D kart racing game with many tracks", "SuperTuxKart Team", "https://supertuxkart.net", False),
            ("openscad", "2021.01-4", "Script-based 3D CAD modelling application", "Marius Kintel", "https://openscad.org", False),
            ("fastfetch", "2.27.1-1", "Fast system information tool", "Carter Li", "https://github.com/fastfetch-cli/fastfetch", False),
        ],
        "updates": [],
    },
    "apt": {
        "label": "APT (dpkg)",
        "description": "Debian / Ubuntu / Mint packages (demo)",
        "packages": [
            ("firefox", "133.0+build1-0ubuntu1", "Mozilla Firefox web browser", "Mozilla Team", "https://www.mozilla.org/firefox", True),
            ("neovim", "0.9.5-6ubuntu2", "Vim-based text editor", "Ubuntu Developers", "https://neovim.io", True),
            ("blender", "4.2.1+dfsg-1", "3D modelling and rendering suite", "Debian Multimedia Team", "https://www.blender.org", False),
            ("freecad", "0.21.2+dfsg1-1", "Parametric 3D CAD modeler", "Debian Science Team", "https://www.freecad.org", False),
            ("supertuxkart", "1.4+dfsg-1", "3D kart racing game", "Debian Games Team", "https://supertuxkart.net", False),
            ("sway", "1.9-1", "i3-compatible Wayland compositor and window manager", "Debian Sway Team", "https://swaywm.org", False),
            ("torbrowser-launcher", "0.3.7-1", "Tor Browser launcher for anonymous browsing", "Debian Privacy Tools", "https://www.torproject.org", False),
            ("keepassxc", "2.7.9-1", "Cross-platform community-driven password manager", "KeePassXC Team", "https://keepassxc.org", False),
            ("networkmanager-openvpn", "1.12.0-1", "NetworkManager VPN plugin for OpenVPN", "Ubuntu Developers", "https://wiki.gnome.org/Projects/NetworkManager", False),
        ],
        "updates": [("firefox", "132.0+build1-0ubuntu1", "133.0+build1-0ubuntu1")],
    },
    "snap": {
        "label": "snap",
        "description": "Snap Store (demo)",
        "packages": [
            ("blender", "4.3.0", "Blender 3D modelling and animation suite", "Blender Foundation", "https://snapcraft.io/blender", True),
            ("htop", "3.3.0", "Interactive process viewer", "Hisham Muhammad", "https://snapcraft.io/htop", False),
            ("kicad", "8.0.7", "Electronic design automation suite for PCB design", "KiCad Team", "https://snapcraft.io/kicad", False),
            ("code", "1.95.3", "Visual Studio Code text editor", "Microsoft", "https://snapcraft.io/code", False),
        ],
        "updates": [("blender", "4.2.0", "4.3.0")],
    },
    "dnf": {
        "label": "dnf",
        "description": "Fedora repositories (demo)",
        "packages": [
            ("kicad", "8.0.7-1.fc41", "Electronic design automation suite for PCB design", "Fedora Electronics Lab", "https://www.kicad.org", False),
            ("freecad", "1.0.0-1.fc41", "Parametric 3D CAD modeler", "Fedora Project", "https://www.freecad.org", False),
            ("htop", "3.3.0-1.fc41", "Interactive process viewer", "Fedora Project", "https://htop.dev", True),
            ("sway", "1.9-2.fc41", "i3-compatible Wayland compositor", "Fedora Project", "https://swaywm.org", False),
            ("lutris", "0.5.18-1.fc41", "Open gaming platform and game launcher", "Fedora Project", "https://lutris.net", False),
        ],
        "updates": [("htop", "3.2.2-1.fc41", "3.3.0-1.fc41")],
    },
    "zypper": {
        "label": "zypper",
        "description": "openSUSE repositories (demo)",
        "packages": [
            ("openscad", "2021.01-3.4", "Script-based 3D CAD modelling application", "openSUSE", "https://openscad.org", False),
            ("blender", "4.3.2-1.1", "3D creation suite for modelling and rendering", "openSUSE", "https://www.blender.org", True),
            ("hyprland", "0.45.2-1.1", "Dynamic tiling Wayland compositor", "openSUSE", "https://hyprland.org", False),
            ("htop", "3.3.0-2.1", "Interactive process viewer", "openSUSE", "https://htop.dev", False),
            ("steam", "1.0.0.81-2.1", "Valve's digital distribution platform for games", "openSUSE", "https://store.steampowered.com", False),
        ],
        "updates": [("blender", "4.2.1-1.1", "4.3.2-1.1")],
    },
    "flatpak": {
        "label": "flatpak",
        "description": "Flathub / Flatpak (demo)",
        "packages": [
            ("org.blender.Blender", "4.3.2", "3D creation suite for modelling, animation and rendering", "Blender Foundation", "https://flathub.org/apps/org.blender.Blender", True),
            ("org.gimp.GIMP", "2.10.38", "GNU Image Manipulation Program - image editor and graphics tool", "GIMP Team", "https://flathub.org/apps/org.gimp.GIMP", False),
            ("md.obsidian.Obsidian", "1.7.7", "Knowledge base and note-taking utility", "Obsidian", "https://flathub.org/apps/md.obsidian.Obsidian", False),
            ("com.spotify.Client", "1.2.63", "Online music streaming utility", "Spotify", "https://flathub.org/apps/com.spotify.Client", False),
            ("com.valvesoftware.Steam", "1.0.0.81", "Valve's digital distribution platform for games", "Valve", "https://flathub.org/apps/com.valvesoftware.Steam", False),
        ],
        "updates": [("org.blender.Blender", "4.2.0", "4.3.2")],
    },
    "winget": {
        "label": "winget",
        "description": "Windows Package Manager (demo)",
        "packages": [
            ("BlenderFoundation.Blender", "4.3.2", "3D creation suite for modelling, animation and rendering", "Blender Foundation", "https://www.blender.org", True),
            ("Neovim.Neovim", "0.10.2", "Hyperextensible Vim-based text editor", "Neovim contributors", "https://neovim.io", True),
            ("Valve.Steam", "1.0.0.81", "Valve's digital distribution platform for games", "Valve Corporation", "https://store.steampowered.com", False),
            ("Mozilla.Firefox", "133.0", "Mozilla Firefox web browser", "Mozilla", "https://www.mozilla.org/firefox", False),
            ("Git.Git", "2.47.1", "Distributed version control system", "Git for Windows", "https://git-scm.com", False),
            ("OpenSCAD.OpenSCAD", "2021.01", "Script-based 3D CAD modelling application", "OpenSCAD", "https://openscad.org", False),
            ("Brave.Brave", "1.73.91", "Web browser with built-in privacy protections", "Brave Software", "https://brave.com", False),
            ("KeePassXCTeam.KeePassXC", "2.7.9", "Cross-platform community-driven password manager", "KeePassXC Team", "https://keepassxc.org", False),
            ("Mullvad.MullvadVPN", "2024.7", "VPN service based on WireGuard", "Mullvad", "https://mullvad.net", False),
        ],
        "updates": [("Neovim.Neovim", "0.10.1", "0.10.2")],
    },
}


class DemoBackend:
    """Read-only backend with sample data; matches the real Backend interface."""

    is_demo = True

    def __init__(self, backend_id: str, label: str, description: str, packages: list[tuple], updates: list[tuple], distro=None) -> None:
        self.id = backend_id
        self.label = label
        self.description = description
        self.distro = distro
        self._items = packages
        self._updates = updates

    @classmethod
    def available(cls) -> bool:
        return True

    def _all(self) -> list[Package]:
        packages: list[Package] = []
        for name, version, description, author, url, installed in self._items:
            packages.append(
                Package(
                    backend=self.id,
                    name=name,
                    version=version,
                    description=description,
                    author=author,
                    url=url,
                    source="demo",
                    installed=bool(installed),
                    installed_version=version if installed else "",
                    extra={"display_name": name, "demo": True},
                )
            )
        return packages

    async def search(self, query: str) -> list[Package]:
        tokens = [token.casefold() for token in query.split() if token]
        if not tokens:
            return []
        hits: list[Package] = []
        for pkg in self._all():
            haystack = f"{pkg.name} {pkg.description}".casefold()
            if all(token in haystack for token in tokens):
                hits.append(replace(pkg, extra=dict(pkg.extra)))
        return hits

    async def info(self, pkg: Package) -> Package:
        for item in self._all():
            if item.name == pkg.name:
                merged = replace(item, extra=dict(pkg.extra))
                return merged
        return pkg

    async def list_installed(self) -> list[Package]:
        return [replace(pkg, extra=dict(pkg.extra)) for pkg in self._all() if pkg.installed]

    async def list_updates(self) -> list[Update]:
        return [
            Update(backend=self.id, name=name, current_version=old, new_version=new, source="demo")
            for name, old, new in self._updates
        ]

    def _noop(self, text: str) -> Command:
        return Command([sys.executable, "-c", f"print({text!r})"], sudo=False, label="demo")

    def install_cmd(self, pkg: Package) -> Command:
        return self._noop(f"[demo] install {pkg.name} is disabled in the read-only catalog")

    def remove_cmd(self, pkg: Package) -> Command:
        return self._noop(f"[demo] remove {pkg.name} is disabled in the read-only catalog")

    def update_cmd(self, upd: Update) -> Command:
        return self._noop(f"[demo] upgrade {upd.name} is disabled in the read-only catalog")

    def upgrade_all_cmd(self) -> Command:
        return self._noop("[demo] upgrade is disabled in the read-only catalog")


def demo_backends(distro=None) -> list[DemoBackend]:
    """Return one read-only demo backend per supported package source."""
    backends: list[DemoBackend] = []
    for backend_id, spec in _CATALOG.items():
        backends.append(
            DemoBackend(backend_id, spec["label"], spec["description"], spec["packages"], spec["updates"], distro)
        )
    return backends
