import json
import re
from typing import Any

from playwright.sync_api import Page, WebSocketRoute, expect

OLD_SONG = {"title": "Old Song", "artist": "Old Artist", "release_year": 1975}
NEW_SONG = {"title": "New Song", "artist": "New Artist", "release_year": 2003}
WRONG_SONG = {"title": "Wrong Song", "artist": "Wrong Artist", "release_year": 1987}


def host_a_game_with_a_fake_socket(page: Page, base_url: str) -> WebSocketRoute:
    sockets: list[WebSocketRoute] = []

    def record(ws: WebSocketRoute) -> None:
        sockets.append(ws)

    page.route_web_socket(re.compile(r"/ws/"), record)
    page.goto(base_url)
    page.get_by_label("Username").fill("alice")
    page.get_by_role("button", name="Host a Game").click()
    expect(page.get_by_text("Connected to game session.")).to_be_visible()
    return sockets[0]


def send(socket: WebSocketRoute, message: dict[str, Any]) -> None:
    socket.send(json.dumps(message))


def your_turn(song_list: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "type": "your_turn",
        "message": "Place the new Song in your Timeline!",
        "next_player": "alice",
        "song_list": song_list,
        "target_song_count": 10,
        "other_players": [],
    }


def test_each_timeline_row_shows_its_release_year_in_a_badge(
    page: Page, base_url: str
) -> None:
    socket = host_a_game_with_a_fake_socket(page, base_url)

    send(socket, your_turn([OLD_SONG, NEW_SONG]))

    rows = page.locator("#songTimeline .song-entry")
    expect(rows.locator(".year-badge")).to_have_text(["1975", "2003"])
    expect(rows.first).not_to_contain_text("(1975)")
    expect(rows.first).to_contain_text("Old Song")
    expect(rows.first).to_contain_text("by Old Artist")


def test_the_new_song_shows_a_question_mark_badge(page: Page, base_url: str) -> None:
    socket = host_a_game_with_a_fake_socket(page, base_url)

    send(socket, your_turn([OLD_SONG]))

    expect(page.locator("#new-song .year-badge")).to_have_text("?")


def pseudo_content(page: Page, selector: str, pseudo: str) -> str:
    return str(
        page.eval_on_selector(
            selector, f"el => getComputedStyle(el, '{pseudo}').content"
        )
    )


def test_the_timeline_labels_its_oldest_and_newest_ends(
    page: Page, base_url: str
) -> None:
    socket = host_a_game_with_a_fake_socket(page, base_url)

    send(socket, your_turn([]))

    expect(page.locator("#songTimeline")).to_be_visible()
    assert pseudo_content(page, "#songTimeline", "::before") == '"⬆ Oldest"'
    assert pseudo_content(page, "#songTimeline", "::after") == '"⬇ Newest"'


def test_a_wrong_guess_row_shows_the_songs_real_release_year(
    page: Page, base_url: str
) -> None:
    socket = host_a_game_with_a_fake_socket(page, base_url)
    send(socket, your_turn([OLD_SONG, NEW_SONG]))

    send(
        socket,
        {
            "type": "guess_result",
            "result": "wrong",
            "message": "Guess done.",
            "last_song": WRONG_SONG,
            "last_index": "0",
            "song_list": [OLD_SONG, NEW_SONG],
            "other_players": [],
            "game_over": False,
            "winner": "",
            "target_song_count": 10,
        },
    )

    wrong_row = page.locator("#songTimeline .song-entry", has_text="Wrong Song")
    expect(wrong_row.locator(".year-badge")).to_have_text("1987")
