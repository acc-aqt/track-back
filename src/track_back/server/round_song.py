"""Reads each Round's Song in the background, from the moment the Round starts."""

import asyncio
import logging
import time
from concurrent.futures import Future, ThreadPoolExecutor

from track_back.game.errors import MusicPlaybackError
from track_back.game.song import Song
from track_back.music_service.abstract_adapter import AbstractMusicServiceAdapter
from track_back.music_service.error import MusicServiceError

logger = logging.getLogger(__name__)

STALE_READ_RETRIES = 5
STALE_READ_RETRY_INTERVAL_SECONDS = 0.3
# A Game Session mostly runs one Music Service call at a time, so about this
# many sessions can wait on a slow Music Service before the rest queue up.
MUSIC_SERVICE_WORKERS = 8

# Music Service calls block, so they run here instead of on the event loop.
_music_service_calls = ThreadPoolExecutor(
    max_workers=MUSIC_SERVICE_WORKERS, thread_name_prefix="music-service"
)


class RoundSong:
    """The current Round's Song, read off the event loop as the Round starts.

    By the time a Player drops the Song, it is usually already known. Every
    Guess in a Round is judged against the same Song.
    """

    def __init__(self, music_service: AbstractMusicServiceAdapter) -> None:
        self._music_service = music_service
        self._lookup: Future[Song] | None = None

    async def start_playback(self) -> None:
        """Start the music for a game that is about to start."""
        try:
            await asyncio.wrap_future(
                _music_service_calls.submit(self._music_service.start_playback)
            )
        except MusicServiceError as e:
            raise MusicPlaybackError(self._music_service.service_name) from e

    def start_first_round(self) -> None:
        """Read the Song of a game that has just started playing."""
        self._lookup = _music_service_calls.submit(self._music_service.current_song)

    def start_next_round(self) -> None:
        """Skip to the next track and read the new Round's Song."""
        self._lookup = _music_service_calls.submit(
            self._skip_and_read, self._known_song()
        )

    async def get(self) -> Song:
        """Return the Round's Song, waiting for a lookup still in flight.

        If the lookup failed, for example because the music was paused, it
        starts playback once and reads again.
        """
        lookup = self._started_lookup()
        try:
            return await _wait_for(lookup)
        except MusicServiceError as e:
            if self._lookup is lookup:
                logger.warning(
                    "Could not read the Round's Song (%s); starting playback.", e
                )
                self._lookup = _music_service_calls.submit(
                    self._start_playback_and_read
                )
            return await _wait_for(self._started_lookup())

    def _started_lookup(self) -> Future[Song]:
        if self._lookup is None:
            raise RuntimeError("No Round has started.")
        return self._lookup

    def _known_song(self) -> Song | None:
        lookup = self._lookup
        if lookup is None or not lookup.done() or lookup.exception() is not None:
            return None
        return lookup.result()

    def _skip_and_read(self, previous_song: Song | None) -> Song:
        try:
            self._music_service.next_track()
        except MusicServiceError:
            logger.warning(
                "Could not skip to the next track; starting the Round anyway."
            )
        song = self._music_service.current_song()
        for _ in range(STALE_READ_RETRIES):
            if song != previous_song:
                break
            time.sleep(STALE_READ_RETRY_INTERVAL_SECONDS)
            song = self._music_service.current_song()
        return song

    def _start_playback_and_read(self) -> Song:
        self._music_service.start_playback()
        return self._music_service.current_song()


async def _wait_for(lookup: Future[Song]) -> Song:
    # Shielded, so a Player who leaves mid-wait doesn't cancel the Round's lookup.
    return await asyncio.shield(asyncio.wrap_future(lookup))
