"""Package categories used by the TUI to browse and filter results.

The user-facing categories are :data:`CATEGORIES`.  Classification is a
transparent keyword heuristic over the package name and description - package
managers do not agree on a category scheme, and many of them (AUR, snap, dnf
search) do not expose one at all.  Unmatched packages go to :data:`OTHER`.
"""

from __future__ import annotations

import re
from typing import Iterable

CATEGORIES: tuple[str, ...] = (
    "Browsers",
    "Privacy",
    "VPNs",
    "Games",
    "Utilities",
    "WM's",
    "Modelling",
)
OTHER = "Other"
ALL = "All"
FILTERS: tuple[str, ...] = (ALL, *CATEGORIES, OTHER)

# Multi-word phrases are matched as substrings; single words use word boundaries
# so "wm" does not match "swm" and "game" does not match "gamepad" twice.
_KEYWORDS: dict[str, tuple[str, ...]] = {
    "Browsers": (
        "browser", "web browser", "web-browser", "internet browser", "www browser",
        "firefox", "firefox-esr", "firefox-i18n", "librewolf", "waterfox", "floorp",
        "zen browser", "zen-browser", "mullvad browser", "mullvad-browser",
        "tor browser", "tor-browser", "chromium", "chromium-browser", "chrome",
        "google-chrome", "ungoogled-chromium", "brave", "brave-browser", "brave-bin",
        "vivaldi", "opera", "opera-beta", "microsoft-edge", "ms-edge", "falkon",
        "qutebrowser", "epiphany", "gnome-web", "midori", "netsurf", "lynx", "w3m",
        "elinks", "dillo", "otter-browser", "angelfish", "badwolf", "nyxt", "luakit",
        "browserpass", "webengine", "browser extension", "browser-addon",
    ),
    "Privacy": (
        "privacy", "private", "anonymous", "anonymity", "anonymize", "anonymizer",
        "tor", "torsocks", "torbrowser", "onion", "onionshare", "i2p", "i2pd",
        "keepass", "keepassxc", "keepassx", "bitwarden", "password manager",
        "password store", "password-store", "pass", "gopass", "gnupg", "gpg",
        "kleopatra", "seahorse", "kgpg", "veracrypt", "cryptomator", "gocryptfs",
        "encfs", "cryfs", "tomb", "zulucrypt", "sirikali", "age", "rage", "sops",
        "bleachbit", "mat2", "exiftool", "exif", "shred", "wipe", "secure erase",
        "encryption", "encrypted", "full disk encryption", "luks", "adblock",
        "ad-block", "ublock", "ublock-origin", "noscript", "no-script",
        "anti-tracker", "tracker blocker", "anti-fingerprint", "fingerprint",
        "spyware", "stalkerware", "hardened", "hardening", "privacy-focused",
        "privacy focused", "privacy-respecting", "data broker", "signal-desktop",
        "signal messenger", "briar", "cwtch", "ricochet", "openpgp", "authenticator",
        "yubikey", "yubico", "clamav", "antivirus", "malware", "rootkit", "lynis",
        "otp", "2fa", "metadata cleaner", "metadata removal", "keyring", "passwords",
    ),
    "VPNs": (
        "vpn", "vpn client", "wireguard", "wireguard-tools", "wireguard-go",
        "wg-quick", "boringtun", "openvpn", "openvpn3", "openvpn-auth-oauth2",
        "tailscale", "tailscaled", "zerotier", "zerotier-one", "headscale",
        "netbird", "netbird-ui", "nebula", "innernet", "firezone", "twingate",
        "mullvad", "mullvad-vpn", "mullvad-daemon", "protonvpn", "proton-vpn",
        "protonvpn-cli", "nordvpn", "expressvpn", "surfshark", "cyberghost",
        "ipvanish", "private internet access", "windscribe", "hide.me", "privado",
        "azirevpn", "ivpn", "ovpn", "openconnect", "networkmanager-openconnect",
        "networkmanager-openvpn", "networkmanager-vpnc", "networkmanager-strongswan",
        "networkmanager-l2tp", "strongswan", "libreswan", "openswan", "softether",
        "softethervpn", "shadowsocks", "shadowsocks-rust", "shadowsocks-libev",
        "v2ray", "v2raya", "xray", "xray-core", "sing-box", "clash", "clash-meta",
        "mihomo", "hiddify", "hiddify-next", "nekoray", "nekobox", "outline-client",
        "outline-vpn", "amnezia", "amneziavpn", "openfortivpn", "globalprotect",
        "pan-gp", "gpclient", "ikev2", "ipsec", "l2tp", "pptp", "sstp", "sshuttle",
        "tun2socks", "socks5", "vpn-gateway", "vpn-server", "tunnel",
    ),
    "Games": (
        "game", "games", "gaming", "gamer", "steam", "steamplay", "lutris", "heroic",
        "bottles", "proton", "protonup", "wine", "winetricks", "gamescope", "mangohud",
        "vkbasalt", "vkd3d", "dxvk", "retroarch", "retro", "emulator", "emulation",
        "emulatorjs", "mame", "mednafen", "dosbox", "scummvm", "pcsx2", "rpcs3",
        "dolphin-emu", "ppsspp", "yuzu", "ryujinx", "cemu", "citra", "flycast",
        "duckstation", "shadps4", "vice", "minecraft", "minetest", "luanti",
        "supertux", "supertuxkart", "0ad", "wesnoth", "xonotic", "openarena",
        "teeworlds", "doom", "quake", "godot", "renpy", "pygame", "love2d", "unityhub",
        "game engine", "gamepad", "joypad", "joystick", "chess", "board game",
        "card game", "mahjong", "solitaire", "arcade", "first-person shooter", "fps",
        "role-playing", "mmorpg", "mud", "battle", "roguelike", "platformer",
        "puzzle", "strategy game", "racing", "flightgear", "endless sky", "cataclysm",
        "moonlight", "sunshine", "chiaki", "parsec", "playnite", "itch", "itch.io",
    ),
    "Utilities": (
        "utility", "utilities", "tool", "tools", "terminal", "text editor", "editor",
        "file manager", "archive", "archiver", "compression", "compress", "unzip",
        "7zip", "p7zip", "system monitor", "monitor", "disk usage", "disk", "partition",
        "backup", "sync", "downloader", "download manager", "email", "mail client",
        "chat", "messenger", "calculator", "screenshot", "clipboard", "pdf",
        "image viewer", "media player", "video player", "audio player", "music player",
        "music", "grep", "file search", "vim", "neovim", "nvim", "emacs", "helix",
        "micro", "htop", "btop", "fastfetch", "neofetch", "tmux", "screen", "zsh",
        "bash", "fish", "git", "subversion", "curl", "wget", "jq", "yq", "fzf",
        "ripgrep", "fd-find", "bat", "eza", "exa", "tree", "rsync", "rclone",
        "gparted", "parted", "timeshift", "filezilla", "transmission", "qbittorrent",
        "deluge", "thunderbird", "libreoffice", "onlyoffice", "obsidian", "logseq",
        "vlc", "mpv", "spotify", "obs-studio", "okular", "evince", "zathura",
        "flameshot", "spectacle", "grim", "slurp", "wl-clipboard", "xclip",
        "package manager", "system info", "process viewer", "task manager", "torrent",
        "shell", "font manager", "ssh", "sftp", "office suite", "note-taking", "notes",
        "productivity", "benchmark", "benchmarks", "systemd", "system utility",
        "file sharing", "remote desktop", "vnc", "screen recorder", "video editor",
        "photo manager", "hex editor", "diff", "merge", "documentation", "calendar",
        "converter", "rename", "cleaner", "trash", "bittorrent", "ftp", "http client",
        "network manager", "dns", "ping", "traceroute", "nmap", "wireshark", "tcpdump",
        "openssh", "syncthing", "nextcloud", "dropbox",
    ),
    "WM's": (
        "window manager", "window-manager", "wm", "compositor", "desktop environment",
        "i3", "i3-gaps", "i3-wm", "sway", "hyprland", "hyprpaper", "hypridle",
        "hyprlock", "hyprcursor", "hyprpolkitagent", "openbox", "fluxbox", "awesome",
        "xmonad", "dwm", "bspwm", "herbstluftwm", "qtile", "icewm", "jwm",
        "windowmaker", "wayfire", "river", "niri", "labwc", "cage", "kwin", "mutter",
        "marco", "xfwm4", "muffin", "waybar", "polybar", "tint2", "rofi", "wofi",
        "dmenu", "dunst", "mako", "notification daemon", "picom", "compton", "sxhkd",
        "wlogout", "swaylock", "swayidle", "swaybg", "xorg", "xwayland", "x11",
        "gnome", "gnome-shell", "gnome-session", "gnome-tweaks", "kde", "plasma",
        "plasma-desktop", "plasma-workspace", "xfce", "xfce4", "lxqt", "lxde",
        "cinnamon", "mate", "mate-desktop", "budgie", "display manager", "sddm",
        "gdm", "lightdm", "greetd", "ly", "wayland", "weston", "screencopy",
        "xdg-desktop-portal", "wallpaper", "hyprshot", "grimblast", "swappy",
    ),
    "Modelling": (
        "modelling", "modeling", "3d", "3-d", "cad", "computer-aided",
        "computer aided", "blender", "freecad", "openscad", "kicad", "solvespace",
        "sketcher", "librecad", "qcad", "mesh", "meshlab", "cloudcompare",
        "point cloud", "slic3r", "prusa-slicer", "cura", "orca-slicer",
        "bambu-studio", "3d printing", "3d printer", "3d model", "3d modelling",
        "3d modeling", "raytrac", "povray", "luxcorerender", "sweet home 3d",
        "makehuman", "finite element", "calculix", "paraview", "vtk", "gmsh",
        "salome", "inkscape", "gimp", "krita", "darktable", "rawtherapee",
        "image editor", "vector graphics", "raster graphics", "svg editor",
        "drafting", "architecture", "meshroom", "colmap", "assimp", "openvdb",
        "sculpt", "sculpting", "texture", "uv", "rigging", "animation", "render",
        "rendering", "photogrammetry", "cadquery", "fritzing", "ltspice", "ngspice",
        "kicad-footprints", "gerber", "pcb", "circuit", "electronics design",
        "fluid simulation", "openfoam", "cadence", "cross-section", "slicing",
    ),
}

