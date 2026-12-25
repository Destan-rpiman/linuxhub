"""DNF backend — Fedora, RHEL, Rocky, AlmaLinux and derivatives."""

from __future__ import annotations

import re
import shutil

from .. import proc
from ..models import Command, Package, Update
from ._parse import parse_key_values, split_blocks
from .base import Backend, BackendError, rank_packages

_ARCH_RE = re.compile(
    r"\.(x86_64|noarch|i686|i386|i586|aarch64|armv7hl|armhfp|ppc64le|s390x|riscv64|src)$"
)
_ROW_RE = re.compile(r"^(\S+?)\s*:\s*(.*)$")


def _strip_arch(name_arch: str) -> str:
    stripped = _ARCH_RE.sub("", name_arch)
    if stripped != name_arch:
        return stripped
    return name_arch.rsplit(".", 1)[0] if "." in name_arch else name_arch


def parse_dnf_search(text: str) -> list[Package]:
    """Parse ``dnf search`` output including its ``== Name Matched ==`` headers."""
    by_name: dict[str, Package] = {}
    rank = 2
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        if line.startswith("=") and line.endswith("="):
            label = line.strip("= ").lower()
            if "exactly matched" in label:
                rank = 0
            elif "name matched" in label:
                rank = 1
            elif "summary matched" in label or "description matched" in label:
                rank = 3
            else:
                rank = 2
            continue
        match = _ROW_RE.match(line)
        if not match:
            continue
        name_arch, description = match.groups()
        if " " in name_arch or "." not in name_arch and not name_arch:
            continue
        name = _strip_arch(name_arch)
        existing = by_name.get(name)
        if existing is None:
            pkg = Package(
                backend="dnf",
                name=name,
                description=description.strip(),
                source="dnf",
                extra={"rank": rank},
            )
            by_name[name] = pkg
        else:
            if rank < int(existing.extra.get("rank", 9)):
                existing.extra["rank"] = rank
            if not existing.description:
                existing.description = description.strip()
    return list(by_name.values())


def parse_dnf_info(text: str) -> Package | None:
    """Parse one ``dnf info`` block."""
    for block in split_blocks(text):
        fields = parse_key_values(block)
        name = fields.get("Name")
        if not name or "Version" not in fields:
            continue
        version = fields.get("Version", "")
        release = fields.get("Release", "")
        full_version = f"{version}-{release}" if release else version
        url = fields.get("URL", "")
        author = fields.get("Packager", "") or fields.get("Maintainer", "")
        return Package(
            backend="dnf",
            name=name,
            version=full_version,
            description=fields.get("Description", "") or fields.get("Summary", ""),
            source=fields.get("Repository", "") or fields.get("From repo", "") or "dnf",
            author=author,
            url=url,
            extra={
                "summary": fields.get("Summary", ""),
                "arch": fields.get("Architecture", ""),
                "release": release,
                "size": fields.get("Size", ""),
                "license": fields.get("License", ""),
                "source_rpm": fields.get("Source", ""),
                "repo": fields.get("Repository", "") or fields.get("From repo", ""),
            },
        )
    return None


def parse_dnf_list(text: str) -> list[Package]:
    """Parse ``dnf list --installed`` rows (``name.arch version repo``)."""
    packages: list[Package] = []
    skip_prefixes = (
        "Installed Packages",
        "Available Packages",
        "Last metadata",
        "Extra Packages",
        "Updating",
    )
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith(skip_prefixes):
            continue
        parts = line.split()
        if len(parts) < 3 or " " in parts[0]:
            continue
        name_arch, version, repo = parts[0], parts[1], parts[2]
        if not _ARCH_RE.search(name_arch):
            continue
        packages.append(
            Package(
                backend="dnf",
                name=_strip_arch(name_arch),
                version=version,
                source=repo,
                installed=True,
                installed_version=version,
                extra={"repo": repo},
            )
        )
    return packages


def parse_dnf_check_update(text: str) -> list[tuple[str, str, str]]:
    """Parse ``dnf check-update`` rows: ``(name, new_version, repo)``."""
    updates: list[tuple[str, str, str]] = []
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        if line.startswith("Obsoleting Packages"):
            break
        if line.startswith("Last metadata") or line.startswith("Security:"):
            continue
        parts = line.split()
        if len(parts) < 3:
            continue
        name_arch, version, repo = parts[0], parts[1], parts[2]
        suffix = _ARCH_RE.search(name_arch)
        if not suffix:
            continue
        updates.append((name_arch[: suffix.start()], version, repo))
    return updates


class DnfBackend(Backend):
    id = "dnf"
    label = "dnf"
    description = "Fedora / RHEL / Rocky / AlmaLinux repositories"

    @classmethod
    def available(cls) -> bool:
        return shutil.which("dnf") is not None

    def _package_page(self, name: str) -> str:
        if self.distro and self.distro.family == "fedora":
            return f"https://packages.fedoraproject.org/pkgs/{name}/"
        return ""

    async def search(self, query: str) -> list[Package]:
        terms = [token for token in query.split() if token]
        if not terms:
            return []
        result = await proc.run(["dnf", "-q", "search", *terms], timeout=45)
        if result.returncode != 0:
            output = (result.stderr + "\n" + result.stdout).lower()
            if "no matches found" in output or "no match" in output:
                return []
            message = (result.stderr or result.stdout).strip()
            if message:
                raise BackendError(message.splitlines()[-1])
            return []
        return rank_packages(parse_dnf_search(result.stdout), query, limit=80)

    async def info(self, pkg: Package) -> Package:
        result = await proc.run(["dnf", "-q", "info", "--color", "never", pkg.name], timeout=30)
        parsed = parse_dnf_info(result.stdout) if result.ok else None
        if parsed is None:
            return pkg
        page = self._package_page(pkg.name)
        if page:
            parsed.extra["package_page"] = page
        return parsed

    def install_cmd(self, pkg: Package) -> Command:
        return Command(["dnf", "install", "-y", pkg.name], sudo=True)

    def remove_cmd(self, pkg: Package) -> Command:
        return Command(["dnf", "remove", "-y", pkg.name], sudo=True)

    def update_cmd(self, upd: Update) -> Command:
        return Command(["dnf", "upgrade", "-y", upd.name], sudo=True)

    def upgrade_all_cmd(self) -> Command | None:
        return Command(["dnf", "upgrade", "-y"], sudo=True)

    async def list_installed(self) -> list[Package]:
        result = await proc.run(["dnf", "-q", "list", "--installed", "--color", "never"], timeout=45)
        if not result.ok:
            return []
        return parse_dnf_list(result.stdout)

    async def list_updates(self) -> list[Update]:
        result = await proc.run(["dnf", "-q", "check-update", "--color", "never"], timeout=60)
        if result.returncode not in (0, 100):
            return []
        rows = parse_dnf_check_update(result.stdout)
        if not rows:
            return []
        current: dict[str, str] = {}
        installed = await proc.run(["dnf", "-q", "list", "--installed", "--color", "never"], timeout=45)
        if installed.ok:
            current = {pkg.name: pkg.version for pkg in parse_dnf_list(installed.stdout)}
        return [
            Update(
                backend="dnf",
                name=name,
                current_version=current.get(name, ""),
                new_version=new_version,
                source=repo,
            )
            for name, new_version, repo in rows
        ]
