"""The Ctrl+P command palette and its actions."""

from __future__ import annotations

from typing import Any

from spoti_cl.config import Config
from spoti_cl.tui import PALETTE_SECTIONS, SpotiTUI, palette_items


def test_palette_has_grouped_and_filterable_entries() -> None:
    assert [name for name, _ in PALETTE_SECTIONS] == [
        "Suggested",
        "Modes",
        "Download format",
        "Cookie source",
        "System",
    ]
    assert len(palette_items()) >= 20
    assert [item.action for item in palette_items("flac")] == ["format:flac"]
    assert any(item.action == "cmd:exit" for item in palette_items("exit"))


def test_palette_switches_modes_and_sets_the_format(monkeypatch: Any) -> None:
    ui = SpotiTUI(config=Config())
    monkeypatch.setattr(Config, "save", lambda self: None)

    assert ui.run_palette_action("mode:doctor") is False
    assert ui.mode.key == "doctor"

    assert ui.run_palette_action("format:mp3") is False
    assert ui.config.format == "mp3"
    assert ui._toast is not None and "mp3" in ui._toast[0]


def test_palette_selects_a_cookie_source(monkeypatch: Any) -> None:
    ui = SpotiTUI(config=Config())
    monkeypatch.setattr(Config, "save", lambda self: None)

    assert ui.run_palette_action("cookie:edge") is False
    assert ui.config.cookie_browser == "edge"
    assert ui._toast is not None and "edge" in ui._toast[0]


def test_palette_exit_action_stops_the_shell(monkeypatch: Any) -> None:
    ui = SpotiTUI(config=Config())
    called: list[str] = []
    monkeypatch.setattr(ui, "dispatch", lambda command: called.append(command))

    assert ui.run_palette_action("cmd:exit") is True
    assert ui.run_palette_action("cmd:help") is False
    assert called == ["help"]
