"""Full application/game tests for integration of Apple Music."""

import subprocess
from collections.abc import Callable
from pathlib import Path

import httpx
import pytest

from track_back.game.game_logic import GameLogic
from track_back.game.player import Player
from track_back.music_service import apple_music
from track_back.music_service.apple_music import AppleMusicAdapter
from track_back.music_service.covers import COVER_URL_PREFIX, CoverStore
from track_back.music_service.error import MusicServiceError


@pytest.mark.skipif(
    not (
        AppleMusicAdapter.running_on_macos()
        and AppleMusicAdapter.music_app_is_running()
    ),
    reason="Needs macOS with Apple Music running",
)
def test_full_game_one_round() -> None:
    """Test a full game with one round."""
    player_1 = Player("Elton")
    player_2 = Player("John")

    music_service = AppleMusicAdapter(CoverStore())
    game = GameLogic(
        target_song_count=1,
        music_service=music_service,
    )
    music_service.start_playback()
    game.start_game(players=[player_1, player_2])
    # Simulate one user input: "0" to insert at start

    game.handle_guess("Elton", 0, music_service.current_song())

    assert game.is_game_over() is True

    winner = game.winner

    assert winner == player_1  # First player instantly wins after first input
    assert len(winner.timeline) == 1


ORIGINAL_ARTWORK = b"original artwork bytes"
RESIZED_COVER = b"resized cover bytes"


class FakeMac:
    """Stands in for osascript and sips, as seen through subprocess.run."""

    def __init__(
        self,
        artwork: bytes | None,
        sips_works: bool = True,
        sips_missing: bool = False,
        export_hangs: bool = False,
        playing: bool = True,
    ) -> None:
        self.artwork = artwork
        self.year = "1965"
        self.locale = "en_DE"
        self.playing = playing
        self.scripts: list[str] = []
        self.sips_works = sips_works
        self.sips_missing = sips_missing
        self.export_hangs = export_hangs
        self.readings: list[tuple[str, str, str]] = []

    def run(
        self, args: list[str], **_kwargs: object
    ) -> subprocess.CompletedProcess[str]:
        if args[0] != "osascript":
            return self._command_line_tool(args)
        script = args[2]
        self.scripts.append(script)
        if "artwork" in script:
            return self._export_artwork(Path(args[3]))
        if "TrackBackSeparator" in script:
            if not self.playing:
                return self._done("No song is currently playing")
            title, artist, year = (
                self.readings.pop(0)
                if len(self.readings) > 1
                else (self.readings or [("Yesterday", "The Beatles", self.year)])[0]
            )
            return self._done(
                f"{title}TrackBackSeparator{artist}TrackBackSeparator{year}"
            )
        if "player state is playing" in script:
            return self._done(str(self.playing).lower())
        return self._done("true")

    def started_playback(self) -> bool:
        return any(
            line.strip() == "play"
            for script in self.scripts
            for line in script.split("\n")
        )

    def _command_line_tool(self, args: list[str]) -> subprocess.CompletedProcess[str]:
        if args[0] == "defaults":
            return self._done(self.locale)
        return self._sips(args)

    def _export_artwork(self, path: Path) -> subprocess.CompletedProcess[str]:
        if self.export_hangs:
            raise subprocess.TimeoutExpired("osascript", timeout=5)
        if self.artwork is None:
            return self._done("none")
        path.write_bytes(self.artwork)
        return self._done("ok")

    def _sips(self, args: list[str]) -> subprocess.CompletedProcess[str]:
        if self.sips_missing:
            raise FileNotFoundError("sips")
        if not self.sips_works:
            return self._done("", returncode=1)
        Path(args[args.index("--out") + 1]).write_bytes(RESIZED_COVER)
        return self._done("")

    @staticmethod
    def _done(stdout: str, returncode: int = 0) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess([], returncode, stdout=stdout, stderr="")


@pytest.fixture
def covers() -> CoverStore:
    return CoverStore()


