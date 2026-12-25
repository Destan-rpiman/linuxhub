from linuxhub.categories import ALL, CATEGORIES, OTHER, categorize, matches_filter


def test_user_categories_exist_in_order():
    assert CATEGORIES == ("Browsers", "Privacy", "VPNs", "Games", "Utilities", "WM's", "Modelling")


def test_browsers_classification():
    assert categorize("firefox", "Mozilla Firefox web browser") == "Browsers"
    assert categorize("librewolf", "Privacy-focused web browser based on Firefox") == "Browsers"
    assert categorize("qutebrowser", "Keyboard-driven web browser") == "Browsers"
    assert categorize("brave-bin", "Web browser with built-in ad blocker") == "Browsers"
    assert categorize("chromium", "Open-source browser project") == "Browsers"


def test_privacy_classification():
    assert categorize("keepassxc", "Cross-platform community-driven password manager") == "Privacy"
    assert categorize("veracrypt", "Disk encryption with strong security") == "Privacy"
    assert categorize("bleachbit", "Clean your system and free disk space") == "Privacy"
    assert categorize("tor", "Anonymous network proxy") == "Privacy"
    assert categorize("onionshare", "Securely and anonymously share files") == "Privacy"
    assert categorize("gpg", "GNU Privacy Guard encryption tool") == "Privacy"


def test_vpn_classification():
    assert categorize("mullvad-vpn", "VPN service based on WireGuard") == "VPNs"
    assert categorize("wireguard-tools", "Tools for the WireGuard VPN") == "VPNs"
    assert categorize("tailscale", "Mesh VPN that just works") == "VPNs"
    assert categorize("openvpn", "SSL VPN client") == "VPNs"
    assert categorize("networkmanager-openvpn", "NetworkManager VPN plugin for OpenVPN") == "VPNs"
    assert categorize("hiddify-next", "Multi-platform proxy client") == "VPNs"


def test_games_classification():
    assert categorize("steam", "Valve's digital distribution platform for games") == "Games"
    assert categorize("lutris", "Open gaming platform and game launcher for Linux") == "Games"
    assert categorize("supertuxkart", "Free 3D kart racing game") == "Games"
    assert categorize("retroarch", "Frontend for emulators and game engines") == "Games"
    assert categorize("0ad", "Real-time strategy game") == "Games"


def test_utilities_classification():
    assert categorize("htop", "Interactive process viewer and system monitor") == "Utilities"
    assert categorize("neovim", "Hyperextensible Vim-based text editor") == "Utilities"
    assert categorize("fastfetch", "Fast system information tool") == "Utilities"
    assert categorize("git", "Fast, scalable, distributed revision control system") == "Utilities"


def test_window_manager_classification():
    assert categorize("i3-wm", "Improved tiling window manager for X11") == "WM's"
    assert categorize("hyprland", "Dynamic tiling Wayland compositor") == "WM's"
    assert categorize("sway", "i3-compatible Wayland compositor and window manager") == "WM's"
    assert categorize("waybar", "Wayland bar for Sway and wlroots compositors") == "WM's"


def test_modelling_classification():
    assert categorize("blender", "3D creation suite for modelling, animation and rendering") == "Modelling"
    assert categorize("freecad", "Parametric 3D CAD modeler") == "Modelling"
    assert categorize("openscad", "Script-based 3D CAD modelling application") == "Modelling"
    assert categorize("kicad", "Electronic design automation suite for PCB design") == "Modelling"


def test_unknown_package_goes_to_other():
    assert categorize("zzz-unknown-thing", "") == OTHER
    assert categorize("", "") == OTHER


def test_matches_filter():
    assert matches_filter("Games", ALL)
    assert matches_filter("Games", "Games")
    assert matches_filter("VPNs", "VPNs")
    assert not matches_filter("Games", "Utilities")
    assert not matches_filter("VPNs", "Privacy")
    assert matches_filter(OTHER, OTHER)
    assert not matches_filter("Games", OTHER)