_COMPILED: dict[str, tuple[re.Pattern[str], ...]] = {
    category: tuple(
        re.compile(rf"(?<!\w){re.escape(word)}(?!\w)", re.IGNORECASE)
        if " " not in word and "-" not in word
        else re.compile(re.escape(word), re.IGNORECASE)
        for word in words
    )
    for category, words in _KEYWORDS.items()
}


def category_names() -> tuple[str, ...]:
    """Return the user-facing categories in display order."""
    return CATEGORIES


def categorize(name: str, description: str = "") -> str:
    """Return the best matching category for a package.

    A keyword in the package name weighs more than one in the description; the
    score is the number of distinct matched keywords (with a small bonus for
    name matches).  Ties keep :data:`CATEGORIES` order.  Packages that match
    no keyword return :data:`OTHER`.
    """
    text = f"{name or ''} {description or ''}".strip()
    if not text:
        return OTHER
    name_text = name or ""
    best_category = OTHER
    best_score = 0
    for category in CATEGORIES:
        patterns = _COMPILED[category]
        name_hits = 0
        desc_hits = 0
        for pattern in patterns:
            if pattern.search(name_text):
                name_hits += 1
            elif pattern.search(text):
                desc_hits += 1
        score = name_hits * 3 + desc_hits
        if score > best_score:
            best_score = score
            best_category = category
    return best_category


def matches_filter(category: str, selected: str) -> bool:
    """True when a package of *category* passes the active filter *selected*."""
    if selected in ("", ALL):
        return True
    if selected == OTHER:
        return category not in CATEGORIES
    return category == selected


def iter_categories(packages: Iterable) -> dict[str, int]:
    """Count packages per category (helper for status lines and tests)."""
    counts = {name: 0 for name in CATEGORIES}
    for pkg in packages:
        category = pkg.extra.get("category") if hasattr(pkg, "extra") else None
        if category is None:
            category = categorize(getattr(pkg, "name", ""), getattr(pkg, "description", ""))
        if category in counts:
            counts[category] += 1
    return counts
