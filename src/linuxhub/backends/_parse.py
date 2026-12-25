"""Shared parsing helpers for package manager command output."""

from __future__ import annotations

import re
from datetime import datetime, timezone

_ANSI_RE = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]|\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)|\x1b[@-Z\\-_]")
_BLOCK_SPLIT = re.compile(r"\n[ \t]*\n")


def strip_ansi(text: str) -> str:
    """Remove ANSI escape sequences (colours, cursor moves, OSC links)."""
    return _ANSI_RE.sub("", text)


def split_blocks(text: str) -> list[str]:
    return [block for block in _BLOCK_SPLIT.split(text.strip()) if block.strip()]


def parse_key_values(text: str, sep: str = ":") -> dict[str, str]:
    """Parse ``Key : value`` blocks with indented continuation lines.

    Used for pacman/dnf/apt-style output. Keys keep their original casing.
    Continuation lines (starting with whitespace) are appended to the value
    of the previous key, joined by newlines.
    """
    fields: dict[str, str] = {}
    current: str | None = None
    for raw in text.splitlines():
        if not raw.strip():
            continue
        if raw[0] in " \t":
            if current is not None:
                joined = fields[current]
                addition = raw.strip()
                fields[current] = f"{joined}\n{addition}" if joined else addition
            continue
        key, found, value = raw.partition(sep)
        key = key.strip()
        if not found or not key:
            current = None
            continue
        fields[key] = value.strip()
        current = key
    return fields


def parse_fixed_table(text: str, headers: list[str]) -> list[dict[str, str]]:
    """Parse a space-aligned table by locating columns from the header row.

    Works for ``snap find``, ``snap list`` and ``winget`` tables: the header
    line must contain every name in *headers*; column boundaries are the
    positions of those names, so spaces inside cells are preserved.
    """
    lines = text.splitlines()
    header_index = -1
    positions: dict[str, int] = {}
    for index, line in enumerate(lines):
        pos = {name: line.find(name) for name in headers}
        if all(value >= 0 for value in pos.values()):
            header_index = index
            positions = pos
            break
    if header_index < 0:
        return []

    ordered = sorted(headers, key=lambda name: positions[name])
    starts = [positions[name] for name in ordered]
    rows: list[dict[str, str]] = []
    for raw in lines[header_index + 1 :]:
        line = raw.rstrip()
        if not line.strip():
            continue
        stripped = line.strip()
        if set(stripped) <= set("-=─— "):
            continue  # separator line
        if len(line) <= starts[0]:
            continue
        cells: dict[str, str] = {}
        for idx, name in enumerate(ordered):
            start = starts[idx]
            end = starts[idx + 1] if idx + 1 < len(starts) else None
            cells[name] = line[start:end].strip() if end is not None else line[start:].strip()
        rows.append(cells)
    return rows


def parse_columns_table(text: str, known_headers: list[str], first: str = "Name") -> list[dict[str, str]]:
    """Like :func:`parse_fixed_table`, but auto-detects which headers exist.

    The header row is the first line that contains *first* and at least one
    other known header. Useful for snap tables whose columns vary slightly
    between versions.
    """
    lines = text.splitlines()
    for index, line in enumerate(lines):
        found = [name for name in known_headers if re.search(rf"(?<![\w-]){re.escape(name)}(?![\w-])", line)]
        if first in found and len(found) >= 2:
            found.sort(key=lambda name: line.find(name))
            # Make sure the first column really is the marker column.
            if found[0] != first:
                continue
            table_text = "\n".join([line, *lines[index + 1 :]])
            return parse_fixed_table(table_text, found)
    return []


def parse_pipe_table(text: str, required: list[str]) -> list[dict[str, str]]:
    """Parse pipe-delimited tables such as ``zypper search -s`` output."""
    lines = text.splitlines()
    header_index = -1
    headers: list[str] = []
    wanted = [name.lower() for name in required]
    for index, line in enumerate(lines):
        if "|" not in line:
            continue
        cells = [cell.strip() for cell in line.split("|")]
        lower = [cell.lower() for cell in cells]
        if all(name in lower for name in wanted):
            header_index = index
            headers = lower
            break
    if header_index < 0:
        return []

    rows: list[dict[str, str]] = []
    for raw in lines[header_index + 1 :]:
        if "|" not in raw:
            continue
        cells = [cell.strip() for cell in raw.split("|")]
        if all(set(cell) <= set("-+ ") for cell in cells):
            continue
        if len(cells) < len(headers):
            cells.extend([""] * (len(headers) - len(cells)))
        rows.append(dict(zip(headers, cells[: len(headers)])))
    return rows


def epoch_to_date(value: object) -> str:
    """Format a unix timestamp (seconds) as YYYY-MM-DD, or '' when unknown."""
    try:
        stamp = int(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return ""
    if stamp <= 0:
        return ""
    return datetime.fromtimestamp(stamp, tz=timezone.utc).strftime("%Y-%m-%d")


def human_size(num_bytes: int | float) -> str:
    """Format a byte count as a short human readable string."""
    size = float(num_bytes)
    for unit in ("B", "KiB", "MiB", "GiB", "TiB"):
        if abs(size) < 1024 or unit == "TiB":
            if unit == "B":
                return f"{int(size)} B"
            return f"{size:.1f} {unit}"
        size /= 1024
    return f"{size:.1f} TiB"
