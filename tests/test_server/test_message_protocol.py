"""Tests pinning the WebSocket messages the server sends."""

from collections.abc import Callable
from typing import Any

import pytest
from fastapi.testclient import TestClient
from starlette.testclient import WebSocketTestSession

YESTERDAY = {
    "title": "Yesterday",
    "artist": "The Beatles",
    "release_year": 1965,
    "album_cover_url": "",
}


def _receive(ws: WebSocketTestSession) -> dict[str, Any]:
    message: dict[str, Any] = ws.receive_json()
    return message


def _receive_until(ws: WebSocketTestSession, msg_type: str) -> dict[str, Any]:
    while (message := _receive(ws))["type"] != msg_type:
        pass
    return message


def _join(client: TestClient, session_name: str, username: str) -> None:
    response = client.post(
        "/join", json={"game_id": session_name, "user_name": username}
    )
    assert response.status_code == 200


def test_join_is_broadcast_to_connected_players(
    client: TestClient, create_and_join: Callable[..., None]
) -> None:
    """A join is announced to players already connected."""
    session_name = "join-broadcast"
    create_and_join(session_name, "alice")

    with client.websocket_connect(f"/ws/{session_name}/alice") as ws:
        assert _receive(ws) == {
            "type": "welcome",
            "message": "Welcome alice, you're connected.",
        }
        _join(client, session_name, "bob")
        assert _receive(ws) == {
            "type": "player_joined",
            "message": "bob joined the game! There are now 2 players: alice, bob.",
            "user_name": "bob",
            "player_names": ["alice", "bob"],
        }


def test_a_player_who_leaves_the_lobby_is_missing_from_the_player_names(
    client: TestClient, create_and_join: Callable[..., None]
) -> None:
    """A Lobby disconnect lists the remaining Players in join order."""
    session_name = "lobby-leave"
    create_and_join(session_name, "alice", "bob", "carol")

    with client.websocket_connect(f"/ws/{session_name}/alice") as alice:
        _receive(alice)
        with client.websocket_connect(f"/ws/{session_name}/bob") as bob:
            _receive(bob)
        assert _receive(alice) == {
            "type": "user_disconnected",
            "message": "bob disconnected. bob can try to re-join the game.",
            "user_name": "bob",
            "player_names": ["alice", "carol"],
        }


def test_lobby_connect_without_join_registers_silently(
    client: TestClient, create_and_join: Callable[..., None]
) -> None:
    """Connecting in the lobby without /join registers the player unannounced."""
    session_name = "silent-lobby-connect"
    create_and_join(session_name, "alice")

    with client.websocket_connect(f"/ws/{session_name}/alice") as alice:
        assert _receive(alice)["type"] == "welcome"
        with client.websocket_connect(f"/ws/{session_name}/bob") as bob:
            assert _receive(bob)["type"] == "welcome"
            assert (
                client.post("/start", json={"game_id": session_name}).status_code == 200
            )
            assert _receive(alice)["type"] == "your_turn"
            assert _receive(bob)["type"] == "your_turn"


def test_start_and_next_round_send_your_turn(
    client: TestClient, create_and_join: Callable[..., None]
) -> None:
    """Start and round completion send your_turn with the timeline."""
    session_name = "your-turn"
    create_and_join(session_name, "alice", "bob")

    with (
        client.websocket_connect(f"/ws/{session_name}/alice") as ws1,
        client.websocket_connect(f"/ws/{session_name}/bob") as ws2,
    ):
        _receive(ws1)
        _receive(ws2)
        assert client.post("/start", json={"game_id": session_name}).status_code == 200

        assert _receive(ws1) == {
            "type": "your_turn",
            "message": "Place the new Song in your Timeline!",
            "next_player": "alice",
            "song_list": [],
            "target_song_count": 2,
            "other_players": [{"name": "bob", "song_list": [], "connected": True}],
        }
        assert _receive(ws2)["next_player"] == "bob"

        ws1.send_json({"type": "guess", "index": 0})
        assert _receive(ws1)["type"] == "guess_result"
        assert _receive(ws2) == {
            "type": "other_player_guess",
            "player": "alice",
            "result": "correct",
            "message": "alice made a guess. Guess was correct.",
            "song_count": 1,
        }

        ws2.send_json({"type": "guess", "index": 0})
        assert _receive(ws2)["type"] == "guess_result"
        assert _receive(ws1)["type"] == "other_player_guess"

        assert _receive(ws1) == {
            "type": "your_turn",
            "message": "New round! Make your guess!",
            "next_player": "alice",
            "song_list": [YESTERDAY],
            "target_song_count": 2,
            "other_players": [
                {"name": "bob", "song_list": [YESTERDAY], "connected": True}
            ],
        }
        assert _receive(ws2)["type"] == "your_turn"


def test_game_over_is_broadcast_to_every_player(
    client: TestClient, create_and_join: Callable[..., None]
) -> None:
    """The winning guess ends the game for every player."""
    session_name = "game-over"
    create_and_join(session_name, "alice", "bob")

    with (
        client.websocket_connect(f"/ws/{session_name}/alice") as ws1,
        client.websocket_connect(f"/ws/{session_name}/bob") as ws2,
    ):
        _receive(ws1)
        _receive(ws2)
        client.post("/start", json={"game_id": session_name})
        _receive(ws1)
        _receive(ws2)

        ws1.send_json({"type": "guess", "index": 0})
        _receive(ws1)
        _receive(ws2)
        ws2.send_json({"type": "guess", "index": 0})
        _receive(ws2)
        _receive(ws1)
        assert _receive(ws1)["type"] == "your_turn"
        assert _receive(ws2)["type"] == "your_turn"

        ws1.send_json({"type": "guess", "index": 1})
        assert _receive(ws1)["game_over"] is True
        assert _receive(ws2)["type"] == "other_player_guess"

        game_over = {
            "type": "game_over",
            "winner": "alice",
            "message": "alice has won the game!",
        }
        assert _receive_until(ws1, "game_over") == game_over
        assert _receive_until(ws2, "game_over") == game_over