@pytest.fixture
def fake_mac(
    monkeypatch: pytest.MonkeyPatch, covers: CoverStore
) -> Callable[[FakeMac], AppleMusicAdapter]:
    always = staticmethod(lambda: True)
    monkeypatch.setattr(AppleMusicAdapter, "running_on_macos", always)
    monkeypatch.setattr(AppleMusicAdapter, "music_app_is_running", always)
    monkeypatch.setattr(apple_music, "SONG_SETTLE_SECONDS", 0)

    def adapter_on(mac: FakeMac) -> AppleMusicAdapter:
        monkeypatch.setattr(subprocess, "run", mac.run)
        return AppleMusicAdapter(covers)

    return adapter_on


def _served_cover(covers: CoverStore, url: str) -> bytes | None:
    assert url.startswith(COVER_URL_PREFIX)
    return covers.get(url.removeprefix(COVER_URL_PREFIX))


def test_current_song_has_resized_cover(
    fake_mac: Callable[[FakeMac], AppleMusicAdapter],
    covers: CoverStore,
) -> None:
    adapter = fake_mac(FakeMac(artwork=ORIGINAL_ARTWORK))

    song = adapter.current_song()

    assert song.title == "Yesterday"
    assert _served_cover(covers, song.album_cover_url) == RESIZED_COVER


def test_current_song_without_artwork_has_no_cover(
    fake_mac: Callable[[FakeMac], AppleMusicAdapter],
) -> None:
    adapter = fake_mac(FakeMac(artwork=None))

    assert adapter.current_song().album_cover_url == ""


def test_cover_falls_back_to_original_artwork_when_sips_fails(
    fake_mac: Callable[[FakeMac], AppleMusicAdapter],
    covers: CoverStore,
) -> None:
    adapter = fake_mac(FakeMac(artwork=ORIGINAL_ARTWORK, sips_works=False))

    song = adapter.current_song()

    assert _served_cover(covers, song.album_cover_url) == ORIGINAL_ARTWORK


def test_cover_falls_back_to_original_artwork_when_sips_is_missing(
    fake_mac: Callable[[FakeMac], AppleMusicAdapter],
    covers: CoverStore,
) -> None:
    adapter = fake_mac(FakeMac(artwork=ORIGINAL_ARTWORK, sips_missing=True))

    song = adapter.current_song()

    assert _served_cover(covers, song.album_cover_url) == ORIGINAL_ARTWORK


def test_hanging_artwork_export_leaves_song_without_cover(
    fake_mac: Callable[[FakeMac], AppleMusicAdapter],
) -> None:
    adapter = fake_mac(FakeMac(artwork=ORIGINAL_ARTWORK, export_hangs=True))

    song = adapter.current_song()

    assert song.title == "Yesterday"
    assert song.album_cover_url == ""


def test_current_song_while_paused_raises_without_starting_playback(
    fake_mac: Callable[[FakeMac], AppleMusicAdapter],
) -> None:
    mac = FakeMac(artwork=None, playing=False)
    adapter = fake_mac(mac)

    with pytest.raises(MusicServiceError):
        adapter.current_song()

    assert not mac.started_playback()


def _song_reads(mac: FakeMac) -> int:
    return sum("TrackBackSeparator" in script for script in mac.scripts)


def test_song_read_halfway_through_a_skip_is_read_again(
    fake_mac: Callable[[FakeMac], AppleMusicAdapter],
) -> None:
    mac = FakeMac(artwork=None)
    mac.readings = [
        ("Yesterday", "ABBA", "1974"),
        ("Waterloo", "ABBA", "1974"),
        ("Waterloo", "ABBA", "1974"),
    ]
    adapter = fake_mac(mac)

    song = adapter.current_song()

    assert (song.title, song.artist, song.release_year) == ("Waterloo", "ABBA", 1974)


def test_settled_song_is_read_twice(
    fake_mac: Callable[[FakeMac], AppleMusicAdapter],
) -> None:
    mac = FakeMac(artwork=None)
    adapter = fake_mac(mac)

    assert adapter.current_song().title == "Yesterday"
    assert _song_reads(mac) == 2


def _streamed_track_without_year(locale: str = "en_DE") -> FakeMac:
    mac = FakeMac(artwork=None)
    mac.year = "0"
    mac.locale = locale
    return mac


def _catalog_song(title: str, artist: str, year: int) -> dict[str, str]:
    return {
        "trackName": title,
        "artistName": artist,
        "releaseDate": f"{year}-01-01T08:00:00Z",
    }


