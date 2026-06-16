"""
ui/theme.py
===========
Black glassmorphism theme: colours, fonts, and reusable widget-style dicts.

CustomTkinter cannot do real CSS blur, so the "glass" look is faked with
layered, slightly-different dark fills plus a 1px subtle border. Fonts are
resolved at runtime against the families actually installed so the app looks
right on both Windows and Lubuntu (which usually lacks "Courier New").
"""

from __future__ import annotations

import tkinter.font as tkfont

# ---------------------------------------------------------------------------
# Palette
# ---------------------------------------------------------------------------
COLOR_BG = "#000000"            # pure black background
COLOR_BG_SOFT = "#0a0a0a"       # very dark alternate
COLOR_PANEL = "#1a1a1a"         # glass panel fill
COLOR_PANEL_2 = "#141414"       # card fill (layered, slightly darker)
COLOR_BORDER = "#2a2a2a"        # subtle glass border
COLOR_ACCENT = "#00d4ff"        # electric blue
COLOR_ACCENT_2 = "#7c3aed"      # violet
COLOR_TEXT = "#e6e6e6"
COLOR_TEXT_DIM = "#8a8a8a"
COLOR_DANGER = "#ff4d4f"
COLOR_WARN = "#ffb020"
COLOR_OK = "#3ddc84"

# Type badge colours (per spec)
TYPE_COLORS = {
    "api_key": "#00d4ff",       # electric blue
    "database_url": "#ff9500",  # orange
    "jwt_secret": "#7c3aed",    # violet
    "oauth_token": "#7c3aed",   # violet
    "private_key": "#ff4d4f",   # red
    "general": "#5a5a5a",       # neutral grey
}

# ---------------------------------------------------------------------------
# Fonts — resolved after the Tk root exists
# ---------------------------------------------------------------------------
MONO_FALLBACKS = ["Courier New", "Courier", "DejaVu Sans Mono",
                  "Liberation Mono", "Ubuntu Mono", "monospace"]
SANS_FALLBACKS = ["Segoe UI", "Helvetica Neue", "Arial",
                  "DejaVu Sans", "Ubuntu", "sans-serif"]

_mono_family = "Courier New"
_sans_family = "Segoe UI"


def init_fonts() -> None:
    """Pick the first installed family from each fallback list.

    Must be called *after* a Tk root has been created.
    """
    global _mono_family, _sans_family
    try:
        families = set(tkfont.families())
    except Exception:
        return
    _mono_family = next((f for f in MONO_FALLBACKS if f in families), MONO_FALLBACKS[0])
    _sans_family = next((f for f in SANS_FALLBACKS if f in families), SANS_FALLBACKS[0])


def mono() -> str:
    return _mono_family


def sans() -> str:
    return _sans_family


# Font tuples (no CTkFont -> no hidden root dependency at import time)
def font_h1():     return (sans(), 28, "bold")
def font_h2():     return (sans(), 16, "bold")
def font_body():   return (sans(), 13)
def font_small():  return (sans(), 11)
def font_button(): return (sans(), 13, "bold")
def font_key():    return (mono(), 14, "bold")
def font_mono():   return (mono(), 13)
def font_badge():  return (sans(), 10, "bold")


# ---------------------------------------------------------------------------
# Reusable widget-style dicts
# ---------------------------------------------------------------------------
def glass_panel():
    return dict(fg_color=COLOR_PANEL, border_color=COLOR_BORDER,
                border_width=1, corner_radius=14)


def glass_card():
    return dict(fg_color=COLOR_PANEL_2, border_color=COLOR_BORDER,
                border_width=1, corner_radius=12)


def accent_button():
    return dict(fg_color=COLOR_ACCENT, hover_color="#33ddff",
                text_color="#04121a", corner_radius=10, border_width=0,
                font=font_button())


def violet_button():
    return dict(fg_color=COLOR_ACCENT_2, hover_color="#9460f0",
                text_color="#ffffff", corner_radius=10, border_width=0,
                font=font_button())


def ghost_button():
    return dict(fg_color="transparent", hover_color="#1f1f1f",
                text_color=COLOR_TEXT, corner_radius=10, border_width=1,
                border_color=COLOR_ACCENT, font=font_button())


def danger_button():
    return dict(fg_color="transparent", hover_color="#2a1414",
                text_color=COLOR_DANGER, corner_radius=10, border_width=1,
                border_color=COLOR_DANGER, font=font_button())


def icon_button():
    # NOTE: width/height are intentionally NOT set here so callers can size
    # their own buttons (avoids "multiple values for keyword argument").
    return dict(fg_color="transparent", hover_color="#242424",
                text_color=COLOR_TEXT, corner_radius=8, border_width=0,
                font=font_body())


def option_menu_style():
    return dict(fg_color=COLOR_PANEL_2, button_color=COLOR_PANEL,
                button_hover_color="#262626", text_color=COLOR_TEXT,
                dropdown_fg_color=COLOR_PANEL, dropdown_hover_color="#262626",
                dropdown_text_color=COLOR_TEXT, corner_radius=8,
                font=font_body(), dropdown_font=font_body())


def entry_style():
    return dict(fg_color=COLOR_PANEL_2, border_color=COLOR_BORDER,
                border_width=1, text_color=COLOR_TEXT, corner_radius=8,
                font=font_body())
