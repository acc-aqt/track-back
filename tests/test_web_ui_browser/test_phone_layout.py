"""On a phone the game screen fits the viewport and only the Timeline scrolls."""

from typing import Any

from playwright.sync_api import Page, WebSocketRoute

from .fake_socket import host_a_game_with_a_fake_socket, send, your_turn

PHONE = {"width": 390, "height": 844}


def timeline_songs(count: int) -> list[dict[str, Any]]:
    return [
        {"title": f"Song {n}", "artist": f"Artist {n}", "release_year": 1960 + n}
        for n in range(1, count + 1)
    ]


def play_a_round_on_a_phone(page: Page, base_url: str) -> WebSocketRoute:
    page.set_viewport_size(PHONE)
    socket = host_a_game_with_a_fake_socket(page, base_url)
    send(socket, your_turn(timeline_songs(15), target_song_count=20, others={"bob": 3, "carol": 5}))
    page.locator("#new-song").wait_for()
    return socket


def page_scroll_room(page: Page) -> int:
    return int(
        page.evaluate(
            "document.documentElement.scrollHeight - document.documentElement.clientHeight"
        )
    )


def test_the_page_itself_does_not_scroll_during_a_round(
    page: Page, base_url: str
) -> None:
    play_a_round_on_a_phone(page, base_url)

    assert page_scroll_room(page) == 0