def _fake_itunes(
    monkeypatch: pytest.MonkeyPatch,
    stores: dict[str, list[dict[str, str]]] | None,
) -> list[str]:
    """Replace the iTunes Search API with per-store results.

    stores None makes every request fail. Returns the stores searched.
    """
    searched: list[str] = []

    def get(url: str, *, params: dict[str, str], **_kwargs: object) -> httpx.Response:
        searched.append(params["country"])
        if stores is None:
            raise httpx.ConnectError("offline")
        return httpx.Response(
            200,
            json={"results": stores.get(params["country"], [])},
            request=httpx.Request("GET", url),
        )

    monkeypatch.setattr(httpx, "get", get)
    return searched


def test_year_from_music_is_used_without_catalog_lookup(
    fake_mac: Callable[[FakeMac], AppleMusicAdapter],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    searched = _fake_itunes(monkeypatch, {})
    adapter = fake_mac(FakeMac(artwork=None))

    assert adapter.current_song().release_year == 1965
    assert searched == []


def test_streamed_track_gets_year_of_same_song_by_same_artist(
    fake_mac: Callable[[FakeMac], AppleMusicAdapter],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _fake_itunes(
        monkeypatch,
        {
            "DE": [
                _catalog_song("Yesterday", "Cover Band", 1960),
                _catalog_song("Yesterday Once More", "The Beatles", 1961),
                _catalog_song("Yesterday", "The Beatles", 1965),
            ]
        },
    )
    adapter = fake_mac(_streamed_track_without_year())

    assert adapter.current_song().release_year == 1965


def test_catalog_versions_and_artist_credits_still_match(
    fake_mac: Callable[[FakeMac], AppleMusicAdapter],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _fake_itunes(
        monkeypatch,
        {
            "DE": [
                _catalog_song(
                    "yesterday (Remastered) - Live", "The Beatles & Friends", 1965
                )
            ]
        },
    )
    adapter = fake_mac(_streamed_track_without_year())

    assert adapter.current_song().release_year == 1965


def test_lone_misdated_catalog_entry_is_ignored(
    fake_mac: Callable[[FakeMac], AppleMusicAdapter],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _fake_itunes(
        monkeypatch,
        {
            "DE": [
                _catalog_song("Yesterday (Soundtrack)", "The Beatles", 1950),
                _catalog_song("Yesterday", "The Beatles", 1965),
                _catalog_song("Yesterday (Single)", "The Beatles", 1965),
                _catalog_song("Yesterday (Remastered)", "The Beatles", 2009),
                _catalog_song("Yesterday (Anthology)", "The Beatles", 2009),
            ]
        },
    )
    adapter = fake_mac(_streamed_track_without_year())

    assert adapter.current_song().release_year == 1965


def test_regional_store_is_searched_before_us_store(
    fake_mac: Callable[[FakeMac], AppleMusicAdapter],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    searched = _fake_itunes(
        monkeypatch,
        {
            "DE": [_catalog_song("Yesterday", "The Beatles", 1965)],
            "US": [_catalog_song("Yesterday", "The Beatles", 2009)],
        },
    )
    adapter = fake_mac(_streamed_track_without_year())

    assert adapter.current_song().release_year == 1965
    assert searched == ["DE"]


def test_us_store_is_searched_when_regional_store_lacks_song(
    fake_mac: Callable[[FakeMac], AppleMusicAdapter],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    searched = _fake_itunes(
        monkeypatch, {"US": [_catalog_song("Yesterday", "The Beatles", 1965)]}
    )
    adapter = fake_mac(_streamed_track_without_year())

    assert adapter.current_song().release_year == 1965
    assert searched == ["DE", "US"]


def test_unreadable_region_searches_only_us_store(
    fake_mac: Callable[[FakeMac], AppleMusicAdapter],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    searched = _fake_itunes(monkeypatch, {})
    adapter = fake_mac(_streamed_track_without_year(locale=""))

    assert adapter.current_song().release_year == 0
    assert searched == ["US"]


def test_failed_catalog_lookup_keeps_year_zero(
    fake_mac: Callable[[FakeMac], AppleMusicAdapter],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _fake_itunes(monkeypatch, None)
    adapter = fake_mac(_streamed_track_without_year())

    assert adapter.current_song().release_year == 0