def test_disconnect_and_rejoin_are_broadcast(
    client: TestClient, create_and_join: Callable[..., None]
) -> None:
    """Disconnect and rejoin are announced; the rejoiner is asked for a guess."""
    session_name = "rejoin"
    create_and_join(session_name, "alice", "bob")

    with client.websocket_connect(f"/ws/{session_name}/alice") as ws1:
        _receive(ws1)
        with client.websocket_connect(f"/ws/{session_name}/bob") as ws2:
            _receive(ws2)
            client.post("/start", json={"game_id": session_name})
            _receive(ws1)
            _receive(ws2)

        assert _receive(ws1) == {
            "type": "user_disconnected",
            "message": "bob disconnected. bob can try to re-join the game.",
            "user_name": "bob",
            "player_names": ["alice", "bob"],
        }

        _join(client, session_name, "bob")
        with client.websocket_connect(f"/ws/{session_name}/bob") as ws2:
            assert _receive(ws2)["type"] == "welcome"
            assert _receive(ws2) == {
                "type": "your_turn",
                "message": "Place the new Song in your Timeline!",
                "next_player": "bob",
                "song_list": [],
                "target_song_count": 2,
                "other_players": [
                    {"name": "alice", "song_list": [], "connected": True}
                ],
            }
            assert _receive(ws1) == {
                "type": "player_rejoined",
                "message": "bob re-joined the game! "
                "There are now 2 players: alice, bob.",
                "song_list": [],
                "user_name": "bob",
                "target_song_count": 2,
                "other_players": [
                    {"name": "alice", "song_list": [], "connected": True}
                ],
            }


@pytest.mark.parametrize("message_type", [["guess"], {"a": 1}, None, 3])
def test_non_string_message_type_is_unknown(
    client: TestClient,
    create_and_join: Callable[..., None],
    message_type: object,
) -> None:
    """A non-string message type is rejected as unknown."""
    session_name = "odd-type"
    create_and_join(session_name, "solo")

    with client.websocket_connect(f"/ws/{session_name}/solo") as ws:
        _receive(ws)
        ws.send_json({"type": message_type})
        assert _receive(ws) == {"type": "error", "message": "Unknown message type."}


def test_your_turn_carries_target_and_every_other_players_progress(
    client: TestClient, create_and_join: Callable[..., None]
) -> None:
    """your_turn tells each Player the target and how far the others are."""
    session_name = "your-turn-progress"
    create_and_join(session_name, "alice", "bob")

    with (
        client.websocket_connect(f"/ws/{session_name}/alice") as ws1,
        client.websocket_connect(f"/ws/{session_name}/bob") as ws2,
    ):
        _receive(ws1)
        _receive(ws2)
        client.post("/start", json={"game_id": session_name})

        alice_turn = _receive(ws1)
        assert alice_turn["target_song_count"] == 2
        assert alice_turn["other_players"] == [
            {"name": "bob", "song_list": [], "connected": True}
        ]
        assert _receive(ws2)["other_players"] == [
            {"name": "alice", "song_list": [], "connected": True}
        ]


def test_guess_result_carries_target_and_disconnected_players(
    client: TestClient, create_and_join: Callable[..., None]
) -> None:
    """guess_result names the target and shows a Disconnected Player as such."""
    session_name = "guess-result-progress"
    create_and_join(session_name, "alice", "bob", "carol")

    with (
        client.websocket_connect(f"/ws/{session_name}/alice") as alice,
        client.websocket_connect(f"/ws/{session_name}/carol") as carol,
    ):
        _receive(alice)
        _receive(carol)
        with client.websocket_connect(f"/ws/{session_name}/bob") as bob:
            _receive(bob)
            client.post("/start", json={"game_id": session_name})
            _receive(alice)
            _receive(carol)
            _receive(bob)
        assert _receive(alice)["type"] == "user_disconnected"

        alice.send_json({"type": "guess", "index": 0})
        result = _receive(alice)
        assert result["target_song_count"] == 2
        _receive_until(carol, "other_player_guess")
        assert result["other_players"] == [
            {"name": "bob", "song_list": [], "connected": False},
            {"name": "carol", "song_list": [], "connected": True},
        ]


def test_other_player_guess_carries_the_guessers_song_count(
    client: TestClient, create_and_join: Callable[..., None]
) -> None:
    """The others learn the guesser's Timeline length after correct and wrong Guesses."""
    session_name = "other-guess-progress"
    create_and_join(session_name, "alice", "bob")

    with (
        client.websocket_connect(f"/ws/{session_name}/alice") as ws1,
        client.websocket_connect(f"/ws/{session_name}/bob") as ws2,
    ):
        _receive(ws1)
        _receive(ws2)
        client.post("/start", json={"game_id": session_name})
        _receive(ws1)
        _receive(ws2)

        ws1.send_json({"type": "guess", "index": 0})
        _receive(ws1)
        correct = _receive(ws2)
        assert correct["result"] == "correct"
        assert correct["song_count"] == 1

        ws2.send_json({"type": "guess", "index": 0})
        _receive(ws2)
        _receive(ws1)
        _receive_until(ws1, "your_turn")
        _receive_until(ws2, "your_turn")

        ws1.send_json({"type": "guess", "index": 0})
        _receive(ws1)
        wrong = _receive(ws2)
        assert wrong["result"] == "wrong"
        assert wrong["song_count"] == 1
