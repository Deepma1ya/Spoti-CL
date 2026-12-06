"""OpenCode-style interactive terminal UI for Spoti-CL.

Landing view, framed input, key hints, spinner states and live download
progress. The plain one-shot commands are untouched so stdout stays clean for
pipes such as ``spoti-cl stream <link> | ffmpeg ...``.
"""

from __future__ import annotations

import argparse
import os
import shlex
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
from .models import Collection, Track

# The wordmark is a 6x9 pixel font. "█" is the lit face and "." is the dark
# inset window inside the thick strokes; a space is transparent. Half-block
# packing turns two pixel rows into one terminal row, which keeps the logo
# close to the reference proportions.
_FONT: dict[str, list[str]] = {
    "s": [
        " ████ ",
        "██████",
        "██....",
        "██....",
        "██████",
        "....██",
        "....██",
        "██████",
        " ████ ",
    ],
    "p": [
        " ████ ",
        "██████",
        "██..██",
        "██..██",
        "██..██",
        "██████",
        "██    ",
        "██    ",
        "██    ",
    ],
    "o": [
        " ████ ",
        "██████",
        "██..██",
        "██..██",
        "██..██",
        "██..██",
        "██..██",
        "██████",
        " ████ ",
    ],
    "t": [
        "..██..",
        "..██..",
        " ████ ",
        " ████ ",
        "..██..",
        "..██..",
        "..██..",
        "..██..",
        "..██..",
    ],
    "i": [
        "..██..",
        "..██..",
        "      ",
        "..██..",
        "..██..",
        "..██..",
        "..██..",
        "..██..",
        "..██..",
    ],
    "-": [
        "      ",
        "      ",
        "      ",
        "      ",
        " ████ ",
        " ████ ",
        "      ",
        "      ",
        "      ",
    ],
    "c": [
        " ████ ",
        "█████ ",
        "██....",
        "██....",
        "██....",
        "██....",
        "██....",
        "█████ ",
        " ████ ",
    ],
    "l": [
        "..██..",
        "..██..",
        "..██..",
        "..██..",
        "..██..",
        "..██..",
        "..██..",
        "..██..",
        "..████",
    ],
}

_FONT_WIDTH = 6
_FONT_HEIGHT = 9
_FONT_GAP = 2
# The reference wordmark is split in two: a muted half and a bright half.
_LOGO_LEFT = ("#808080", "#242424")
_LOGO_RIGHT = ("#f2f2f2", "#3d3d3d")

SPINNER_FRAMES = "⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏"

COMMANDS = ("get", "info", "stream", "search", "serve", "doctor", "config", "version")
BUILTINS = ("help", "exit", "quit", "clear", "cd", "pwd", "ls", "play", "verbose", "update")

PLACEHOLDER = 'Paste a Spotify link... "get <link> -f flac"'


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


def _logo_matrix(word: str) -> tuple[list[list[str | None]], list[list[bool]]]:
    """Return per-pixel colours and stroke flags for the wordmark."""
    glyphs = [_FONT.get(char.lower(), _FONT["-"]) for char in word]
    if not glyphs:
        return [], []
    width = len(glyphs) * _FONT_WIDTH + (len(glyphs) - 1) * _FONT_GAP
    colours: list[list[str | None]] = [[None] * width for _ in range(_FONT_HEIGHT)]
    ink = [[False] * width for _ in range(_FONT_HEIGHT)]
    middle = len(glyphs) / 2
    for index, glyph in enumerate(glyphs):
        rim, face = _LOGO_LEFT if index < middle else _LOGO_RIGHT
        left = index * (_FONT_WIDTH + _FONT_GAP)
        for row, line in enumerate(glyph):
            for column, char in enumerate(line):
                if char == "█":
                    colours[row][left + column] = rim
                    ink[row][left + column] = True
                elif char == ".":
                    colours[row][left + column] = face
    return colours, ink


def build_logo(word: str = "spoti-cl") -> list[str]:
    """Return the plain half-block rows for the landing banner."""
    _, ink = _logo_matrix(word)
    if not ink:
        return [""] * 5
    rows: list[str] = []
    for top in range(0, _FONT_HEIGHT, 2):
        bottom = top + 1
        line: list[str] = []
        for column in range(len(ink[0])):
            up = ink[top][column]
            down = bottom < _FONT_HEIGHT and ink[bottom][column]
            line.append("█" if up and down else "▀" if up else "▄" if down else " ")
        rows.append("".join(line))
    return rows


