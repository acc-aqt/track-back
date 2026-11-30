"""Host a game whose WebSocket is a fake the test speaks the server's part on."""

import json
import re
from typing import Any

from playwright.sync_api import Page, WebSocketRoute, expect

SONG = {"title": "Song", "artist": "Artist", "release_year": 1999}


def host_a_game_with_fake_sockets(page: Page, base_url: str) -> list[WebSocketRoute]:
    """Host a game as alice; the list grows with every socket the page opens."""
    sockets: list[WebSocketRoute] = []

    def record(ws: WebSocketRoute) -> None:
        sockets.append(ws)

    page.route_web_socket(re.compile(r"/ws/"), record)
    page.goto(base_url)
    page.get_by_label("Username").fill("alice")
    page.get_by_role("button", name="Host a Game").click()
    expect(page.locator("#log")).to_contain_text("Connected to game session.")
    return sockets


def host_a_game_with_a_fake_socket(page: Page, base_url: str) -> WebSocketRoute:
    return host_a_game_with_fake_sockets(page, base_url)[0]


def send(socket: WebSocketRoute, message: dict[str, Any]) -> None:
    socket.send(json.dumps(message))


def other_players(song_counts: dict[str, int] | None) -> list[dict[str, Any]]:
    return [
        {"name": name, "song_list": [SONG] * count, "connected": True}
        for name, count in (song_counts or {}).items()
    ]


def your_turn(
    song_list: list[dict[str, Any]],
    target_song_count: int = 10,
    others: dict[str, int] | None = None,
) -> dict[str, Any]:
    """Ask alice to place the new Song; ``others`` maps names to song counts."""
    return {
        "type": "your_turn",
        "message": "Place the new Song in your Timeline!",
        "next_player": "alice",
        "song_list": song_list,
        "target_song_count": target_song_count,
        "other_players": other_players(others),
    }
