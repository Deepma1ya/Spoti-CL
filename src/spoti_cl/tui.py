"""OpenCode-style interactive terminal UI for Spoti-CL.

Landing view, framed input, key hints, spinner states and live download
progress. The plain one-shot commands are untouched so stdout stays clean for
pipes such as ``spoti-cl stream <link> | ffmpeg ...``.
"""

from __future__ import annotations

import argparse
import os
import shlex
from dataclasses import dataclass
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any
from collections.abc import Callable

from rich.console import Console
from rich.live import Live
from rich.table import Table
from rich.text import Text

from .api import SpotiCL
from .config import Config
from .formats import FORMATS, format_label
from .models import Collection, Track
from .modes import MODES, MODE_KEYS, Mode

# Figlet "ANSI Regular" wordmark. The shading is the block density of the art
# itself, so the glyphs are drawn verbatim; colour carries the muted/bright
# split from the reference landing view.
_ART: tuple[str, ...] = (
    '  ██████  ██▓███   ▒█████  ▄▄▄█████▓ ██▓       ▄████▄   ██▓    ',
    '▒██    ▒ ▓██░  ██▒▒██▒  ██▒▓  ██▒ ▓▒▓██▒      ▒██▀ ▀█  ▓██▒    ',
    '░ ▓██▄   ▓██░ ██▓▒▒██░  ██▒▒ ▓██░ ▒░▒██▒      ▒▓█    ▄ ▒██░    ',
    '  ▒   ██▒▒██▄█▓▒ ▒▒██   ██░░ ▓██▓ ░ ░██░      ▒▓▓▄ ▄██▒▒██░    ',
    '▒██████▒▒▒██▒ ░  ░░ ████▓▒░  ▒██▒ ░ ░██░ ▄▄▄▄ ▒ ▓███▀ ░░██████▒',
    '▒ ▒▓▒ ▒ ░▒▓▒░ ░  ░░ ▒░▒░▒░   ▒ ░░   ░▓        ░ ░▒ ▒  ░░ ▒░▓  ░',
    '░ ░▒  ░ ░░▒ ░       ░ ▒ ▒░     ░     ▒ ░        ░  ▒   ░ ░ ▒  ░',
    '░  ░  ░  ░░       ░ ░ ░ ▒    ░       ▒ ░      ░          ░ ░   ',
    '      ░               ░ ░            ░        ░ ░          ░  ░',
    '                                              ░                ',
)
_ART_WIDTH = max(len(line) for line in _ART)
# The seam sits in the gutter between "SPOT" and "I-CL".
_LOGO_SPLIT = 37
_LOGO_LEFT = "#808080"
_LOGO_RIGHT = "#f2f2f2"

SPINNER_FRAMES = "⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏"
MENU_RESULT = "\x00menu"
RESIZE_RESULT = "\x00resize"
# The card stays at a readable width and centres itself in a wide terminal.
CARD_MAX_WIDTH = 96
LANDING_HEIGHT = 18
MIN_COLUMNS = 80
MIN_ROWS = 22


@dataclass(frozen=True)
class PaletteItem:
    """One row in the Ctrl+P command palette."""

    label: str
    hint: str
    action: str


PALETTE_SECTIONS: tuple[tuple[str, tuple[PaletteItem, ...]], ...] = (
    (
        "Suggested",
        (
            PaletteItem("Download a link", "tab", "mode:get"),
            PaletteItem("Inspect a link", "02", "mode:info"),
            PaletteItem("Search tracks", "03", "mode:search"),
            PaletteItem("Open preferences", "ctrl+p", "palette:prefs"),
        ),
    ),
    (
        "Modes",
        tuple(
            PaletteItem(mode.name.title(), f"{index:02d}", f"mode:{mode.key}")
            for index, mode in enumerate(MODES, 1)
        ),
    ),
    (
        "Download format",
        tuple(
            PaletteItem(format_label(fmt), "", f"format:{fmt}") for fmt in FORMATS
        ),
    ),
    (
        "Cookie source",
        (
            PaletteItem("Auto-detect browser", "", "cookie:auto"),
            PaletteItem("Microsoft Edge", "", "cookie:edge"),
            PaletteItem("Google Chrome", "", "cookie:chrome"),
            PaletteItem("Brave", "", "cookie:brave"),
            PaletteItem("Firefox", "", "cookie:firefox"),
            PaletteItem("Disable browser cookies", "", "cookie:none"),
        ),
    ),
    (
        "System",
        (
            PaletteItem("Browse download folder", "", "cmd:ls"),
            PaletteItem("Start HTTP service", "", "cmd:serve"),
            PaletteItem("Check the environment", "", "cmd:doctor"),
            PaletteItem("Show configuration", "", "cmd:config"),
            PaletteItem("Command list", "?", "cmd:help"),
            PaletteItem("Clear landing view", "ctrl+l", "cmd:clear"),
            PaletteItem("Exit", "ctrl+d", "cmd:exit"),
        ),
    ),
)

COMMANDS = ("get", "info", "stream", "search", "serve", "doctor", "config", "version")
BUILTINS = ("help", "exit", "quit", "clear", "cd", "pwd", "ls", "play", "verbose", "update")


def split_command(line: str) -> list[str]:
    """Split a command line, keeping Windows paths and quoted links intact."""
    try:
        parts = shlex.split(line, posix=False)
    except ValueError:
        parts = line.split()
    cleaned: list[str] = []
    for part in parts:
        if len(part) >= 2 and part[0] == part[-1] and part[0] in "\"'":
            part = part[1:-1]
        cleaned.append(part)
    return cleaned


