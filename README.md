# LinuxHub

A terminal package-manager hub for Linux and Windows, built with
[Textual](https://textual.textualize.io/). One search box fans out to every
package manager on your machine, shows the source link, author/maintainer and
description, and runs install / remove / upgrade commands only after you
confirm the exact command that will be executed.

![LinuxHub demo screenshot](docs/screenshot.svg)

```
◆ LinuxHub  v0.1.1                      Arch Linux · pacman  AUR  flatpak
┌ Search ───────────────────────────────────────────────────────────────────┐
│ Search packages…  try “firefox”, “image editor”, “neovim”      [ Search ] │
│ ● pacman  ● AUR  ● flatpak                                                │
│ ● All  ○ Browsers  ○ Privacy  ○ VPNs  ○ Games  ○ Utilities  ○ WM's  ○ …    │
│ ┌ Source │ Package │ Version │ Category │ Description ──────────────┐    │
│ │ pacman │ blender │ 4.3.2-1 │ Modelling│ 3D creation suite …    ✓  │    │
│ └──────────────────────────────────────────────────────────────────┘ [details]
│ Installed   Updates                                                       │
└───────────────────────────────────────────────────────────────────────────┘
```

## Features

- **One search, every source.** Queries are sent in parallel to pacman, the AUR
  (via `yay`/`paru` or the AUR RPC), apt/dpkg, snap, dnf, zypper, flatpak,
  Portage (`emerge`) and Windows Package Manager (`winget`). Only the package
  managers actually present on the machine are enabled; each source chip in
  the search bar can be switched on or off.
- **Details before installing.** Selecting a package shows its version, source
  repository, author / maintainer, upstream home link, package page, AUR votes
  and popularity, sizes, dependencies and the full description.
- **Categories.** Filters for **Browsers**, **Privacy**, **VPNs**, **Games**,
  **Utilities**, **WM's** and **Modelling** (plus *Other* for uncategorised packages) sit under the source
  chips and as a column in the results table. Classification is a transparent
  keyword table over name + description (`src/linuxhub/categories.py`).
- **Ask first, then run.** Every install, remove and upgrade opens a
  confirmation dialog showing the exact command line. Output is streamed live
  in an operation screen with a success/failure banner.
- **Installed & Updatable tabs.** Browse all installed packages across sources,
  filter them locally, remove one with confirmation; see every available
  update and upgrade one package or all of them (`a` / Upgrade All).
- **Sudo without hiding it.** Privileged commands go through `sudo`; a password
  prompt appears only when sudo actually needs one (a cached sudo timestamp is
  reused). Passwords are sent only to sudo's stdin and are never written to
  disk, logs or config.
- **Read-only demo mode.** `linuxhub --demo` loads a built-in catalog with
  every source type so you can explore the UI without changing anything.
- **No telemetry, no config files, no daemon.** LinuxHub only runs package
  manager commands (read commands for search/list; the displayed command for
  operations).

## Supported package managers

| Source | Search | Installed list | Updates | Install / Remove / Upgrade |
| --- | --- | --- | --- | --- |
| `pacman` (Arch) | `pacman -Ss` | `pacman -Qi` | `pacman -Qu` | `pacman -S` / `-Rns` / `-Syu` |
| `aur` (Arch) | AUR RPC v5 | from pacman | `yay -Qua` / `paru -Qua` | `yay -S` / `pacman -Rns` / `yay -Syu` |
| `apt` + `dpkg` (Debian/Ubuntu/Mint) | `apt-cache search` | `dpkg-query` | `apt list --upgradable` | `apt-get install` / `remove` / `upgrade` |
| `dpkg` | local dpkg database search | (reported by apt) | — | removal via `apt-get` |
| `snap` | `snap find` | `snap list` | `snap refresh --list` | `snap install` / `remove` / `refresh` |
| `dnf` (Fedora/RHEL/Rocky/Alma) | `dnf search` | `dnf list --installed` | `dnf check-update` | `dnf install` / `remove` / `upgrade` |
| `zypper` (openSUSE/SLE) | `zypper search` | `zypper search -i -s` | `zypper list-updates` | `zypper install` / `remove` / `update` |
| `flatpak` (Flathub) | Flathub API + `flatpak` | `flatpak list` | `flatpak remote-ls --updates` | `flatpak install` / `uninstall` / `update` |
| `emerge` (Gentoo) | `emerge --search` | `/var/db/pkg` + `qlist` | `emerge --pretend --update @world` | `emerge` / `--unmerge` / `-uDN @world` |
| `winget` (Windows) | `winget search` | `winget list` | `winget upgrade` | `winget install` / `uninstall` / `upgrade` |

Unsupported or missing managers are simply skipped; `linuxhub --check` prints
which distribution and sources were detected.

## Install

### Prebuilt Linux executable

Download `linuxhub-linux-x86_64` from the
[Releases](https://github.com/Destan-rpiman/linuxhub/releases/latest) page,
make it executable and run it:

```sh
chmod +x linuxhub-linux-x86_64
./linuxhub-linux-x86_64
```

### From source

```sh
git clone https://github.com/Destan-rpiman/linuxhub.git
cd linuxhub
python -m pip install --user pipx
pipx install .
# or: python -m pip install .
linuxhub
```

### Windows

The Textual UI and the `winget` backend run on Windows. Download
`linuxhub-windows-x86_64.exe` from the
[Releases](https://github.com/Destan-rpiman/linuxhub/releases/latest) page and
run it in Windows Terminal (or install it through the winget manifest in
[`packaging/winget/`](packaging/winget)). See
[Windows and winget](#windows-and-winget) for details and how to submit the
manifest to [microsoft/winget-pkgs](https://github.com/microsoft/winget-pkgs).

## Usage

```text
linuxhub                 # open the TUI
linuxhub blender         # open the TUI with a pre-filled search
linuxhub --demo          # explore the TUI with built-in sample data (read-only)
linuxhub --check         # print detected distro and package managers, then exit
linuxhub --version
```

### Keyboard shortcuts

| Key | Action |
| --- | --- |
| `Ctrl+1` / `Ctrl+2` / `Ctrl+3` | Switch between Search, Installed and Updates |
| `/` | Focus the search box |
| `Enter` | Confirm a dialog · install the highlighted search result · remove/upgrade the selected package · close the operation screen |
| `y` / `Esc` | Confirm / cancel a dialog |
| `a` | Updates tab: upgrade everything |
| `F5` | Refresh the current tab |
| `F1` / `?` | Help and detected-sources overview |
| `q` / `Ctrl+Q` | Quit |

On the Search tab, type at least one character — results arrive automatically
after a short debounce while the status line shows how many sources have
answered. Click the source chips to include/exclude managers and the category
chips (**All · Browsers · Privacy · VPNs · Games · Utilities · WM's · Modelling · Other**) to filter the
results. Click a row (or press `Enter`) to start the install flow.

### How an operation runs

1. The highlighted package's executable command is shown in a confirmation
   dialog (for example `$ sudo pacman -S --noconfirm --needed neovim`).
2. If the command needs sudo and sudo cannot run without a password, a masked
   prompt appears; the password is validated with `sudo -S -v` and then only
   `sudo -n <command>` is executed. A keep-alive refreshes the timestamp while
   long operations run.
3. Output streams live into the operation screen. On success the installed
   and update lists refresh; on failure the exit code is shown and the error
   stays visible in the log.

Demo sources (`--demo`) are always read-only: operations show a notice instead
of running.

## Categories

| Category | Examples detected by the classifier |
| --- | --- |
| **Browsers** | firefox, librewolf, chromium, brave, qutebrowser, vivaldi, tor-browser, lynx/w3m, browser extensions |
| **Privacy** | keepassxc, bitwarden, veracrypt, bleachbit, tor, onionshare, gpg, adblockers, hardened/encrypted tools |
| **VPNs** | mullvad-vpn, wireguard-tools, tailscale, zerotier, openvpn, openconnect, strongswan, shadowsocks, sing-box, hiddify |
| **Games** | steam, lutris, supertuxkart, retroarch, emulators, wine/proton, game engines |
| **Utilities** | terminals, editors, file managers, system monitors, archives, backup/sync, media players |
| **WM's** | window managers, Wayland compositors, bars, launchers/notification daemons, desktop environments |
| **Modelling** | blender, freecad, openscad, kicad, mesh/CAD/3D printing tools, renderers, image/vector editors |
| **Other** | anything that matches no keyword |

Unmatched packages stay in *Other* rather than being silently mislabelled;
extend `_KEYWORDS` in `src/linuxhub/categories.py` to tune the classifier.

## Windows and winget

- **winget backend** — on Windows, `winget` is detected automatically and joins
  search, installed, updates and operations alongside any other source.
- **Windows executable** — `.github/workflows/release.yml` builds
  `linuxhub-windows-x86_64.exe` with PyInstaller on `windows-latest` for every
  `v*` tag and attaches it (plus the winget manifests) to the GitHub Release.
- **winget manifest** — `packaging/winget/` contains the three-part manifest
  for package identifier `Destan-rpiman.LinuxHub` (version, installer with the
  released exe's SHA-256, default locale). Install locally from the manifest or
  submit it to `microsoft/winget-pkgs` with:

  ```powershell
  winget validate --manifest packaging\winget
  winget install --id Destan-rpiman.LinuxHub --exact
  ```

## Development

```sh
python -m venv .venv
.venv/bin/pip install textual pytest pytest-asyncio pyinstaller rich
.venv/bin/python -m pytest            # 27 unit + Textual pilot tests
PYTHONPATH=src .venv/bin/python -m linuxhub --demo
```

Build the single-file Linux executable:

```sh
.venv/bin/pyinstaller --clean --noconfirm packaging/linuxhub.spec
./dist/linuxhub --version
```

### Layout

```text
src/linuxhub/
├── app.py          Textual application (Search, Installed, Updates)
├── screens.py      Confirm, sudo password, streaming operation, help modals
├── widgets.py      Details panel, source/category chips, rich renderables
├── theme.py        colour palette and Textual theme
├── categories.py   Browsers / Privacy / VPNs / Games / Utilities / WM's / Modelling classifier
├── distro.py       /etc/os-release detection + Windows fallback
├── models.py       Package, Update, Command
├── proc.py         async subprocess helpers (capture + streaming)
├── sudo.py         sudo validation, cached timestamp, keep-alive
├── demo.py         read-only demo catalog (one backend per source)
└── backends/       pacman, aur, apt, dpkg, snap, dnf, zypper, flatpak, emerge, winget
tests/              parser, category and Textual pilot tests
packaging/          PyInstaller spec + winget manifest templates
```

## Safety notes

- Always read the confirmation dialog: it is the exact command that runs.
- LinuxHub does not implement package-manager logic itself; it calls the real
  tools with their normal flags (`--noconfirm`, `-y` etc. are included because
  the UI has already asked you).
- AUR packages are built by `yay`/`paru` as your user; review PKGBUILDs as usual.
- No credentials, tokens or passwords are stored by LinuxHub.
- The protocol/commands are only as safe as the package managers you have
  configured; run real installations only from a trusted terminal session.

## License

MIT © 2026 Destan-rpiman. See [LICENSE](LICENSE).
