"""Tests for the OpenCode-style terminal UI."""

from __future__ import annotations

from spoti_cl.tui import (
    SPINNER_FRAMES,
    _ART,
    _LOGO_LEFT,
    _LOGO_RIGHT,
    build_logo,
    logo_text,
    looks_like_link,
    split_command,
)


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
