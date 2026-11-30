"""Implementation of the AppleMusicAdapter class."""

import re
import subprocess
import sys
import tempfile
import time
from collections import Counter
from pathlib import Path

import httpx

from track_back.game.song import Song
from track_back.music_service.abstract_adapter import AbstractMusicServiceAdapter
from track_back.music_service.covers import CoverStore, cover_url
from track_back.music_service.error import MusicServiceError

OSA_SCRIPT_PATH = "osascript"
SIPS_PATH = "sips"
COVER_SIZE_PX = 300
COVER_TIMEOUT_SECONDS = 5
ITUNES_SEARCH_URL = "https://itunes.apple.com/search"
YEAR_LOOKUP_TIMEOUT_SECONDS = 5
SONG_SETTLE_SECONDS = 0.2
SONG_READ_ATTEMPTS = 5
DEFAULT_STORE_COUNTRY = "US"
DEFAULTS_PATH = "defaults"
VERSION_SUFFIX = re.compile(r"\s*(\([^()]*\)|\[[^\[\]]*\]|\s-\s.*)$")
ARTIST_SEPARATOR = re.compile(
    r"\s*(?:&|,|\bfeat\.?|\bft\.?|\bfeaturing\b|\bx\b|\band\b|\bvs\.?)\s*",
    re.IGNORECASE,
)

EXPORT_ARTWORK_SCRIPT = """
on run argv
    tell application "Music"
        if (count of artworks of current track) is 0 then return "none"
        set artworkData to raw data of artwork 1 of current track
    end tell
    set outFile to open for access (POSIX file (item 1 of argv)) with write permission
    try
        set eof outFile to 0
        write artworkData to outFile
    on error errorMessage
        close access outFile
        error errorMessage
    end try
    close access outFile
    return "ok"
end run
"""


class AppleMusicAdapter(AbstractMusicServiceAdapter):
    """Uses AppleScripts to interact with Apple Music.

    Parameters
    ----------
    cover_store : CoverStore
        Where the album covers of the current Songs are published.
    """

    service_name = "Apple Music"

    def __init__(self, cover_store: CoverStore) -> None:
        if not self.running_on_macos():
            raise MusicServiceError("Apple Music is only supported on macOS!")
        if not self.music_app_is_running():
            raise MusicServiceError("Apple Music is not running!")
        self._cover_store = cover_store

    def current_song(self) -> Song:
        """Get the currently playing song.

        Right after a skip, Music.app may still report some of the previous
        track's properties, so the song is read until two reads agree.
        """
        reading = self._read_song_info()
        for _ in range(SONG_READ_ATTEMPTS - 1):
            time.sleep(SONG_SETTLE_SECONDS)
            previous, reading = reading, self._read_song_info()
            if reading == previous:
                break
        track_name, artist_name, release_year = reading

        release_year_int = int(release_year) if release_year.isdigit() else 0
        if release_year_int == 0:
            release_year_int = _lookup_release_year(track_name, artist_name)

        return Song(
            title=track_name,
            artist=artist_name,
            release_year=release_year_int,
            album_cover_url=self._current_cover_url(),
        )

    def _read_song_info(self) -> tuple[str, str, str]:
        """Read the current track's title, artist and year from Music.app."""
        separator = "TrackBackSeparator"
        script = f"""
    tell application "Music"
        if player state is playing then
            set trackName to name of current track
            set artistName to artist of current track
            set releaseYear to year of current track
            return trackName & "{separator}" & artistName & "{separator}" & releaseYear
        else
            return "No song is currently playing"
        end if
    end tell
    """
        result = subprocess.run(  # noqa: S603
            [OSA_SCRIPT_PATH, "-e", script],
            capture_output=True,
            text=True,
            check=False,
        )
        try:
            track_name, artist_name, release_year = result.stdout.strip().split(
                separator
            )
        except ValueError as err:
            raise MusicServiceError(
                f"Failed to parse the current song information. "
                f"Output was '{result.stdout}'. Check if a song is playing!"
            ) from err
        return track_name, artist_name, release_year

    def _current_cover_url(self) -> str:
        """Return the URL of the current track's cover, or "" if it has none."""
        with tempfile.TemporaryDirectory() as tmp_dir:
            artwork_path = Path(tmp_dir) / "artwork"
            try:
                result = subprocess.run(  # noqa: S603
                    [OSA_SCRIPT_PATH, "-e", EXPORT_ARTWORK_SCRIPT, str(artwork_path)],
                    capture_output=True,
                    text=True,
                    check=False,
                    timeout=COVER_TIMEOUT_SECONDS,
                )
            except (OSError, subprocess.SubprocessError):
                return ""
            if result.stdout.strip() != "ok" or not artwork_path.is_file():
                return ""
            image = _resized_to_jpeg(artwork_path) or artwork_path.read_bytes()
        return cover_url(self._cover_store.add(image))

    def start_playback(self) -> None:
        """Start playing music."""
        script = """
    tell application "Music"
        play
    end tell
    """

        subprocess.run([OSA_SCRIPT_PATH, "-e", script], check=False)  # noqa: S603

    def next_track(self) -> None:
        """Skip to the next track."""
        script = """
    tell application "Music"
        next track
    end tell
    """
        subprocess.run([OSA_SCRIPT_PATH, "-e", script], check=False)  # noqa: S603

    @staticmethod
    def running_on_macos() -> bool:
        """Return True if the OS is macOS."""
        return sys.platform == "darwin"

    @staticmethod
    def music_app_is_running() -> bool:
        """Return True if the Music app is running."""
        script = (
            'tell application "System Events" to (name of processes) contains "Music"'
        )
        result = subprocess.run(  # noqa: S603
            [OSA_SCRIPT_PATH, "-e", script],
            capture_output=True,
            text=True,
            check=False,
        )
        return result.stdout.strip().lower() == "true"


