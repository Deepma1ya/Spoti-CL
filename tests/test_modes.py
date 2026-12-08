"""The Tab-cycled mode ring and what each mode runs."""

from __future__ import annotations

from typing import Any

from spoti_cl.config import Config
from spoti_cl.modes import MODES, MODE_KEYS
from spoti_cl.tui import SpotiTUI


def make_ui() -> SpotiTUI:
    return SpotiTUI(config=Config())


def test_modes_are_unique_and_complete() -> None:
    assert len(MODES) >= 6
    assert len(MODE_KEYS) == len(set(MODE_KEYS))
    for mode in MODES:
        assert mode.name and mode.glyph and mode.accent
        assert mode.prompt and mode.description


def test_tab_cycles_in_both_directions_and_wraps() -> None:
    ui = make_ui()
    assert ui.mode.key == "get"
    assert ui.cycle_mode().key == "info"
    assert ui.cycle_mode(-1).key == "get"
    assert ui.cycle_mode(-1).key == MODES[-1].key
    for mode in MODES:
        assert ui.cycle_mode().key == mode.key
    assert ui.mode.key == MODES[-1].key


def test_mode_header_uses_the_active_mode() -> None:
    ui = make_ui()
    fragments = ui.mode_header()
    text = "".join(part for _, part in fragments)
    assert "DOWNLOAD" in text
    assert "01/08" in text
    assert text.count("●") == 1

    ui.cycle_mode(2)
    fragments = ui.mode_header()
    text = "".join(part for _, part in fragments)
    assert "SEARCH" in text
    assert "03/08" in text
    assert any(MODES[2].accent in style for style, _ in fragments)


def test_each_mode_runs_its_own_action(monkeypatch: Any) -> None:
    calls: list[tuple[str, Any]] = []
    ui = make_ui()
    monkeypatch.setattr(ui, "cmd_get", lambda value: calls.append(("get", value)))
    monkeypatch.setattr(ui, "cmd_info", lambda value: calls.append(("info", value)))
    monkeypatch.setattr(ui, "cmd_search", lambda value: calls.append(("search", value)))
    monkeypatch.setattr(ui, "cmd_play", lambda value: calls.append(("play", value)))
    monkeypatch.setattr(ui, "cmd_config", lambda value: calls.append(("config", value)))
    monkeypatch.setattr(ui, "list_dir", lambda: calls.append(("files", None)))
    monkeypatch.setattr(ui, "run_command", lambda value: calls.append(("command", value)))
    monkeypatch.setattr(ui, "_need_input", lambda value: calls.append(("need", value)))

    link = "https://open.spotify.com/track/x"
    inputs = [link, link, "lofi", link, "", "", "", ""]
    for text in inputs:
        ui.run_mode(text)
        ui.cycle_mode()

    assert [call[0] for call in calls] == [
        "get",
        "info",
        "search",
        "play",
        "files",
        "command",
        "command",
        "config",
    ]

    calls.clear()
    ui.mode_index = 0
    ui.run_mode("")
    assert calls == [("need", "paste a Spotify link first")]


def test_search_mode_sends_playlist_prefix_to_the_playlist_search(monkeypatch: Any) -> None:
    ui = make_ui()
    ui.mode_index = 2
    captured: list[Any] = []
    monkeypatch.setattr(ui, "cmd_search", lambda value: captured.append(value))

    ui.run_mode("pl lofi beats")
    ui.run_mode("lofi beats")

    assert captured[0].type == "playlist"
    assert captured[0].query == "lofi beats"
    assert captured[1].type == "track"
    assert captured[1].query == "lofi beats"
