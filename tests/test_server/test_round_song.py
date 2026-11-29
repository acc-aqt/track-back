"""The Round's Song is read as the Round starts; every Guess is judged against it."""

import threading
import time
from contextlib import ExitStack
from dataclasses import replace
from typing import Any

import pytest
from fastapi.testclient import TestClient
from starlette.testclient import WebSocketTestSession

from track_back.game.song import Song
from track_back.music_service.abstract_adapter import AbstractMusicServiceAdapter
from track_back.music_service.error import MusicServiceError
from track_back.music_service.selection import MUSIC_SERVICES, MusicServiceType
from track_back.server.server import Server

# Long enough for both Guesses to reach the server and wait for the Song.
GUESS_ARRIVAL_SECONDS = 0.1

SONGS = [
    Song(title="Yesterday", artist="The Beatles", release_year=1965),
    Song(title="Bohemian Rhapsody", artist="Queen", release_year=1975),
    Song(title="Bad Guy", artist="Billie Eilish", release_year=2019),
]


class SkippingMusicService(AbstractMusicServiceAdapter):
    """A Music Service whose current Song changes on every read."""

    service_name = "Skipping Music Service"

    def __init__(self) -> None:
        self.reads = 0

    def current_song(self) -> Song:
        song = SONGS[self.reads % len(SONGS)]
        self.reads += 1
        return song

    def start_playback(self) -> None:
        pass

    def next_track(self) -> None:
        pass


class LaggingSkipMusicService(AbstractMusicServiceAdapter):
    """A Music Service whose skips land only after a few more reads."""

    service_name = "Lagging Skip Music Service"

    def __init__(self, lag: int) -> None:
        self.lag = lag
        self.playing = 0
        self.reads_until_skip_lands = 0

    def current_song(self) -> Song:
        if self.reads_until_skip_lands:
            self.reads_until_skip_lands -= 1
            return SONGS[(self.playing - 1) % len(SONGS)]
        return SONGS[self.playing % len(SONGS)]

    def start_playback(self) -> None:
        pass

    def next_track(self) -> None:
        self.playing += 1
        self.reads_until_skip_lands = self.lag


class PausingMusicService(AbstractMusicServiceAdapter):
    """A Music Service that pauses when it skips, and can't read while paused."""

    service_name = "Pausing Music Service"

    def __init__(self) -> None:
        self.paused = False

    def current_song(self) -> Song:
        if self.paused:
            raise MusicServiceError("Nothing is playing.")
        return SONGS[0]

    def start_playback(self) -> None:
        self.paused = False

    def next_track(self) -> None:
        self.paused = True


class BrokenSkipMusicService(AbstractMusicServiceAdapter):
    """A Music Service that can't skip to the next track."""

    service_name = "Broken Skip Music Service"

    def current_song(self) -> Song:
        return SONGS[0]

    def start_playback(self) -> None:
        pass

    def next_track(self) -> None:
        raise MusicServiceError("Cannot skip to the next track.")


class GatedMusicService(AbstractMusicServiceAdapter):
    """A Music Service whose reads wait until the test opens its gate."""

    service_name = "Gated Music Service"

    def __init__(self) -> None:
        self.gate = threading.Event()
        self.playing = 0
        self.reads = 0
        self._read_begun = threading.Condition()

    def current_song(self) -> Song:
        with self._read_begun:
            self.reads += 1
            self._read_begun.notify_all()
        if not self.gate.wait(timeout=2):
            raise MusicServiceError("The test never opened the gate.")
        return SONGS[self.playing % len(SONGS)]

    def start_playback(self) -> None:
        pass

    def next_track(self) -> None:
        self.playing += 1

    def wait_for_reads(self, count: int) -> bool:
        with self._read_begun:
            return self._read_begun.wait_for(lambda: self.reads >= count, timeout=5)


class GatedPlaybackMusicService(SkippingMusicService):
    """A Music Service whose playback starts only once the test opens its gate."""

    service_name = "Gated Playback Music Service"

    def __init__(self) -> None:
        super().__init__()
        self.gate = threading.Event()
        self.playback_begun = threading.Event()
        self.waited_in_vain = False

    def start_playback(self) -> None:
        self.playback_begun.set()
        self.waited_in_vain = not self.gate.wait(timeout=2)


@pytest.fixture
def music_service() -> SkippingMusicService:
    return SkippingMusicService()


def _client_for(*music_services: AbstractMusicServiceAdapter) -> TestClient:
    """Return a client whose new Game Sessions get these Music Services in order."""
    unused = list(music_services)
    music_services_by_type = {
        **MUSIC_SERVICES,
        MusicServiceType.MOCK: replace(
            MUSIC_SERVICES[MusicServiceType.MOCK], build=lambda _covers: unused.pop(0)
        ),
    }
    server = Server(
        music_service=MusicServiceType.MOCK, music_services=music_services_by_type
    )
    return TestClient(server.app)


