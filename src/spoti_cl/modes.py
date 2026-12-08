"""The shell's Tab-cycled modes.

Every mode owns one job. Typing a bare line runs the current mode; typing a
command name still works as before, so scripts and old habits keep working.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Mode:
    """One stop on the mode ring."""

    key: str
    name: str
    glyph: str
    accent: str
    prompt: str
    description: str
    empty: str


MODES: tuple[Mode, ...] = (
    Mode(
        "get",
        "DOWNLOAD",
        "↓",
        "#fab283",
        "Paste a Spotify link, press enter to download...",
        "grab audio for a link",
        "paste a Spotify link first",
    ),
    Mode(
        "info",
        "INSPECT",
        "◇",
        "#7dcfff",
        "Paste a link to inspect its tracks...",
        "look inside a link",
        "paste a Spotify link first",
    ),
    Mode(
        "search",
        "SEARCH",
        "⌕",
        "#bb9af7",
        "Search tracks - start with 'pl' for playlists...",
        "find music on Spotify",
        "type what you want to find",
    ),
    Mode(
        "play",
        "PLAY",
        "▶",
        "#9ece6a",
        "Paste a link to stream through ffplay...",
        "stream audio straight out",
        "paste a Spotify link first",
    ),
    Mode(
        "files",
        "FILES",
        "▤",
        "#e0af68",
        "Type a folder to jump into, enter to list...",
        "browse the download folder",
        "",
    ),
    Mode(
        "serve",
        "SERVE",
        "◉",
        "#ff9e64",
        "Press enter to start the HTTP service...",
        "expose the API for bots",
        "",
    ),
    Mode(
        "doctor",
        "DOCTOR",
        "✚",
        "#f7768e",
        "Press enter to check the environment...",
        "check tools and metadata",
        "",
    ),
    Mode(
        "config",
        "CONFIG",
        "⚙",
        "#7aa2f7",
        "Type key=value to change a default, enter to view...",
        "read and change defaults",
        "",
    ),
)

MODE_KEYS = tuple(mode.key for mode in MODES)
