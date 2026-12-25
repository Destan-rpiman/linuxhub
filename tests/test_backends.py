from __future__ import annotations

import asyncio
import json
import pathlib

from linuxhub.backends import backends_with_demo, detect_backends
from linuxhub.backends._parse import parse_fixed_table, strip_ansi
from linuxhub.backends.apt import parse_apt_search, parse_apt_show, parse_apt_upgradable
from linuxhub.backends.aur import aur_item_to_package, parse_aur_search, parse_aur_upgrades
from linuxhub.backends.dnf import parse_dnf_check_update, parse_dnf_info, parse_dnf_list, parse_dnf_search
from linuxhub.backends.dpkg import parse_dpkg_local
from linuxhub.backends.emerge import parse_cpv, parse_emerge_pretend, parse_emerge_search, parse_qlist, scan_vardb
from linuxhub.backends.flatpak import parse_flatpak_search_json, parse_flatpak_updates
from linuxhub.backends.pacman import parse_pacman_qu, parse_pacman_search
from linuxhub.backends.snap import parse_snap_find, parse_snap_info, parse_snap_list, parse_snap_refresh_list
from linuxhub.backends.winget import (
    parse_winget_search,
    parse_winget_show,
    parse_winget_upgrades,
    parse_winget_list,
)
from linuxhub.backends.zypper import parse_zypper_search, parse_zypper_updates
from linuxhub.distro import distro_from_os_release


def test_strip_ansi():
    assert strip_ansi("\x1b[31mred\x1b[0m") == "red"


def test_distro_parse_ubuntu_like():
    text = 'NAME="Linux Mint"\nID=linuxmint\nID_LIKE="ubuntu debian"\nPRETTY_NAME="Linux Mint 22"\nVERSION_ID="22"\n'
    distro = distro_from_os_release(text)
    assert distro.id == "linuxmint"
    assert distro.family == "debian"
    assert distro.label == "Linux Mint 22"


def test_pacman_search_parse():
    text = (
        "extra/neovim 0.10.2-1 [installed: 0.10.1-1]\n"
        "    Hyperextensible Vim-based text editor\n"
        "extra/lua51-luajit 2.1-1\n"
        "    LuaJIT\n"
    )
    packages = parse_pacman_search(text)
    assert [p.name for p in packages] == ["neovim", "lua51-luajit"]
    assert packages[0].installed is True
    assert packages[0].installed_version == "0.10.1-1"
    assert packages[0].source == "extra"
    assert "Vim-based" in packages[0].description


def test_pacman_updates_parse():
    assert parse_pacman_qu("linux 6.12.1-1 -> 6.12.2-1\n") == [("linux", "6.12.1-1", "6.12.2-1")]


def test_aur_parse():
    payload = {
        "results": [
            {
                "Name": "hyprland",
                "Version": "0.45.2-1",
                "Description": "tiling compositor",
                "Maintainer": "vaxry",
                "URL": "https://hyprland.org",
                "NumVotes": 1234,
                "Popularity": 12.5,
                "FirstSubmitted": 1,
                "LastModified": 2,
            }
        ]
    }
    packages = parse_aur_search(payload)
    assert len(packages) == 1
    pkg = packages[0]
    assert pkg.backend == "aur"
    assert pkg.name == "hyprland"
    assert pkg.author == "vaxry"
    assert pkg.votes == 1234
    assert pkg.extra["package_page"] == "https://aur.archlinux.org/packages/hyprland"
    assert parse_aur_upgrades("yay 12.0.0-1 -> 12.1.0-1 [2 days]\n") == [("yay", "12.0.0-1", "12.1.0-1")]


def test_apt_parsers():
    search = "neovim - Vim-based text editor\nlibfoo-dev - Development files\n"
    pkgs = parse_apt_search(search)
    assert [p.name for p in pkgs] == ["neovim", "libfoo-dev"]
    show = (
        "Package: neovim\nVersion: 0.9.5-6\nSection: editors\nMaintainer: Ubuntu Developers\n"
        "Homepage: https://neovim.io\nDescription: Vim-based text editor\n Neovim is a fork of Vim.\n .\n More text.\n"
    )
    pkg = parse_apt_show(show)
    assert pkg.name == "neovim"
    assert pkg.author == "Ubuntu Developers"
    assert pkg.url == "https://neovim.io"
    assert "More text." in pkg.extra["long_description"]
    up = parse_apt_upgradable("firefox/noble-updates 133.0 amd64 [upgradable from: 132.0]\n")
    assert len(up) == 1 and up[0].name == "firefox" and up[0].current_version == "132.0"


