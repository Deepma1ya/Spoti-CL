"""Automatic browser-cookie retry for YouTube's sign-in challenge."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yt_dlp

from spoti_cl.audio.download import DownloadOptions, download_match
from spoti_cl.cookies import browser_candidates, detect_browsers, is_bot_check
from spoti_cl.models import Artist, Candidate, Match, Track


def test_bot_check_detection() -> None:
    assert is_bot_check("ERROR: Sign in to confirm you're not a bot")
    assert is_bot_check("[youtube] Confirm you're human")
    assert not is_bot_check("video unavailable")
    assert not is_bot_check("HTTP 500")


def test_browser_candidates(monkeypatch: Any) -> None:
    monkeypatch.setattr("spoti_cl.cookies.detect_browsers", lambda: ["edge", "chrome"])
    assert browser_candidates("auto") == ["edge", "chrome"]
    assert browser_candidates("FIREFOX") == ["firefox"]
    assert browser_candidates("none") == []
    assert isinstance(detect_browsers(), list)


def test_bot_check_retries_with_browser_cookies(monkeypatch: Any, tmp_path: Any) -> None:
    calls: list[dict[str, Any]] = []

    class FakeYDL:
        def __init__(self, options: dict[str, Any]) -> None:
            calls.append(options)

        def __enter__(self) -> FakeYDL:
            return self

        def __exit__(self, *args: Any) -> None:
            pass

        def extract_info(self, url: str, download: bool = False) -> dict[str, Any]:
            if len(calls) == 1:
                raise RuntimeError("Sign in to confirm you're not a bot")
            template = calls[-1]["outtmpl"]
            produced = Path(
                template.replace("%(id)s", "id").replace("%(ext)s", "m4a")
            )
            produced.write_bytes(b"audio")
            return {"requested_downloads": [{"filepath": str(produced)}]}

    monkeypatch.setattr(yt_dlp, "YoutubeDL", FakeYDL)
    track = Track(id="t1", name="song", artists=[Artist(name="artist")])
    match = Match(track=track, candidate=Candidate(video_id="id", title="song"), score=1.0)
    options = DownloadOptions(
        output_dir=tmp_path,
        embed_cover=False,
        embed_metadata=False,
        cookie_browser="edge",
    )

    outcome = download_match(match, options)

    assert outcome.ok
    assert len(calls) == 2
    assert calls[0].get("cookiesfrombrowser") is None
    assert calls[1]["cookiesfrombrowser"] == ("edge", None, None, None)
    assert (tmp_path / "artist - song.m4a").exists()


def test_ordinary_errors_do_not_retry(monkeypatch: Any, tmp_path: Any) -> None:
    calls: list[int] = []

    class FakeYDL:
        def __init__(self, options: dict[str, Any]) -> None:
            calls.append(1)

        def __enter__(self) -> FakeYDL:
            return self

        def __exit__(self, *args: Any) -> None:
            pass

        def extract_info(self, url: str, download: bool = False) -> dict[str, Any]:
            raise RuntimeError("video unavailable")

    monkeypatch.setattr(yt_dlp, "YoutubeDL", FakeYDL)
    track = Track(id="t1", name="song", artists=[Artist(name="artist")])
    match = Match(track=track, candidate=Candidate(video_id="id", title="song"), score=1.0)

    outcome = download_match(match, DownloadOptions(output_dir=tmp_path))

    assert "video unavailable" in outcome.error
    assert len(calls) == 1
