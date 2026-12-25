"""Distribution detection from /etc/os-release (and Windows fallbacks)."""

from __future__ import annotations

import platform
import re
import sys
from dataclasses import dataclass
from pathlib import Path

#: Map of distro IDs to a broad family used to pick package page URLs.
_FAMILY_BY_ID = {
    "arch": "arch",
    "archarm": "arch",
    "manjaro": "arch",
    "endeavouros": "arch",
    "garuda": "arch",
    "artix": "arch",
    "cachyos": "arch",
    "arcolinux": "arch",
    "debian": "debian",
    "ubuntu": "debian",
    "linuxmint": "debian",
    "pop": "debian",
    "elementary": "debian",
    "zorin": "debian",
    "kali": "debian",
    "raspbian": "debian",
    "devuan": "debian",
    "mx": "debian",
    "fedora": "fedora",
    "rhel": "fedora",
    "centos": "fedora",
    "rocky": "fedora",
    "almalinux": "fedora",
    "nobara": "fedora",
    "bazzite": "fedora",
    "opensuse": "suse",
    "opensuse-tumbleweed": "suse",
    "opensuse-leap": "suse",
    "sles": "suse",
    "sled": "suse",
    "suse": "suse",
    "windows": "windows",
}


@dataclass(frozen=True, slots=True)
class Distro:
    id: str = "linux"
    name: str = "Linux"
    pretty_name: str = "Linux"
    version: str = ""
    codename: str = ""
    family: str = "linux"
    like: tuple[str, ...] = ()

    @property
    def label(self) -> str:
        """Short label for the header, e.g. ``Arch Linux`` or ``Ubuntu 24.04``."""
        if self.codename:
            return self.pretty_name or f"{self.name} {self.codename}"
        return self.pretty_name or self.name


def parse_os_release(text: str) -> dict[str, str]:
    """Parse ``/etc/os-release`` style ``KEY=value`` content."""
    data: dict[str, str] = {}
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        value = value.replace('\\"', '"').replace("\\'", "'").replace("\\\\", "\\")
        data[key.strip()] = value
    return data


def _family(identifier: str, like: tuple[str, ...]) -> str:
    for candidate in (identifier, *like):
        family = _FAMILY_BY_ID.get(candidate.lower())
        if family:
            return family
    if "arch" in like:
        return "arch"
    if "debian" in like or "ubuntu" in like:
        return "debian"
    if "fedora" in like or "rhel" in like:
        return "fedora"
    if "suse" in like:
        return "suse"
    return "linux"


def distro_from_os_release(text: str) -> Distro:
    data = parse_os_release(text)
    identifier = (data.get("ID") or "linux").lower()
    like = tuple(part.lower() for part in (data.get("ID_LIKE") or "").split() if part)
    name = data.get("NAME") or identifier.capitalize()
    pretty = data.get("PRETTY_NAME") or " ".join(p for p in (name, data.get("VERSION", "")) if p)
    return Distro(
        id=identifier,
        name=name,
        pretty_name=pretty,
        version=data.get("VERSION_ID", ""),
        codename=data.get("VERSION_CODENAME") or data.get("UBUNTU_CODENAME", ""),
        family=_family(identifier, like),
        like=like,
    )


def detect_distro(os_release_path: str | Path = "/etc/os-release") -> Distro:
    """Detect the running distribution, preferring ``/etc/os-release``."""
    if sys.platform.startswith("win"):
        release = platform.release()
        version = platform.version()
        return Distro(
            id="windows",
            name="Windows",
            pretty_name=f"Windows {release}".strip(),
            version=version,
            family="windows",
        )
    path = Path(os_release_path)
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return Distro(name=platform.system() or "Linux", pretty_name=f"{platform.system() or 'Linux'} {platform.release()}".strip())
    return distro_from_os_release(text)


def strip_html(html: str) -> str:
    """Very small HTML-to-text helper used for store descriptions."""
    text = re.sub(r"(?is)<(script|style).*?>.*?</\1>", " ", html)
    text = re.sub(r"(?i)<br\s*/?>|</p>|</li>|</div>|</h[1-6]>", "\n", text)
    text = re.sub(r"(?i)<li[^>]*>", "• ", text)
    text = re.sub(r"(?s)<[^>]+>", "", text)
    text = (
        text.replace("&nbsp;", " ")
        .replace("&amp;", "&")
        .replace("&lt;", "<")
        .replace("&gt;", ">")
        .replace("&quot;", '"')
        .replace("&#39;", "'")
        .replace("&apos;", "'")
    )
    lines = [re.sub(r"[ \t]+", " ", line).strip() for line in text.splitlines()]
    return "\n".join(line for line in lines if line)