def _resized_to_jpeg(image_path: Path) -> bytes | None:
    """Return the image shrunk to a small JPEG, or None if sips fails."""
    out_path = image_path.with_suffix(".jpg")
    try:
        result = subprocess.run(  # noqa: S603
            [
                SIPS_PATH,
                "-s",
                "format",
                "jpeg",
                "-Z",
                str(COVER_SIZE_PX),
                str(image_path),
                "--out",
                str(out_path),
            ],
            capture_output=True,
            text=True,
            check=False,
            timeout=COVER_TIMEOUT_SECONDS,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if result.returncode != 0 or not out_path.is_file():
        return None
    return out_path.read_bytes()


def _lookup_release_year(title: str, artist: str) -> int:
    """Look up a song's original release year in the iTunes catalog, or 0.

    Music reports no year for streamed tracks that are not in the library.
    The Mac's region store is searched first, since that is the catalog the
    tracks come from, then the US store.
    """
    for country in dict.fromkeys([_store_country(), DEFAULT_STORE_COUNTRY]):
        year = _catalog_release_year(title, artist, country)
        if year:
            return year
    return 0


def _catalog_release_year(title: str, artist: str, country: str) -> int:
    """Return the original year of a matching song in one store, or 0."""
    try:
        response = httpx.get(
            ITUNES_SEARCH_URL,
            params={
                "term": f"{artist} {_base_title(title)}",
                "entity": "song",
                "limit": 50,
                "country": country,
            },
            timeout=YEAR_LOOKUP_TIMEOUT_SECONDS,
        )
        response.raise_for_status()
        results = response.json().get("results", [])
    except (httpx.HTTPError, ValueError):
        return 0
    years = [
        int(result["releaseDate"][:4])
        for result in results
        if _same_song(result, title, artist)
        and str(result.get("releaseDate", ""))[:4].isdigit()
    ]
    return _original_year(years)


def _original_year(years: list[int]) -> int:
    """Return the earliest year found more than once, else the earliest, else 0.

    A lone earlier year is usually a misdated catalog entry, while the
    original release tends to be listed on several albums.
    """
    counts = Counter(years)
    repeated = [year for year, count in counts.items() if count > 1]
    return min(repeated or years, default=0)


def _same_song(result: dict[str, str], title: str, artist: str) -> bool:
    """Return True if a catalog result is a version of the given song."""
    same_title = _base_title(result.get("trackName", "")) == _base_title(title)
    shared_artist = _artist_names(result.get("artistName", "")) & _artist_names(artist)
    return same_title and bool(shared_artist)


def _base_title(title: str) -> str:
    """Return the title without version suffixes like "(Radio Edit)"."""
    previous = None
    while previous != title:
        previous = title
        title = VERSION_SUFFIX.sub("", title)
    return title.strip().casefold()


def _artist_names(artist: str) -> set[str]:
    """Return the individual artists credited in an artist string."""
    return {
        name.strip().casefold()
        for name in ARTIST_SEPARATOR.split(artist)
        if name.strip()
    }


def _store_country() -> str:
    """Return the Mac's region code, e.g. "DE", or the default store's."""
    try:
        result = subprocess.run(  # noqa: S603
            [DEFAULTS_PATH, "read", "-g", "AppleLocale"],
            capture_output=True,
            text=True,
            check=False,
            timeout=YEAR_LOOKUP_TIMEOUT_SECONDS,
        )
    except (OSError, subprocess.SubprocessError):
        return DEFAULT_STORE_COUNTRY
    region = result.stdout.strip().partition("@")[0].rpartition("_")[2]
    if len(region) == 2 and region.isalpha():  # noqa: PLR2004
        return region.upper()
    return DEFAULT_STORE_COUNTRY
