"""Preferred download format and the Ctrl+P preferences menu."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

from spoti_cl.config import Config
from spoti_cl.formats import FORMATS, FORMAT_LABELS, format_label
from spoti_cl.models import Artist, Track
from spoti_cl.tui import SpotiTUI


def test_every_format_has_a_menu_label() -> None:
    assert FORMATS[0] == "best"
    assert set(FORMAT_LABELS) == set(FORMATS)
    for fmt in FORMATS:
        assert fmt in format_label(fmt)


def test_config_normalises_an_unknown_or_mixed_case_format() -> None:
    assert Config(format="ogg").format == "best"
    assert Config(format="MP3").format == "mp3"


def test_preferences_menu_saves_the_selected_format(monkeypatch: Any) -> None:
    ui = SpotiTUI(config=Config())
    seen: dict[str, Any] = {}

    class FakeDialog:
        def run(self) -> str:
            return "flac"

    def fake_radiolist_dialog(**kwargs: Any) -> FakeDialog:
        seen.update(kwargs)
        return FakeDialog()

    import prompt_toolkit.shortcuts

    monkeypatch.setattr(prompt_toolkit.shortcuts, "radiolist_dialog", fake_radiolist_dialog)
    monkeypatch.setattr(Config, "save", lambda self: seen.update(saved=True))

    ui.preferences()

    assert seen["default"] == "best"
    assert [value for value, _ in seen["values"]] == list(FORMATS)
    assert ui.config.format == "flac"
    assert seen["saved"] is True
    assert ui._toast is not None and "flac" in ui._toast[0]


def test_configured_format_reaches_the_download_options(
    monkeypatch: Any, tmp_path: Any
) -> None:
    """The menu's choice must change what yt-dlp receives, not just a label."""
    ui = SpotiTUI(config=Config(format="flac"))
    track = Track(id="t1", name="song", artists=[Artist(name="artist")])
    captured: dict[str, Any] = {}

    class FakeBoard:
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            pass

        def __enter__(self) -> FakeBoard:
            return self

        def __exit__(self, *args: Any) -> None:
            pass

        def mark(self, *args: Any, **kwargs: Any) -> None:
            pass

    def fake_download_many(matches: Any, options: Any, **kwargs: Any) -> list[Any]:
        captured["fmt"] = options.fmt
        kwargs["on_result"](SimpleNamespace(track=track, ok=True, skipped=False, error=""))
        return []

    monkeypatch.setattr(ui, "_resolve", lambda link: track)
    monkeypatch.setattr(ui.app.matcher, "find", lambda value: object())
    monkeypatch.setattr(ui, "cwd", tmp_path)
    monkeypatch.setattr("spoti_cl.tui.DownloadBoard", FakeBoard)
    monkeypatch.setattr("spoti_cl.audio.download.download_many", fake_download_many)

    ui.cmd_get(["https://open.spotify.com/track/t1"])

    assert captured["fmt"] == "flac"


def test_preferences_menu_keeps_the_current_format_on_cancel(monkeypatch: Any) -> None:
    ui = SpotiTUI(config=Config(format="mp3"))

    class FakeDialog:
        def run(self) -> None:
            return None

    import prompt_toolkit.shortcuts

    monkeypatch.setattr(
        prompt_toolkit.shortcuts, "radiolist_dialog", lambda **kwargs: FakeDialog()
    )
    monkeypatch.setattr(
        Config, "save", lambda self: (_ for _ in ()).throw(AssertionError())
    )

    ui.preferences()

    assert ui.config.format == "mp3"