@pytest.fixture
def client(music_service: SkippingMusicService) -> TestClient:
    return _client_for(music_service)


def _receive(ws: WebSocketTestSession) -> dict[str, Any]:
    message: dict[str, Any] = ws.receive_json()
    return message


def _receive_guess_result(ws: WebSocketTestSession) -> dict[str, Any]:
    while (message := _receive(ws))["type"] != "guess_result":
        assert message["type"] == "other_player_guess"
    return message


def _create(
    client: TestClient, session_name: str, *user_names: str, target: int = 3
) -> None:
    response = client.post(
        "/create", json={"game_id": session_name, "target_song_count": target}
    )
    assert response.status_code == 201
    for user_name in user_names:
        client.post("/join", json={"game_id": session_name, "user_name": user_name})


def _start(
    client: TestClient, session_name: str, *sockets: WebSocketTestSession
) -> None:
    for ws in sockets:
        assert _receive(ws)["type"] == "welcome"
    assert client.post("/start", json={"game_id": session_name}).status_code == 200
    for ws in sockets:
        assert _receive(ws)["type"] == "your_turn"


def _receive_guess_request(ws: WebSocketTestSession) -> dict[str, Any]:
    while (message := _receive(ws))["type"] != "your_turn":
        assert message["type"] == "other_player_guess"
    return message


def _play_round(*sockets: WebSocketTestSession) -> list[dict[str, Any]]:
    """Let each Player guess at the start of their Timeline; return the results."""
    results = []
    for ws in sockets:
        ws.send_json({"type": "guess", "index": 0})
        results.append(_receive_guess_result(ws))
    return results


def _play_solo_rounds(
    music_service: AbstractMusicServiceAdapter, rounds: int
) -> list[dict[str, Any]]:
    """Let one Player guess in each of the first Rounds; return the guess results."""
    client = _client_for(music_service)
    _create(client, "party", "solo")
    with client.websocket_connect("/ws/party/solo") as ws:
        _start(client, "party", ws)
        results = []
        for _ in range(rounds):
            ws.send_json({"type": "guess", "index": 0})
            results.append(_receive(ws))
            assert _receive(ws)["type"] == "your_turn"
        return results


def test_the_rounds_song_is_read_when_the_round_starts() -> None:
    music_service = GatedMusicService()
    client = _client_for(music_service)
    _create(client, "party", "solo")

    with client.websocket_connect("/ws/party/solo") as ws:
        _start(client, "party", ws)

        assert music_service.wait_for_reads(1), "no Guess has been made yet"
        music_service.gate.set()


def test_a_guess_made_while_the_song_is_being_read_waits_for_it() -> None:
    music_service = GatedMusicService()
    client = _client_for(music_service)
    _create(client, "party", "alice", "bob")

    with (
        client.websocket_connect("/ws/party/alice") as alice,
        client.websocket_connect("/ws/party/bob") as bob,
    ):
        _start(client, "party", alice, bob)
        assert music_service.wait_for_reads(1)

        alice.send_json({"type": "guess", "index": 0})
        music_service.gate.set()

        assert _receive(alice)["last_song"]["title"] == "Yesterday"
        assert music_service.reads == 1


def test_a_guess_waiting_for_the_song_is_rejected_if_another_guess_wins_first() -> None:
    music_service = GatedMusicService()
    client = _client_for(music_service)
    _create(client, "party", "alice", "bob", target=1)

    with (
        client.websocket_connect("/ws/party/alice") as alice,
        client.websocket_connect("/ws/party/bob") as bob,
    ):
        _start(client, "party", alice, bob)
        alice.send_json({"type": "guess", "index": 0})
        bob.send_json({"type": "guess", "index": 0})
        assert music_service.wait_for_reads(1)
        time.sleep(GUESS_ARRIVAL_SECONDS)
        music_service.gate.set()

        # Either Guess may be judged first; the other must then be rejected.
        winner_first, loser_first = _receive(alice), _receive(bob)
        loser = bob
        if winner_first["type"] != "guess_result":
            winner_first, loser_first, loser = loser_first, winner_first, alice
        loser_messages = [loser_first, _receive(loser), _receive(loser)]
        assert winner_first["game_over"] is True
        assert {"type": "error", "message": "Game not running."} in loser_messages
        assert "guess_result" not in [message["type"] for message in loser_messages]


def test_every_guess_in_a_round_is_judged_against_the_same_song(
    client: TestClient,
) -> None:
    _create(client, "party", "alice", "bob")
    with (
        client.websocket_connect("/ws/party/alice") as alice,
        client.websocket_connect("/ws/party/bob") as bob,
    ):
        _start(client, "party", alice, bob)
        alice_result, bob_result = _play_round(alice, bob)

    assert alice_result["last_song"]["title"] == "Yesterday"
    assert bob_result["last_song"]["title"] == "Yesterday"