def looks_like_link(token: str) -> bool:
    lowered = token.lower()
    return lowered.startswith(("http://", "https://", "spotify:")) and (
        "spotify.com" in lowered or lowered.startswith("spotify:")
    )


def terminal_size(console: Console | None = None) -> tuple[int, int]:
    """Use the same live output size prompt_toolkit will use for the prompt."""
    try:
        from prompt_toolkit.output.defaults import create_output

        size = create_output().get_size()
        lines = getattr(size, "rows", getattr(size, "lines", 0))
        if size.columns > 0 and lines > 0:
            return size.columns, lines
    except Exception:
        pass
    try:
        size = os.get_terminal_size()
        if size.columns > 0 and size.lines > 0:
            return size.columns, size.lines
    except OSError:
        pass
    if console is not None:
        return console.width, console.height
    return 80, 24


def palette_items(query: str = "") -> list[PaletteItem]:
    """Flatten the palette, optionally filtered by the search text."""
    needle = query.strip().lower()
    return [
        item
        for _, entries in PALETTE_SECTIONS
        for item in entries
        if not needle or needle in item.label.lower() or needle in item.action
    ]


def card_margin(columns: int, max_width: int = CARD_MAX_WIDTH) -> int:
    """Return the left/right gutter that keeps the card centred."""
    if columns <= max_width:
        return 1 if columns < 20 else 2
    return (columns - max_width) // 2


def landing_padding(rows: int) -> int:
    """Return the blank rows that centre the whole landing stack vertically."""
    if rows <= LANDING_HEIGHT:
        return 2
    return max(2, (rows - LANDING_HEIGHT) // 2)


def build_logo(word: str = "spoti-cl") -> list[str]:
    """Return the wordmark rows as plain text."""
    return list(_ART)


def logo_text(word: str = "spoti-cl") -> list[Text]:
    """Return the wordmark rows with the muted/bright split applied."""
    rows: list[Text] = []
    for line in _ART:
        text = Text()
        for column, char in enumerate(line):
            if char == " ":
                text.append(" ")
            else:
                text.append(char, style=_LOGO_LEFT if column < _LOGO_SPLIT else _LOGO_RIGHT)
        rows.append(text)
    return rows


class Busy:
    """A spinner around a blocking operation.

    In a pipe there is nothing to animate, so the work runs directly.
    """

    def __init__(self, console: Console, message: str) -> None:
        self.console = console
        self.message = message
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._live: Live | None = None
        self._interactive = console.is_terminal

    def __enter__(self) -> Busy:
        if self._interactive:
            self._live = Live(console=self.console, refresh_per_second=14, transient=True)
            self._live.start()
            self._thread = threading.Thread(target=self._spin, daemon=True)
            self._thread.start()
        return self

    def _spin(self) -> None:
        frame = 0
        while not self._stop.is_set():
            glyph = SPINNER_FRAMES[frame % len(SPINNER_FRAMES)]
            self._live.update(Text(f"  {glyph}  {self.message}", style="cyan"))
            frame += 1
            time.sleep(0.07)

    def __exit__(self, *exc: Any) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=0.2)
        if self._live is not None:
            self._live.stop()


class DownloadBoard:
    """Live per-track status table during a batch download."""

    def __init__(self, console: Console, tracks: list[Track]) -> None:
        self.console = console
        self.tracks = tracks
        self.status: dict[str, str] = {t.id: "queued" for t in tracks}
        self.detail: dict[str, str] = {}
        self.frame = 0
        self._live: Live | None = None

    def mark(self, track_id: str, status: str, detail: str = "") -> None:
        self.status[track_id] = status
        if detail:
            self.detail[track_id] = detail
        self.refresh()

    def render(self) -> Table:
        table = Table.grid(padding=(0, 2))
        table.add_column(width=2)
        table.add_column(width=46)
        table.add_column(width=9)
        table.add_column()
        for track in self.tracks:
            state = self.status.get(track.id, "queued")
            if state == "working":
                glyph = SPINNER_FRAMES[self.frame % len(SPINNER_FRAMES)]
                style = "cyan"
            elif state == "done":
                glyph = "✓"
                style = "green"
            elif state == "failed":
                glyph = "✗"
                style = "red"
            else:
                glyph = "·"
                style = "bright_black"
            name = f"{track.primary_artist} - {track.name}"
            if len(name) > 44:
                name = name[:43] + "…"
            table.add_row(
                Text(glyph, style=style),
                Text(name, style="white"),
                Text(state, style=style),
                Text(self.detail.get(track.id, ""), style="bright_black"),
            )
        return table

    def refresh(self) -> None:
        self.frame += 1
        if self._live is not None:
            self._live.update(self.render())

    def __enter__(self) -> DownloadBoard:
        if self.console.is_terminal and self.tracks:
            self._live = Live(console=self.console, refresh_per_second=12)
            self._live.start()
            self._live.update(self.render())
        return self

    def __exit__(self, *exc: Any) -> None:
        if self._live is not None:
            self._live.update(self.render())
            self._live.stop()
        else:
            self.console.print(self.render())