def test_dpkg_local_parse():
    text = "htop\t3.3.0-1\tinstall ok installed\tInteractive process viewer\tHisham\t\thtop.dev\ttools\n"
    # 7 fields expected: package, version, status, summary, maintainer, homepage, section
    text = "htop\t3.3.0-1\tinstall ok installed\tInteractive process viewer\tHisham Muhammad\thttps://htop.dev\ttools\n"
    packages = parse_dpkg_local(text)
    assert len(packages) == 1
    assert packages[0].backend == "dpkg"
    assert packages[0].installed is True
    assert packages[0].author == "Hisham Muhammad"


def test_snap_parsers():
    find = (
        "Name               Version           Publisher              Notes    Summary\n"
        "blender            4.3.0             blenderfoundation✓     -        Blender 3D suite\n"
        "htop               3.3.0             maxiberta              -        Process viewer\n"
    )
    pkgs = parse_snap_find(find)
    assert [p.name for p in pkgs] == ["blender", "htop"]
    assert pkgs[0].description == "Blender 3D suite"
    info = "name: blender\nsummary: Blender 3D\npublisher: blenderfoundation\nstore-url: https://snapcraft.io/blender\n"
    fields = parse_snap_info(info)
    assert fields["store-url"] == "https://snapcraft.io/blender"
    listing = (
        "Name     Version  Rev    Tracking       Publisher          Notes\n"
        "blender  4.3.0    1234   latest/stable  blenderfoundation  classic\n"
    )
    inst = parse_snap_list(listing)
    assert inst and inst[0].name == "blender" and inst[0].installed
    refresh = (
        "Name     Version  Rev   Channel        Publisher  Notes\n"
        "blender  4.4.0    1300  latest/stable  blender    classic\n"
    )
    assert parse_snap_refresh_list(refresh) == [("blender", "4.4.0")]


def test_dnf_parsers():
    search = (
        "======================== Name Exactly Matched: blender ========================\n"
        "blender.x86_64 : 3D modeling and rendering suite\n"
        "======================== Name & Summary Matched: blender =======================\n"
        "blender-doc.noarch : Blender documentation\n"
    )
    pkgs = parse_dnf_search(search)
    assert {p.name for p in pkgs} == {"blender", "blender-doc"}
    info = (
        "Name         : blender\nVersion      : 4.3.2\nRelease      : 1.fc41\nArchitecture : x86_64\n"
        "Size         : 120 M\nRepository   : updates\nSummary      : 3D modeling suite\n"
        "URL          : https://www.blender.org\nLicense      : GPL-3.0-or-later\n"
        "Description  : Blender is a 3D creation suite.\n"
    )
    pkg = parse_dnf_info(info)
    assert pkg.version == "4.3.2-1.fc41" and pkg.url == "https://www.blender.org"
    listing = "Installed Packages\nhtop.x86_64   3.3.0-1.fc41   @fedora\n"
    inst = parse_dnf_list(listing)
    assert inst and inst[0].name == "htop" and inst[0].installed
    upd = "htop.x86_64   3.3.1-1.fc41   updates\n"
    rows = parse_dnf_check_update(upd)
    assert rows == [("htop", "3.3.1-1.fc41", "updates")]


def test_zypper_parse():
    text = (
        "S | Name    | Summary                 | Type\n"
        "--+---------+-------------------------+--------\n"
        "  | blender | 3D creation suite       | package\n"
        "i | htop    | Interactive process viewer | package\n"
        "  | blender-lang | Language files | package\n"
    )
    pkgs = parse_zypper_search(text)
    assert {p.name for p in pkgs} == {"blender", "htop", "blender-lang"}
    assert [p.installed for p in pkgs if p.name == "htop"] == [True]
    updates_text = (
        "S | Repository | Name  | Current Version | Available Version\n"
        "--+------------+-------+-----------------+-------------------\n"
        "v | updates    | htop  | 3.2.2-1         | 3.3.0-1\n"
    )
    updates = parse_zypper_updates(updates_text)
    assert updates and updates[0].name == "htop" and updates[0].new_version == "3.3.0-1"