def logo_text(word: str = "spoti-cl") -> list[Text]:
    """Return the coloured half-block rows, tile face included."""
    colours, _ = _logo_matrix(word)
    if not colours:
        return []
    rows: list[Text] = []
    for top in range(0, _FONT_HEIGHT, 2):
        bottom = top + 1
        text = Text()
        for column in range(len(colours[0])):
            up = colours[top][column]
            down = colours[bottom][column] if bottom < _FONT_HEIGHT else None
            if up and down:
                if up == down:
                    text.append("█", style=up)
                else:
                    text.append("▀", style=f"{up} on {down}")
            elif up:
                text.append("▀", style=up)
            elif down:
                text.append("▄", style=down)
            else:
                text.append(" ")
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

    # -------------------------------------------------------------- banner
    def banner(self) -> None:
        if self.console.is_terminal:
            os.system("cls" if os.name == "nt" else "clear")

        # Headroom above the wordmark, then the two-tone pixel logo.
        self.console.print()
        self.console.print()
        if self.console.width >= 64:
            for row in logo_text():
                self.console.print(row, justify="center")
        else:
            self.console.print(Text("spoti-cl", style="bold white"), justify="center")

        self.console.print()
        hint = Text.assemble(
            ("/update", "bold #fab283"),
            (" to install ", "#6f6f6f"),
            (f"v{self._version()}", "bold white"),
        )
        self.console.print(hint, justify="center")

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
            from prompt_toolkit.completion import WordCompleter
            from prompt_toolkit.key_binding import KeyBindings
            from prompt_toolkit.layout.containers import (
                Float,
                FloatContainer,
                HSplit,
                VSplit,
                Window,
            )
            from prompt_toolkit.layout.controls import FormattedTextControl
            from prompt_toolkit.layout.layout import Layout
            from prompt_toolkit.styles import Style
            from prompt_toolkit.widgets import TextArea

            area = TextArea(
                height=1,
                multiline=False,
                wrap_lines=False,
                completer=WordCompleter(
                    list(COMMANDS) + list(BUILTINS) + ["-f mp3", "-f flac", "--isrc"],
                    ignore_case=True,
                ),
                style="class:inputbox",
            )
            area.buffer.cursor_position = 0

            margin = 7 if self.console.width >= 64 else 1

            def footer() -> list[tuple[str, str]]:
                tail = self._short_cwd()
                right: list[tuple[str, str]] = [
                    ("class:key", "tab"),
                    ("class:hint", " complete   "),
                    ("class:key", "ctrl+p"),
                    ("class:hint", " commands"),
                ]
                right_width = sum(len(part) for _, part in right)
                left_width = 3 + len(tail)
                try:
                    from prompt_toolkit.application import get_app

                    columns = get_app().output.get_size().columns
                except Exception:
                    columns = self.console.width
                gap = max(2, columns - 2 * margin - left_width - right_width)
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
                                else [("class:placeholder", PLACEHOLDER)]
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

            bar = VSplit(
                [
                    Window(width=1, char="▌", style="class:bar"),
                    Window(width=1),
                    box_with_hint,
                ],
                height=4,
            )

            root = HSplit(
                [
                    Window(height=1),
                    VSplit([Window(width=margin), bar, Window(width=margin)]),
                    VSplit(
                        [
                            Window(width=margin),
                            Window(content=FormattedTextControl(footer), height=1),
                            Window(width=margin),
                        ],
                        height=1,
                    ),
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
            def _commands(event: Any) -> None:
                event.app.exit(result="help")

            @keys.add("c-l")
            def _clear(event: Any) -> None:
                event.app.exit(result="clear")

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
                        ("completion-menu.completion", "bg:#1e1e1e #b0b0b0"),
                        ("completion-menu.completion.current", "bg:#333333 #ffffff"),
                    ]
                ),
                mouse_support=False,
                full_screen=False,
            )
            result = application.run()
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

    # ----------------------------------------------------------------- run
    def run(self) -> int:
        self.banner()
        while True:
            line = self._read()
            if line is None:
                self.console.print()
                break
            line = line.lstrip("\ufeff").strip()
            if not line:
                continue
            try:
                if self.dispatch(line):
                    break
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

    def help(self) -> None:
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
