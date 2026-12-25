"""Colour palette and Textual theme for LinuxHub."""

from __future__ import annotations

from textual.theme import Theme

#: Raw colours, shared between CSS variables and Rich renderables.
PALETTE = {
    "bg": "#0b1020",
    "surface": "#0f1729",
    "panel": "#121c33",
    "panel_hi": "#1a2846",
    "border": "#26344f",
    "border_soft": "#1a2540",
    "text": "#e6edf7",
    "muted": "#8b9bb4",
    "dim": "#5f708c",
    "accent": "#38bdf8",
    "accent_soft": "#7dd3fc",
    "violet": "#a78bfa",
    "pink": "#f472b6",
    "green": "#34d399",
    "amber": "#fbbf24",
    "red": "#f87171",
}

#: Name used to register the theme on the app.
THEME_NAME = "linuxhub"

THEME = Theme(
    name=THEME_NAME,
    primary=PALETTE["accent"],
    secondary=PALETTE["violet"],
    accent=PALETTE["pink"],
    success=PALETTE["green"],
    warning=PALETTE["amber"],
    error=PALETTE["red"],
    foreground=PALETTE["text"],
    background=PALETTE["bg"],
    surface=PALETTE["surface"],
    panel=PALETTE["panel"],
    dark=True,
    variables={
        "lh-bg": PALETTE["bg"],
        "lh-surface": PALETTE["surface"],
        "lh-panel": PALETTE["panel"],
        "lh-panel-hi": PALETTE["panel_hi"],
        "lh-border": PALETTE["border"],
        "lh-border-soft": PALETTE["border_soft"],
        "lh-text": PALETTE["text"],
        "lh-muted": PALETTE["muted"],
        "lh-dim": PALETTE["dim"],
        "lh-accent": PALETTE["accent"],
        "lh-accent-soft": PALETTE["accent_soft"],
        "lh-violet": PALETTE["violet"],
        "lh-pink": PALETTE["pink"],
        "lh-green": PALETTE["green"],
        "lh-amber": PALETTE["amber"],
        "lh-red": PALETTE["red"],
    },
)
