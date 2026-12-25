"""Command line entry point for linuxhub."""

from __future__ import annotations

import argparse
import asyncio
import sys

from . import __version__


def _print_detect() -> int:
    from .backends import backend_status
    from .distro import detect_distro

    distro = detect_distro()
    print(f"linuxhub {__version__}")
    print(f"Distribution: {distro.label} (id={distro.id}, family={distro.family})")
    print("Package managers:")
    for backend_id, label, available, description in backend_status(distro):
        mark = "✓" if available else "·"
        name = f"{backend_id}" + (f" ({label})" if label and label != backend_id else "")
        print(f"  [{mark}] {name:<22} {description}")
    from .hub import Hub

    hub = Hub(distro=distro)
    active = ", ".join(hub.backend_ids) or "none"
    print(f"Active backends: {active}")
    return 0


async def _search(query: str, limit: int = 40, category: str | None = None) -> int:
    from .categories import categorize, matches_filter
    from .hub import Hub

    hub = Hub()
    if not hub.backends:
        print("No supported package manager found on this system.", file=sys.stderr)
        return 1
    outcome = await hub.search(query)
    rows = outcome.packages
    if category:
        wanted = category.strip()
        rows = [pkg for pkg in rows if matches_filter(categorize(pkg.name, pkg.description), wanted)]
    if outcome.errors:
        for backend_id, message in outcome.errors.items():
            print(f"warning: {backend_id}: {message}", file=sys.stderr)
    if not rows:
        print(f"No results for '{query}'.")
        return 0
    for pkg in rows[:limit]:
        installed = "installed" if pkg.installed else "         "
        cat = categorize(pkg.name, pkg.description)
        desc = " ".join(pkg.description.split())
        print(f"{pkg.backend:<8} {pkg.name:<32} {pkg.version:<16} {cat:<10} {installed}  {desc[:70]}")
    if len(rows) > limit:
        print(f"… and {len(rows) - limit} more")
    return 0


async def _installed() -> int:
    from .hub import Hub

    hub = Hub()
    packages = await hub.installed(refresh=True)
    for pkg in packages:
        print(f"{pkg.backend:<8} {pkg.name:<32} {pkg.installed_version or pkg.version:<18} {pkg.description[:60]}")
    print(f"Total: {len(packages)} installed package(s) across {', '.join(hub.backend_ids) or 'no backend'}")
    return 0


async def _upgradable() -> int:
    from .hub import Hub

    hub = Hub()
    updates = await hub.updates(refresh=True)
    for upd in updates:
        print(f"{upd.backend:<8} {upd.name:<32} {upd.current_version:<18} -> {upd.new_version}")
    print(f"Total: {len(updates)} update(s) available")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="linuxhub",
        description="linuxhub — search, install, remove and update packages across distro package managers.",
    )
    parser.add_argument("--version", action="version", version=f"linuxhub {__version__}")
    parser.add_argument("--detect", action="store_true", help="show detected distribution and package managers, then exit")
    parser.add_argument("--search", metavar="QUERY", help="search all active package managers and print results (no TUI)")
    parser.add_argument("--category", metavar="NAME", help="with --search: only show packages in a category (Browsers, Privacy, VPNs, Games, Utilities, WM's, Modelling, Other)")
    parser.add_argument("--installed", action="store_true", help="list installed packages and exit")
    parser.add_argument("--upgradable", action="store_true", help="list available updates and exit")
    parser.add_argument("--demo", action="store_true", help="launch the TUI with a built-in demo catalog (no system changes)")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.detect:
        return _print_detect()
    if args.search is not None:
        return asyncio.run(_search(args.search, category=args.category))
    if args.installed:
        return asyncio.run(_installed())
    if args.upgradable:
        return asyncio.run(_upgradable())

    from .app import LinuxHubApp

    app = LinuxHubApp(demo=args.demo)
    app.run()
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
