"""Core data models shared by backends and the UI."""

from __future__ import annotations

import shlex
from dataclasses import dataclass, field
from typing import Any


@dataclass(slots=True)
class Package:
    """A package as returned by a search, detail lookup or installed listing."""

    backend: str
    name: str
    version: str = ""
    description: str = ""
    source: str = ""
    author: str = ""
    url: str = ""
    installed: bool = False
    installed_version: str = ""
    votes: int = 0
    popularity: float = 0.0
    extra: dict[str, Any] = field(default_factory=dict)

    @property
    def key(self) -> str:
        return f"{self.backend}:{self.name}"


@dataclass(slots=True)
class Update:
    """An available upgrade for an installed package."""

    backend: str
    name: str
    current_version: str = ""
    new_version: str = ""
    source: str = ""

    @property
    def key(self) -> str:
        return f"{self.backend}:{self.name}"


@dataclass(slots=True)
class Command:
    """A command the UI may run on behalf of a backend."""

    argv: list[str]
    sudo: bool = True
    label: str = ""

    @property
    def display(self) -> str:
        text = shlex.join([str(part) for part in self.argv])
        return f"sudo {text}" if self.sudo else text