def test_the_song_is_read_once_per_round(
    client: TestClient, music_service: SkippingMusicService
) -> None:
    _create(client, "party", "alice", "bob", "carol")
    with ExitStack() as stack:
        sockets = [
            stack.enter_context(client.websocket_connect(f"/ws/party/{user_name}"))
            for user_name in ("alice", "bob", "carol")
        ]
        _start(client, "party", *sockets)
        _play_round(*sockets)
        for ws in sockets:
            _receive_guess_request(ws)

        second_round_result = _play_round(sockets[0])[0]

        assert second_round_result["last_song"]["title"] == "Bohemian Rhapsody"
        assert music_service.reads == 2


def test_a_read_that_returns_the_previous_rounds_song_is_retried() -> None:
    results = _play_solo_rounds(LaggingSkipMusicService(lag=2), rounds=2)

    assert [result["last_song"]["title"] for result in results] == [
        "Yesterday",
        "Bohemian Rhapsody",
    ]


def test_the_same_song_twice_in_a_row_is_accepted_once_the_retries_run_out() -> None:
    results = _play_solo_rounds(LaggingSkipMusicService(lag=100), rounds=2)

    assert [result["last_song"]["title"] for result in results] == [
        "Yesterday",
        "Yesterday",
    ]


def test_a_failed_skip_still_answers_the_last_guess_and_starts_the_next_round() -> None:
    results = _play_solo_rounds(BrokenSkipMusicService(), rounds=2)

    assert [result["type"] for result in results] == ["guess_result", "guess_result"]


def test_music_paused_at_the_skip_is_resumed_on_the_next_rounds_first_guess() -> None:
    results = _play_solo_rounds(PausingMusicService(), rounds=2)

    assert [result["type"] for result in results] == ["guess_result", "guess_result"]


def test_a_round_started_by_a_disconnect_reads_its_song_at_once() -> None:
    music_service = GatedMusicService()
    music_service.gate.set()
    client = _client_for(music_service)
    _create(client, "party", "alice", "bob")

    with (
        client.websocket_connect("/ws/party/alice") as alice,
        client.websocket_connect("/ws/party/bob") as bob,
    ):
        _start(client, "party", alice, bob)
        _play_round(alice)
        bob.close()
        assert _receive(alice)["type"] == "user_disconnected"
        assert _receive(alice)["type"] == "your_turn"

        assert music_service.wait_for_reads(2), "alice hasn't guessed this Round"


def test_players_get_prompt_replies_while_a_song_is_being_read() -> None:
    slow_music_service = GatedMusicService()
    with _client_for(slow_music_service, SkippingMusicService()) as client:
        _create(client, "slow", "alice", "bob")
        _create(client, "quick", "carol")
        with (
            client.websocket_connect("/ws/slow/alice") as alice,
            client.websocket_connect("/ws/slow/bob") as bob,
            client.websocket_connect("/ws/quick/carol") as carol,
        ):
            _start(client, "slow", alice, bob)
            alice.send_json({"type": "guess", "index": 0})

            bob.send_json({"type": "nonsense"})
            assert _receive(bob)["type"] == "error"
            _start(client, "quick", carol)
            assert _play_round(carol)[0]["type"] == "guess_result"

            slow_music_service.gate.set()
            assert _receive(alice)["type"] == "guess_result"


def test_players_get_prompt_replies_while_a_game_starts_its_playback() -> None:
    slow_music_service = GatedPlaybackMusicService()
    with _client_for(slow_music_service, SkippingMusicService()) as client:
        _create(client, "slow", "alice")
        _create(client, "quick", "carol")
        with (
            client.websocket_connect("/ws/slow/alice") as alice,
            client.websocket_connect("/ws/quick/carol") as carol,
        ):
            assert _receive(alice)["type"] == "welcome"
            slow_start = threading.Thread(
                target=client.post,
                args=("/start",),
                kwargs={"json": {"game_id": "slow"}},
            )
            slow_start.start()
            assert slow_music_service.playback_begun.wait(timeout=2)

            _start(client, "quick", carol)
            assert _play_round(carol)[0]["type"] == "guess_result"

            slow_music_service.gate.set()
            slow_start.join()
            assert _receive(alice)["type"] == "your_turn"
            assert not slow_music_service.waited_in_vain, "carol waited for the gate"


def test_the_guess_request_carries_nothing_about_the_rounds_song(
    client: TestClient,
) -> None:
    _create(client, "party", "solo")
    with client.websocket_connect("/ws/party/solo") as ws:
        assert _receive(ws)["type"] == "welcome"
        client.post("/start", json={"game_id": "party"})
        guess_request = _receive(ws)

    assert guess_request == {
        "type": "your_turn",
        "message": "Place the new Song in your Timeline!",
        "next_player": "solo",
        "song_list": [],
        "target_song_count": 3,
        "other_players": [],
    }