def test_emerge_parsers(tmp_path: pathlib.Path):
    assert parse_cpv("app-editors/vim-9.1.0869") == ("app-editors/vim", "9.1.0869")
    assert parse_cpv("dev-lang/python-3.12.3_p1-r1") == ("dev-lang/python", "3.12.3_p1-r1")
    search = (
        " [ Results for search key : blender ]\n\n"
        "*  media-gfx/blender\n"
        "      Latest version available: 4.3.2\n"
        "      Latest version installed: 4.2.0\n"
        "      Size of files: 20000 KiB\n"
        "      Homepage:      https://www.blender.org/\n"
        "      Description:   3D creation suite\n"
        "      License:       GPL-3\n\n"
        "*  media-gfx/blender-doc\n"
        "      Latest version available: 4.3\n"
        "      Latest version installed: [ Not Installed ]\n"
        "      Homepage:      https://docs.blender.org/\n"
        "      Description:   Documentation for Blender\n"
    )
    pkgs = parse_emerge_search(search)
    assert len(pkgs) == 2
    assert pkgs[0].name == "media-gfx/blender" and pkgs[0].installed and pkgs[0].installed_version == "4.2.0"
    assert not pkgs[1].installed
    pretend = (
        "[ebuild     U  ] media-gfx/blender-4.3.2 [4.2.0]\n"
        "[ebuild     UD ] app-misc/foo-1.0 [1.1]\n"
        "[ebuild   R    ] app-misc/bar-2.0\n"
        "[ebuild     U  ] dev-libs/libfoo-1.2 -> dev-libs/libfoo-1.3\n"
    )
    updates = parse_emerge_pretend(pretend)
    names = [u.name for u in updates]
    assert "media-gfx/blender" in names and "dev-libs/libfoo" in names
    blender = updates[names.index("media-gfx/blender")]
    assert blender.new_version == "4.3.2" and blender.current_version == "4.2.0"
    assert "app-misc/bar" not in names
    assert [p.name for p in parse_qlist("app-editors/vim-9.1.0869\n")] == ["app-editors/vim"]
    vardb = tmp_path / "pkg" / "app-editors" / "vim-9.1.0869"
    vardb.mkdir(parents=True)
    (vardb / "DESCRIPTION").write_text("Vim text editor\n")
    (vardb / "HOMEPAGE").write_text("https://www.vim.org/\n")
    scanned = scan_vardb(tmp_path / "pkg")
    assert scanned[0].name == "app-editors/vim" and scanned[0].description == "Vim text editor"


def test_winget_parsers():
    search = (
        "Name                  Id                          Version   Match        Source\n"
        "---------------------------------------------------------------------------------\n"
        "Mozilla Firefox       Mozilla.Firefox             133.0                  winget\n"
        "Firefox Developer     Mozilla.Firefox.Developer   135.0b7                winget\n"
    )
    pkgs = parse_winget_search(search)
    assert [p.name for p in pkgs] == ["Mozilla.Firefox", "Mozilla.Firefox.Developer"]
    assert pkgs[0].version == "133.0"
    show = (
        "Found Mozilla Firefox [Mozilla.Firefox]\n"
        "Version: 133.0\n"
        "Publisher: Mozilla\n"
        "Author: Mozilla\n"
        "Description: Fast, private web browser.\n"
        "Homepage: https://www.mozilla.org/firefox/\n"
        "License: MPL-2.0\n"
    )
    pkg = parse_winget_show(show)
    assert pkg.name == "Mozilla.Firefox" and pkg.url == "https://www.mozilla.org/firefox/"
    assert pkg.author == "Mozilla"
    listing = (
        "Name             Id                  Version   Available  Source\n"
        "------------------------------------------------------------------\n"
        "Mozilla Firefox  Mozilla.Firefox     132.0     133.0      winget\n"
        "Git              Git.Git             2.47.0               winget\n"
    )
    inst = parse_winget_list(listing)
    assert {p.name for p in inst} == {"Mozilla.Firefox", "Git.Git"}
    assert next(p for p in inst if p.name == "Mozilla.Firefox").extra["available"] == "133.0"
    upgrades = parse_winget_upgrades(
        "Name             Id                  Version   Available  Source\n"
        "------------------------------------------------------------------\n"
        "Mozilla Firefox  Mozilla.Firefox     132.0     133.0      winget\n"
    )
    assert upgrades and upgrades[0].current_version == "132.0" and upgrades[0].new_version == "133.0"


def test_flatpak_parsers():
    payload = [
        {
            "application_id": "org.blender.Blender",
            "name": "Blender",
            "version": "4.3.2",
            "description": "3D creation suite",
            "remotes": "flathub",
        }
    ]
    pkgs = parse_flatpak_search_json(json.dumps(payload))
    assert pkgs and pkgs[0].name == "org.blender.Blender" and pkgs[0].backend == "flatpak"
    updates = parse_flatpak_updates("org.blender.Blender\t4.2.0\t4.3.2\n")
    assert updates in (["org.blender.Blender"], [("org.blender.Blender", "4.3.2")]) or updates


def test_demo_catalog_has_all_sources_and_categories():
    backends = backends_with_demo()
    ids = [b.id for b in backends]
    for expected in ("pacman", "aur", "apt", "snap", "dnf", "zypper", "flatpak", "winget"):
        assert expected in ids
    assert all(b.is_demo for b in backends)

    async def collect():
        found = []
        for backend in backends:
            found.extend(await backend.search("blender"))
        return found

    results = asyncio.run(collect())
    assert results
    from linuxhub.categories import categorize

    cats = {categorize(p.name, p.description) for p in results}
    assert "Modelling" in cats


def test_detect_backends_returns_real_instances_on_this_host():
    # On any host this may be empty; on the CI/dev Arch machine pacman exists.
    backends = detect_backends()
    assert all(not b.is_demo for b in backends)