class SpotiTUI:
    """The interactive shell."""

    def __init__(self, config: Config | None = None) -> None:
        self.config = config or Config.load()
        self.console = Console(highlight=False)
        self.app = SpotiCL(config=self.config)
        output = Path(self.config.output).expanduser()
        if not output.is_absolute():
            output = Path.cwd() / output
        self.cwd = output.resolve()
        self.verbose = False
        self.server: Any = None
        self.mode_index = 0
        self.history: list[str] = []
        self._history_index = 0
        self._mode_changed = 0.0
        self._anim_stop: threading.Event | None = None
        self._toast: tuple[str, float] | None = None

    # ---------------------------------------------------------------- modes
    @property
    def mode(self) -> Mode:
        """The mode the prompt is currently in."""
        return MODES[self.mode_index]

    def cycle_mode(self, step: int = 1) -> Mode:
        """Move around the mode ring and mark the transition time."""
        self.mode_index = (self.mode_index + step) % len(MODES)
        self._mode_changed = time.monotonic()
        return self.mode

    def mode_header(self) -> list[tuple[str, str]]:
        """Build the animated strip above the input card."""
        elapsed = time.monotonic() - self._mode_changed
        pulse = SPINNER_FRAMES[int(time.monotonic() * 12) % len(SPINNER_FRAMES)]
        flash = elapsed < 0.38
        arrow = "»" if flash else " "
        mode = self.mode
        number = f"{self.mode_index + 1:02d}/{len(MODES):02d}"
        dots = "".join(
            "●" if index == self.mode_index else "○" for index in range(len(MODES))
        )
        return [
            ("class:modearrow", arrow),
            ("", " "),
            (f"bold {mode.accent}", mode.glyph),
            ("", " "),
            (f"bold {mode.accent}", mode.name),
            ("class:modesep", "  ·  "),
            ("class:modedesc", mode.description),
            ("class:modesep", "   "),
            ("class:modepulse", pulse),
            ("class:modesep", "  "),
            ("class:modecount", number),
            ("class:modesep", "  "),
            (mode.accent, dots),
            ("class:modecount", f"  fmt:{self.config.format}"),
        ]

    # -------------------------------------------------------------- banner
    def banner(self) -> None:
        if self.console.is_terminal:
            os.system("cls" if os.name == "nt" else "clear")

        # Centre the whole stack vertically in a tall/full-screen terminal,
        # then keep the wordmark centred horizontally.
        columns, rows = terminal_size(self.console) if self.console.is_terminal else (
            self.console.width,
            self.console.height,
        )
        top = landing_padding(rows) if self.console.is_terminal else 2
        for _ in range(top):
            self.console.print()
        if columns >= _ART_WIDTH + 2:
            gutter = " " * ((columns - _ART_WIDTH) // 2)
            for row in logo_text():
                line = Text(gutter)
                line.append_text(row)
                self.console.print(line, no_wrap=True, overflow="ignore")
        else:
            self.console.print(self._centered(Text("spoti-cl", style="bold white"), columns),
                               no_wrap=True, overflow="ignore")

        self.console.print()
        hint = Text.assemble(
            ("/update", "bold #fab283"),
            (" to install ", "#6f6f6f"),
            (f"v{self._version()}", "bold white"),
        )
        self.console.print(self._centered(hint, columns), no_wrap=True, overflow="ignore")

    @staticmethod
    def _centered(text: Text, columns: int) -> Text:
        """Pad a rich Text so it centres on the live console width."""
        line = Text(" " * max(0, (columns - len(text.plain)) // 2))
        line.append_text(text)
        return line

    @staticmethod
    def _version() -> str:
        from . import __version__

        return __version__

    # --------------------------------------------------------------- input
    def _short_cwd(self) -> str:
        parts = self.cwd.parts
        return "/".join(parts[-2:]) if len(parts) >= 2 else str(self.cwd)

    def _read(self) -> str | None:
        """Read one line. Uses the framed prompt in a real terminal."""
        if not sys.stdin.isatty() or not sys.stdout.isatty():
            try:
                return input("spoti-cl > ")
            except EOFError:
                return None
            except KeyboardInterrupt:
                return ""

        try:
            from prompt_toolkit.application import Application
            from prompt_toolkit.key_binding import KeyBindings
            from prompt_toolkit.layout.containers import (
                Float,
                FloatContainer,
                HSplit,
                VSplit,
                Window,
            )
            from prompt_toolkit.layout.controls import FormattedTextControl
            from prompt_toolkit.layout.dimension import Dimension
            from prompt_toolkit.layout.layout import Layout
            from prompt_toolkit.styles import Style
            from prompt_toolkit.widgets import TextArea

            area = TextArea(
                height=1,
                multiline=False,
                wrap_lines=False,
                style="class:inputbox",
            )
            area.buffer.cursor_position = 0

            def centered(content: Any, height: int | None = None) -> Any:
                """Two equal flexible gutters keep content on the real centre line."""
                return VSplit(
                    [
                        Window(width=Dimension(weight=1)),
                        content,
                        Window(width=Dimension(weight=1)),
                    ],
                    height=height,
                )

            def footer() -> list[tuple[str, str]]:
                tail = self._short_cwd()
                right = [
                    ("class:key", "tab"),
                    ("class:hint", " next  ·  "),
                    ("class:key", "s-tab"),
                    ("class:hint", " back  ·  "),
                    ("class:key", "enter"),
                    ("class:hint", " run  ·  "),
                    ("class:key", "ctrl+p"),
                    ("class:hint", " cmds"),
                ]
                right_width = sum(len(part) for _, part in right)
                left_width = 3 + len(tail)
                toast = self._toast
                if toast and time.monotonic() - toast[1] < 2.6:
                    right = [("class:modearrow", toast[0])]
                    right_width = len(toast[0])
                elif toast:
                    self._toast = None
                gap = max(2, CARD_MAX_WIDTH - left_width - right_width)
                return [
                    ("class:tilde", "~"),
                    ("class:hint", "  " + tail),
                    ("class:hint", " " * gap),
                    *right,
                ]

            # The text row sits one line below the top of the box, like the
            # reference. Two empty lines follow, so the box reads as a card.
            text_row = VSplit(
                [
                    Window(width=2, char=" ", style="class:inputbox"),
                    area,
                    Window(width=2, char=" ", style="class:inputbox"),
                ],
                height=1,
            )
            box = HSplit(
                [
                    Window(height=1, char=" ", style="class:inputbox"),
                    text_row,
                    Window(height=1, char=" ", style="class:inputbox"),
                    Window(height=1, char=" ", style="class:inputbox"),
                ],
                style="class:inputbox",
            )

            # The hint floats over the empty buffer so the cursor stays at the
            # start of the line, exactly where the reference puts it.
            box_with_hint = FloatContainer(
                content=box,
                floats=[
                    Float(
                        content=Window(
                            FormattedTextControl(
                                lambda: []
                                if area.buffer.text
                                else [("class:placeholder", self.mode.prompt)]
                            ),
                            height=1,
                            style="class:inputbox",
                        ),
                        top=1,
                        left=3,
                        transparent=True,
                    )
                ],
            )

            # The rail picks up the active mode's accent, so a Tab press
            # changes the whole card's colour, not just a label.
            rail = FormattedTextControl(
                lambda: [(f"bold {self.mode.accent}", "▌\n▌\n▌\n▌")],
            )
            bar = VSplit(
                [
                    Window(width=1, content=rail),
                    Window(width=1),
                    box_with_hint,
                ],
                width=CARD_MAX_WIDTH,
                height=4,
            )

            mode_row = Window(
                width=CARD_MAX_WIDTH,
                content=FormattedTextControl(self.mode_header),
                height=1,
            )
            footer_row = Window(
                width=CARD_MAX_WIDTH,
                content=FormattedTextControl(footer),
                height=1,
            )

            root = HSplit(
                [
                    centered(mode_row, height=1),
                    centered(bar, height=4),
                    centered(footer_row, height=1),
                ]
            )

            keys = KeyBindings()

            @keys.add("enter")
            def _submit(event: Any) -> None:
                event.app.exit(result=area.text)

            @keys.add("c-c")
            def _cancel(event: Any) -> None:
                event.app.exit(exception=KeyboardInterrupt)

            @keys.add("c-d")
            def _quit(event: Any) -> None:
                event.app.exit(result=None)

            @keys.add("c-p")
            def _preferences(event: Any) -> None:
                event.app.exit(result=MENU_RESULT)

            @keys.add("c-l")
            def _clear(event: Any) -> None:
                event.app.exit(result="clear")

            @keys.add("tab")
            def _next_mode(event: Any) -> None:
                self.cycle_mode(1)
                event.app.invalidate()

            @keys.add("s-tab")
            def _previous_mode(event: Any) -> None:
                self.cycle_mode(-1)
                event.app.invalidate()

            @keys.add("up")
            def _older(event: Any) -> None:
                if not self.history:
                    return
                self._history_index = max(0, self._history_index - 1)
                area.buffer.text = self.history[self._history_index]
                area.buffer.cursor_position = len(area.buffer.text)

            @keys.add("down")
            def _newer(event: Any) -> None:
                if not self.history:
                    return
                self._history_index = min(len(self.history), self._history_index + 1)
                text = (
                    self.history[self._history_index]
                    if self._history_index < len(self.history)
                    else ""
                )
                area.buffer.text = text
                area.buffer.cursor_position = len(text)

            application = Application(
                layout=Layout(root, focused_element=area),
                key_bindings=keys,
                style=Style(
                    [
                        ("bar", "#484848"),
                        ("inputbox", "bg:#1e1e1e #e6e6e6"),
                        ("placeholder", "#7e7e7e bg:#1e1e1e"),
                        ("tilde", "#8a8a8a"),
                        ("key", "bold #e6e6e6"),
                        ("hint", "#666666"),
                        ("modearrow", "bold #fab283"),
                        ("modesep", "#4a4a4a"),
                        ("modedesc", "#9a9a9a"),
                        ("modepulse", "#fab283"),
                        ("modecount", "#808080"),
                        ("completion-menu.completion", "bg:#1e1e1e #b0b0b0"),
                        ("completion-menu.completion.current", "bg:#333333 #ffffff"),
                    ]
                ),
                mouse_support=False,
                full_screen=False,
            )
            # invalidate() is thread-safe: this keeps the mode pulse alive
            # without turning the prompt into a full-screen application.
            stop = threading.Event()
            self._anim_stop = stop
            last_size: Any = None

            def pulse() -> None:
                nonlocal last_size
                while not stop.wait(0.08):
                    out = getattr(application, "output", None)
                    if out is None:
                        continue
                    current = out.get_size()
                    if last_size is None:
                        last_size = current
                        continue
                    current_rows = getattr(current, "rows", getattr(current, "lines", 0))
                    last_rows = getattr(last_size, "rows", getattr(last_size, "lines", 0))
                    if (current.columns, current_rows) != (
                        last_size.columns,
                        last_rows,
                    ):
                        # Let run() clear and rebuild the banner on the new
                        # width instead of leaving a stale, off-centre logo.
                        if getattr(application, "is_running", False):
                            application.exit(result=RESIZE_RESULT)
                        return
                    application.invalidate()

            threading.Thread(target=pulse, daemon=True).start()
            try:
                result = application.run()
            finally:
                stop.set()
                self._anim_stop = None
            if result is None:
                return None
            return str(result)
        except KeyboardInterrupt:
            return ""
        except Exception:
            # A broken prompt_toolkit install never takes the shell down.
            if os.environ.get("SPOTI_DEBUG"):
                import traceback

                traceback.print_exc()
            try:
                return input("spoti-cl > ")
            except EOFError:
                return None

    # -------------------------------------------------------------- repaint
    def _erase_prompt(self) -> None:
        """Remove the active prompt so the next one never stacks below it."""
        if not self.console.is_terminal:
            return
        # prompt_toolkit ends its non-full-screen render on the line below the
        # footer. Six rows up lands on the mode strip; clearing from there
        # removes the whole card but leaves the wordmark above it intact.
        self.console.file.write("\x1b[6A\r\x1b[J")
        self.console.file.flush()

    # ----------------------------------------------------------------- run
    def run(self) -> int:
        if self.console.is_terminal:
            columns, rows = terminal_size(self.console)
            if columns < MIN_COLUMNS or rows < MIN_ROWS:
                self.console.print(
                    self._centered(Text("Window too small....", "bold red"), columns),
                    no_wrap=True,
                    overflow="ignore",
                )
                self.close()
                return 0
        self.banner()
        while True:
            line = self._read()
            if line is None:
                self.console.print()
                break
            if line == RESIZE_RESULT:
                self.banner()
                continue
            if line == MENU_RESULT:
                action = self.command_palette()
                if action and self.run_palette_action(action):
                    break
                if self.console.is_terminal:
                    self.banner()
                continue
            self._erase_prompt()
            line = line.lstrip("\ufeff").strip()
            if line:
                self.history.append(line)
                self._history_index = len(self.history)
                parts = split_command(line)
                first = parts[0].lower() if parts else ""
                known = (
                    first in COMMANDS
                    or first in BUILTINS
                    or first in MODE_KEYS
                    or first.startswith(("/", ":"))
                    or looks_like_link(first)
                )
            else:
                known = False
            try:
                if known:
                    if self.dispatch(line):
                        break
                else:
                    self.run_mode(line)
            except KeyboardInterrupt:
                self.console.print(Text("  interrupted", "yellow"))
            except Exception as exc:
                self.console.print(Text(f"  xx  {exc}", "red"))
                if self.verbose:
                    import traceback

                    traceback.print_exc()

        self.close()
        return 0

    def close(self) -> None:
        if self.server is not None:
            try:
                self.server.stop()
            except Exception:
                pass
        self.app.close()

    # ------------------------------------------------------------ mode work
    def run_mode(self, text: str) -> None:
        """Run whatever the active mode is responsible for."""
        key = self.mode.key
        if key == "get":
            if not text:
                self._need_input(self.mode.empty)
            else:
                self.cmd_get([text])
        elif key == "info":
            if not text:
                self._need_input(self.mode.empty)
            else:
                self.cmd_info(argparse.Namespace(link=text))
        elif key == "search":
            if not text:
                self._need_input(self.mode.empty)
                return
            lowered = text.lower()
            if lowered.startswith("pl "):
                self.cmd_search(
                    argparse.Namespace(query=text[3:].strip(), type="playlist", limit=10)
                )
            else:
                self.cmd_search(argparse.Namespace(query=text, type="track", limit=10))
        elif key == "play":
            if not text:
                self._need_input(self.mode.empty)
            else:
                self.cmd_play([text])
        elif key == "files":
            if text:
                self.change_dir(split_command(text))
            else:
                self.list_dir()
        elif key == "serve":
            self.run_command(["serve"])
        elif key == "doctor":
            self.run_command(["doctor"])
        elif key == "config":
            if text:
                self.run_command(["config", "--set", text])
            else:
                self.cmd_config(None)

    def _need_input(self, message: str) -> None:
        self.console.print(Text(f"  {message}", "yellow"))

    # ------------------------------------------------------------- dispatch
    def dispatch(self, line: str) -> bool:
        parts = split_command(line)
        if not parts:
            return False
        first = parts[0]
        command = first.lower()
        args = parts[1:]

        if looks_like_link(first):
            self.cmd_get([first])
            return False

        if command in ("exit", "quit", ":q"):
            return True
        if command in ("help", "?", "/help"):
            self.help()
        elif command == "clear":
            self.banner()
        elif command == "pwd":
            self.console.print(str(self.cwd))
        elif command == "cd":
            self.change_dir(args)
        elif command in ("ls", "dir"):
            self.list_dir()
        elif command in ("update", "/update"):
            self.console.print(
                Text.assemble(
                    ("  one-command install:", "bold"),
                    ("\n\n    powershell -ExecutionPolicy Bypass -Command \"irm "
                     "https://raw.githubusercontent.com/Deepma1ya/Spoti-CL/main/install.ps1 | iex\"\n",
                     "orange1"),
                )
            )
        elif command == "verbose":
            self.verbose = not self.verbose if not args else args[0].lower() in ("on", "true", "1")
            self.console.print(f"  verbose is {'on' if self.verbose else 'off'}")
        elif command == "play":
            self.cmd_play(args)
        elif command in COMMANDS:
            self.run_command(parts)
        else:
            self.console.print(Text(f"  unknown command: {first}", "red"))
            self.console.print(Text("  type help for commands", "bright_black"))
        return False

    # -------------------------------------------------------------- helpers
    def change_dir(self, args: list[str]) -> None:
        if not args:
            self.console.print(str(self.cwd))
            return
        target = Path(args[0]).expanduser()
        if not target.is_absolute():
            target = self.cwd / target
        if not target.exists():
            self.console.print(Text(f"  no such directory: {target}", "red"))
            return
        self.cwd = target.resolve()
        self.console.print(Text(f"  downloads now go to {self.cwd}", "cyan"))

    def list_dir(self) -> None:
        if not self.cwd.exists():
            self.console.print(Text(f"  {self.cwd} does not exist yet", "yellow"))
            return
        for entry in sorted(self.cwd.iterdir(), key=lambda p: (p.is_file(), p.name.lower())):
            if entry.is_dir():
                self.console.print(Text(f"  {entry.name}/", "bold blue"))
            else:
                self.console.print(
                    Text.assemble(
                        ("  " + entry.name[:60], "white"),
                        (f"   {entry.stat().st_size / 1_048_576:.2f} MB", "bright_black"),
                    )
                )

    def command_palette(self) -> str | None:
        """Open a centred, searchable command palette like the reference."""
        from prompt_toolkit.application import Application
        from prompt_toolkit.key_binding import KeyBindings
        from prompt_toolkit.layout.containers import HSplit, VSplit, Window
        from prompt_toolkit.layout.controls import FormattedTextControl
        from prompt_toolkit.layout.dimension import Dimension
        from prompt_toolkit.layout.layout import Layout
        from prompt_toolkit.styles import Style
        from prompt_toolkit.widgets import Frame, TextArea

        selected = {"index": 0}
        search = TextArea(prompt="> ", height=1, multiline=False, style="class:search")

        def matches() -> list[PaletteItem]:
            return palette_items(search.text)

        def render_rows() -> list[tuple[str, str]]:
            visible = matches()
            if not visible:
                return [("class:dim", "  no matching commands")]
            selected["index"] = min(selected["index"], len(visible) - 1)
            fragments: list[tuple[str, str]] = []
            position = 0
            for section, entries in PALETTE_SECTIONS:
                shown = [
                    item
                    for item in entries
                    if item in visible
                ]
                if not shown:
                    continue
                fragments.append(("class:section", f" {section}"))
                fragments.append(("", "\n"))
                for item in shown:
                    active = position == selected["index"]
                    row_style = "class:selected" if active else "class:item"
                    hint_style = "class:selectedkey" if active else "class:key"
                    fragments.append((row_style, f" {item.label[:46]:<48}"))
                    fragments.append((hint_style, item.hint))
                    fragments.append(("", "\n"))
                    position += 1
            return fragments

        def header() -> list[tuple[str, str]]:
            return [
                ("bold", " Commands"),
                ("", " " * 44),
                ("class:dim", "esc"),
            ]

        rows = Window(
            content=FormattedTextControl(render_rows),
            height=Dimension(min=3, max=26),
        )
        body = HSplit(
            [
                Window(content=FormattedTextControl(header), height=1),
                Window(height=1),
                search,
                rows,
            ]
        )
        panel = Frame(body=body, width=64, style="class:palette")
        root = HSplit(
            [
                Window(height=Dimension(weight=1)),
                VSplit(
                    [
                        Window(width=Dimension(weight=1)),
                        panel,
                        Window(width=Dimension(weight=1)),
                    ]
                ),
                Window(height=Dimension(weight=1)),
            ]
        )

        keys = KeyBindings()

        @keys.add("down", eager=True)
        def _down(event: Any) -> None:
            selected["index"] = min(selected["index"] + 1, max(0, len(matches()) - 1))
            event.app.invalidate()

        @keys.add("up", eager=True)
        def _up(event: Any) -> None:
            selected["index"] = max(0, selected["index"] - 1)
            event.app.invalidate()

        @keys.add("enter", eager=True)
        def _accept(event: Any) -> None:
            visible = matches()
            if visible:
                event.app.exit(result=visible[selected["index"]].action)

        @keys.add("escape", eager=True)
        def _cancel(event: Any) -> None:
            event.app.exit(result=None)

        @keys.add("c-c", eager=True)
        def _interrupt(event: Any) -> None:
            event.app.exit(result=None)

        application = Application(
            layout=Layout(root, focused_element=search),
            key_bindings=keys,
            style=Style(
                [
                    ("palette", "bg:#1e1e1e #e6e6e6"),
                    ("frame.border", "#3c3c3c"),
                    ("section", "bold #bb9af7"),
                    ("item", "#c8c8c8"),
                    ("selected", "bg:#fab283 #1a1a1a"),
                    ("selectedkey", "bg:#fab283 #1a1a1a"),
                    ("key", "#7a7a7a"),
                    ("dim", "#6f6f6f"),
                    ("search", "bg:#1e1e1e #e6e6e6"),
                ]
            ),
            full_screen=True,
            mouse_support=False,
        )
        return application.run()

    def run_palette_action(self, action: str) -> bool:
        """Apply a palette choice. Returns True when the shell should exit."""
        if action.startswith("mode:"):
            key = action.split(":", 1)[1]
            if key in MODE_KEYS:
                self.mode_index = MODE_KEYS.index(key)
                self._mode_changed = time.monotonic()
        elif action.startswith("format:"):
            fmt = action.split(":", 1)[1]
            self.config.format = fmt
            self.config.save()
            self._toast = (f"format -> {fmt} · saved", time.monotonic())
        elif action.startswith("cookie:"):
            source = action.split(":", 1)[1]
            self.config.cookie_browser = source
            self.config.save()
            self._toast = (f"cookies -> {source}", time.monotonic())
        elif action == "palette:prefs":
            self.preferences()
        elif action.startswith("cmd:"):
            command = action.split(":", 1)[1]
            if command == "exit":
                return True
            self.dispatch(command)
        return False

    def preferences(self) -> None:
        """Open the Ctrl+P menu and persist the chosen download format."""
        try:
            from prompt_toolkit.shortcuts import radiolist_dialog
        except ImportError:
            self.console.print(Text("  the preferences menu needs prompt_toolkit", "yellow"))
            return
        chosen = radiolist_dialog(
            title="Preferences",
            text="Preferred download format - used by every future download",
            values=[(fmt, format_label(fmt)) for fmt in FORMATS],
            default=self.config.format,
        ).run()
        if not chosen or chosen == self.config.format:
            return
        self.config.format = str(chosen)
        self.config.save()
        self._toast = (f"format -> {chosen} · saved", time.monotonic())

    def help(self) -> None:
        table = Table.grid(padding=(0, 3))
        table.add_column(style="cyan", width=3)
        table.add_column(style="bold", width=11)
        table.add_column()
        for index, mode in enumerate(MODES, 1):
            table.add_row(
                Text(f"{index:02d}", "bright_black"),
                Text(mode.name, mode.accent),
                Text(mode.description, "white"),
            )
        self.console.print(table)
        self.console.print(
            Text(
                "  tab / shift+tab cycles modes · enter runs · ctrl+p commands · up/down recalls input",
                "bright_black",
            )
        )
        self.console.print()
        self.console.print(Text("  commands still work too:", "bright_black"))
        table = Table.grid(padding=(0, 3))
        table.add_column(style="cyan", width=24)
        table.add_column()
        for name, description in [
            ("get <link>", "download a track, album, playlist or artist"),
            ("info <link>", "show metadata for a link"),
            ("stream <link>", "resolve the stream and print the media URL"),
            ("play <link>", "stream through ffplay"),
            ("search <query>", "search Spotify (--type playlist)"),
            ("serve", "run the HTTP service for bots in the background"),
            ("doctor", "check yt-dlp, ffmpeg, mutagen and the API"),
            ("config", "show or change the defaults (--set k=v)"),
            ("version", "print the version"),
            ("cd / pwd / ls", "navigate the download directory"),
            ("verbose / clear / exit", "shell controls"),
            ("/update", "show the one-command installer"),
        ]:
            table.add_row(name, description)
        self.console.print(table)
        self.console.print(Text("  a bare Spotify link is a download", "bright_black"))

    # -------------------------------------------------------------- parsing
    def run_command(self, parts: list[str]) -> None:
        from .cli import ShellExit, ShellUsageError, build_parser

        argv = list(parts)
        if argv and argv[0] in ("-v", "--verbose"):
            self.verbose = True
            argv = argv[1:]
        elif argv and argv[0] in ("-q", "--quiet"):
            self.verbose = False
            argv = argv[1:]

        parser = build_parser(interactive=True)
        try:
            args = parser.parse_args(argv)
        except ShellUsageError as exc:
            self.console.print(Text(f"  {exc}", "red"))
            return
        except (ShellExit, SystemExit):
            return

        command = getattr(args, "command", "")
        handlers: dict[str, Callable[[argparse.Namespace], None]] = {
            "get": self.cmd_get,
            "info": self.cmd_info,
            "stream": self.cmd_stream,
            "search": self.cmd_search,
            "serve": self.cmd_serve,
            "doctor": self.cmd_doctor,
            "config": self.cmd_config,
            "version": lambda _: self.console.print(f"  Spoti-CL {self._version()}"),
        }
        handler = handlers.get(command)
        if handler is None:
            return
        handler(args)

    # ------------------------------------------------------------- commands
    def _resolve(self, link: str) -> Track | Collection:
        with Busy(self.console, "resolving Spotify metadata"):
            return self.app.resolve(link)

    def _match(self, track: Track) -> Any:
        with Busy(self.console, f"finding audio for {track.primary_artist} - {track.name}"):
            return self.app.matcher.find(track)

    def cmd_get(self, args: Any) -> None:
        if isinstance(args, str):
            args = [args]
        if isinstance(args, list):
            link = args[0]
            fmt = None
            limit = None
        else:
            link = args.link
            fmt = args.format
            limit = args.limit

        resolved = self._resolve(link)
        tracks = [resolved] if isinstance(resolved, Track) else resolved.tracks
        if not tracks:
            self.console.print(Text("  nothing to download", "red"))
            return
        if limit:
            tracks = tracks[:limit]

        self.cwd.mkdir(parents=True, exist_ok=True)
        with Busy(self.console, "matching audio sources"):
            matches = []
            for track in tracks:
                try:
                    matches.append((track, self.app.matcher.find(track)))
                except Exception as exc:
                    self.console.print(Text(f"  skip {track.name}: {exc}", "yellow"))

        if not matches:
            return

        from .audio.download import DownloadOptions, download_many

        options = DownloadOptions(
            output_dir=self.cwd,
            fmt=fmt or self.config.format,
            quality=self.config.quality,
            embed_cover=self.config.embed_cover,
            embed_metadata=self.config.embed_metadata,
            cookie_file=self.config.cookie_file,
            cookie_browser=self.config.cookie_browser,
        )
        board = DownloadBoard(self.console, [t for t, _ in matches])
        with board:
            def on_result(outcome: Any) -> None:
                status = "done" if outcome.ok and not outcome.skipped else (
                    "failed" if outcome.error else "done"
                )
                board.mark(outcome.track.id, status, outcome.error[:30] if outcome.error else "")

            outcomes = download_many(
                [m for _, m in matches], options,
                workers=self.config.threads, on_result=on_result, http=self.app.http,
            )
            for outcome in outcomes:
                if outcome.error:
                    board.mark(outcome.track.id, "failed", outcome.error[:40])
                    self.console.print(Text(f"  {outcome.track.name}: {outcome.error}", "red"))

        self.console.print(Text(f"  saved to {self.cwd}", "bright_black"))

    def cmd_info(self, args: Any) -> None:
        resolved = self._resolve(args.link)
        if isinstance(resolved, Track):
            self.console.print(Text.assemble(("  " + resolved.name, "bold white")))
            self.console.print(f"    artists  : {resolved.artist_label}")
            self.console.print(f"    album    : {resolved.album}")
            self.console.print(f"    duration : {int(resolved.duration_seconds // 60)}:{int(resolved.duration_seconds % 60):02d}")
            self.console.print(f"    url      : {resolved.url}")
            return

        self.console.print(Text.assemble(("  " + resolved.name, "bold white")))
        self.console.print(Text(f"    {resolved.kind} · {len(resolved.tracks)} tracks", "bright_black"))
        table = Table.grid(padding=(0, 2))
        for index, track in enumerate(resolved.tracks[:30], 1):
            table.add_row(
                Text(f"{index:>3}", "bright_black"),
                Text(track.name[:46], "white"),
                Text(track.artist_label[:34], "cyan"),
                Text(f"{int(track.duration_seconds)}s", "bright_black"),
            )
        self.console.print(table)

    def cmd_stream(self, args: Any) -> None:
        from .audio.stream import extract_media_url

        resolved = self._resolve(args.link)
        tracks = [resolved] if isinstance(resolved, Track) else resolved.tracks
        if not tracks:
            self.console.print(Text("  nothing to stream", "red"))
            return
        match = self._match(tracks[0])
        with Busy(self.console, "opening the media stream"):
            info = extract_media_url(match, self.config)
        self.console.print(Text.assemble(("  " + tracks[0].artist_label, "cyan"), (" - ", "bright_black"), (tracks[0].name, "bold")))
        self.console.print(f"    mime : {info.mime}")
        self.console.print(f"    url  : {info.media_url[:110]}...")
        self.console.print(Text(f'    spoti-cl stream "{args.link}" | ffmpeg -i pipe:0 -f s16le -ar 48000 pipe:1', "bright_black"))

    def cmd_play(self, args: list[str]) -> None:
        if not args:
            self.console.print(Text("  play needs a Spotify link", "red"))
            return
        player = shutil.which("ffplay")
        if not player:
            self.console.print(Text("  ffplay was not found - it ships with ffmpeg", "red"))
            return
        resolved = self._resolve(args[0])
        tracks = [resolved] if isinstance(resolved, Track) else resolved.tracks
        if not tracks:
            return
        match = self._match(tracks[0])
        from .audio.stream import extract_media_url

        with Busy(self.console, "opening the media stream"):
            info = extract_media_url(match, self.config)
        self.console.print(Text(f"  playing {tracks[0].artist_label} - {tracks[0].name}", "cyan"))
        try:
            subprocess.Popen(
                [player, "-nodisp", "-autoexit", "-loglevel", "error", info.media_url]
            ).wait()
        except KeyboardInterrupt:
            self.console.print(Text("  stopped", "yellow"))

    def cmd_search(self, args: Any) -> None:
        kind = getattr(args, "type", "track")
        with Busy(self.console, f"searching {kind}s for {args.query}"):
            results = (
                self.app.search_playlists(args.query, args.limit)
                if kind == "playlist"
                else [t.to_dict() for t in self.app.search(args.query, args.limit)]
            )
        table = Table.grid(padding=(0, 2))
        for entry in results:
            if kind == "playlist":
                table.add_row(Text(entry["name"][:46], "white"), Text(str(entry["total_tracks"]), "cyan"), Text(entry["url"], "bright_black"))
            else:
                table.add_row(
                    Text(", ".join(entry["artists"])[:26], "cyan"),
                    Text(entry["name"][:44], "white"),
                    Text(entry["url"], "bright_black"),
                )
        self.console.print(table)

    def cmd_serve(self, args: Any) -> None:
        if self.server is not None:
            self.console.print(Text("  the service is already running", "yellow"))
            return
        from .server import BackgroundServer

        self.server = BackgroundServer(args.host, args.port, config=self.config).start()
        self.console.print(Text(f"  serving on {self.server.base_url}", "cyan"))
        self.console.print(Text("    GET /health · /resolve?url=... · /audio?url=...", "bright_black"))

    def cmd_doctor(self, args: Any) -> None:
        with Busy(self.console, "checking the environment"):
            import yt_dlp
            import mutagen

            ffmpeg = shutil.which("ffmpeg")
            ref = self.app.resolve("https://open.spotify.com/track/4cOdK2wGLETKBW3PvgPWqT")
            name = ref.name if isinstance(ref, Track) else ref.name
        self.console.print(f"  yt-dlp  {yt_dlp.version.__version__}")
        self.console.print(f"  ffmpeg  {ffmpeg or 'not found'}")
        self.console.print(f"  mutagen {mutagen.version_string}")
        self.console.print(f"  spotify {name}")

    def cmd_config(self, args: Any) -> None:
        from dataclasses import asdict

        self.console.print_json(data=asdict(self.config))
