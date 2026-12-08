"""Tests for the OpenCode-style terminal UI."""

from __future__ import annotations

import io
from types import SimpleNamespace
from typing import Any

from rich.console import Console
from rich.text import Text

from spoti_cl.config import Config
from spoti_cl.tui import (
    CARD_MAX_WIDTH,
    SPINNER_FRAMES,
    _ART,
    _LOGO_LEFT,
    _LOGO_RIGHT,
    build_logo,
    card_margin,
    landing_padding,
    logo_text,
    looks_like_link,
    split_command,
    SpotiTUI,
    terminal_size,
)


def test_terminal_size_uses_prompt_toolkit_output(monkeypatch: Any) -> None:
    import prompt_toolkit.output.defaults as defaults

    class FakeOutput:
        def get_size(self) -> Any:
            return SimpleNamespace(columns=231, lines=50)

    monkeypatch.setattr(defaults, "create_output", lambda: FakeOutput())
    assert terminal_size() == (231, 50)


def test_centered_text_pads_on_the_live_width() -> None:
    line = SpotiTUI._centered(Text("abc"), 11)
    assert line.plain == "    abc"


def test_too_small_window_shows_a_single_message(monkeypatch: Any) -> None:
    buffer = io.StringIO()
    ui = SpotiTUI(config=Config())
    ui.console = Console(file=buffer, width=60, height=20, force_terminal=True)
    monkeypatch.setattr("spoti_cl.tui.terminal_size", lambda console=None: (60, 20))

    assert ui.run() == 0
    assert "Window too small" in buffer.getvalue()
    assert "DOWNLOAD" not in buffer.getvalue()


def test_erase_prompt_clears_the_whole_card() -> None:
    buffer = io.StringIO()
    ui = SpotiTUI(config=Config())
    ui.console = Console(file=buffer, width=100, force_terminal=True)
    ui._erase_prompt()
    assert "\x1b[6A\r\x1b[J" in buffer.getvalue()


def test_card_stays_centred_in_a_wide_terminal() -> None:
    assert card_margin(200) == (200 - CARD_MAX_WIDTH) // 2
    assert card_margin(CARD_MAX_WIDTH) == 2
    assert card_margin(12) == 1
    # Equal gutters keep the card on the console's centre line.
    columns = 160
    margin = card_margin(columns)
    assert columns - 2 * margin <= CARD_MAX_WIDTH
    assert abs((margin + (columns - 2 * margin) // 2) - columns // 2) <= 1


def test_landing_stack_is_centred_vertically_in_a_tall_terminal() -> None:
    assert landing_padding(24) == 3
    assert landing_padding(40) == (40 - 18) // 2
    assert landing_padding(12) == 2


def test_logo_rows_match_the_art_block() -> None:
    rows = build_logo()
    assert len(rows) == len(_ART)
    assert len({len(row) for row in rows}) == 1
    assert any("█" in row for row in rows)
    assert any("░" in row for row in rows)


def test_logo_text_splits_muted_and_bright_halves() -> None:
    rows = logo_text()
    assert len(rows) == len(_ART)
    styles = {
        span.style for row in rows for span in row._spans if span.style
    }
    assert styles == {_LOGO_LEFT, _LOGO_RIGHT}
    # The last glyph is on the bright side of the seam.
    assert _LOGO_RIGHT in rows[0]._spans[-1].style


def test_split_command_preserves_case_and_paths() -> None:
    parts = split_command(r'get https://open.spotify.com/track/70LcF31zb1H0PyJoS1Sx1r -o C:\music')
    assert parts[1] == "https://open.spotify.com/track/70LcF31zb1H0PyJoS1Sx1r"
    assert parts[-1] == r"C:\music"


def test_split_command_strips_surrounding_quotes() -> None:
    parts = split_command('get "https://open.spotify.com/track/4cOdK2wGLETKBW3PvgPWqT"')
    assert parts[1] == "https://open.spotify.com/track/4cOdK2wGLETKBW3PvgPWqT"


def test_looks_like_link_is_case_preserving() -> None:
    link = "https://open.spotify.com/track/70LcF31zb1H0PyJoS1Sx1r"
    assert looks_like_link(link)
    assert not looks_like_link("get")
    assert not looks_like_link("https://example.com/song")


def test_spinner_frames_are_distinct() -> None:
    assert len(SPINNER_FRAMES) >= 8
    assert len(set(SPINNER_FRAMES)) == len(SPINNER_FRAMES)


def test_default_download_location() -> None:
    from spoti_cl.config import Config

    assert Config().output == "downloads/spoti-cl"
