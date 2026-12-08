"""Playlist and album paging through the anonymous PathFinder gateway."""

from __future__ import annotations

from copy import deepcopy
from typing import Any

from spoti_cl.spotify.client import ALBUM_PAGE_SIZE, PLAYLIST_PAGE_SIZE, SpotifyClient


class FakeSession:
    """Just enough of SpotifySession for the client to build a bearer token."""

    user_agent = "test"

    def token_for(self, identifier: str, kind: str) -> str:
        return "token"


def _pages(total: int, size: int) -> list[list[dict[str, Any]]]:
    return [
        [{"id": f"item-{offset + index}"} for index in range(min(size, total - offset))]
        for offset in range(0, total, size)
    ]


def test_playlist_fetches_every_page(monkeypatch: Any) -> None:
    """A playlist longer than one page must be gathered across several calls."""
    total = PLAYLIST_PAGE_SIZE * 2 + 16
    pages = _pages(total, PLAYLIST_PAGE_SIZE)
    calls: list[dict[str, Any]] = []

    def fake_pathfinder(operation: str, variables: dict[str, Any], token: str) -> dict[str, Any]:
        assert operation == "fetchPlaylist"
        calls.append(deepcopy(variables))
        index = variables["offset"] // PLAYLIST_PAGE_SIZE
        return {
            "playlistV2": {
                "name": "long playlist",
                "content": {"totalCount": total, "items": pages[index]},
            }
        }

    client = SpotifyClient(FakeSession())  # type: ignore[arg-type]
    monkeypatch.setattr(client, "pathfinder", fake_pathfinder)
    playlist = client.get_playlist("id")

    assert len(playlist["content"]["items"]) == total
    assert len({item["id"] for item in playlist["content"]["items"]}) == total
    assert [call["offset"] for call in calls] == [0, PLAYLIST_PAGE_SIZE, PLAYLIST_PAGE_SIZE * 2]
    assert playlist["content"]["items"][-1]["id"] == f"item-{total - 1}"


def test_album_fetches_every_page(monkeypatch: Any) -> None:
    """Albums use a smaller page but follow the same offset loop."""
    total = ALBUM_PAGE_SIZE + 7
    pages = _pages(total, ALBUM_PAGE_SIZE)
    calls: list[int] = []

    def fake_pathfinder(operation: str, variables: dict[str, Any], token: str) -> dict[str, Any]:
        assert operation == "getAlbum"
        calls.append(variables["offset"])
        index = variables["offset"] // ALBUM_PAGE_SIZE
        return {
            "albumUnion": {
                "name": "long album",
                "tracksV2": {"totalCount": total, "items": pages[index]},
            }
        }

    client = SpotifyClient(FakeSession())  # type: ignore[arg-type]
    monkeypatch.setattr(client, "pathfinder", fake_pathfinder)
    album = client.get_album("id")

    assert len(album["tracksV2"]["items"]) == total
    assert calls == [0, ALBUM_PAGE_SIZE]


def test_playlist_stops_on_empty_page(monkeypatch: Any) -> None:
    """A stale totalCount must not spin forever once Spotify runs dry."""
    calls: list[int] = []

    def fake_pathfinder(operation: str, variables: dict[str, Any], token: str) -> dict[str, Any]:
        calls.append(variables["offset"])
        items = [{"id": "item-0"}] if variables["offset"] == 0 else []
        return {
            "playlistV2": {
                "name": "short playlist",
                "content": {"totalCount": 900, "items": items},
            }
        }

    client = SpotifyClient(FakeSession())  # type: ignore[arg-type]
    monkeypatch.setattr(client, "pathfinder", fake_pathfinder)
    playlist = client.get_playlist("id")

    assert len(playlist["content"]["items"]) == 1
    assert calls == [0, PLAYLIST_PAGE_SIZE]
