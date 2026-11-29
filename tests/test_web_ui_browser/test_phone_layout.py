"""On a phone the game screen fits the viewport and only the Timeline scrolls."""

import json
from typing import Any

from playwright.sync_api import Locator, Page, WebSocketRoute, expect

from .fake_socket import host_a_game_with_a_fake_socket, send, your_turn

PHONE = {"width": 390, "height": 844}
MESSAGE_ARRIVAL_MS = 200
LANDED_SONG = {"title": "Landed Song", "artist": "Landed Artist", "release_year": 2024}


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


def timeline(page: Page) -> Locator:
    return page.locator("#songTimeline")


def scroll_the_timeline(page: Page, pixels: int) -> None:
    timeline(page).hover()
    page.mouse.wheel(0, pixels)


def drop_the_new_song_at(page: Page, timeline_y: float) -> None:
    box = timeline(page).bounding_box()
    assert box is not None
    y = timeline_y if timeline_y >= 0 else box["height"] + timeline_y
    page.locator("#new-song").drag_to(
        timeline(page), target_position={"x": box["width"] / 2, "y": y}
    )


def sent_guesses(socket: WebSocketRoute) -> list[int]:
    guesses: list[int] = []

    def record(message: str | bytes) -> None:
        data = json.loads(message)
        if data["type"] == "guess":
            guesses.append(data["index"])

    socket.on_message(record)
    return guesses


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



def test_the_new_song_stays_visible_at_the_newest_end_of_the_timeline(
    page: Page, base_url: str
) -> None:
    play_a_round_on_a_phone(page, base_url)

    scroll_the_timeline(page, 5000)

    expect(timeline(page).get_by_text("Song 15")).to_be_in_viewport()
    expect(page.locator("#new-song")).to_be_in_viewport()


def test_the_new_song_can_be_dropped_into_the_last_gap_of_a_long_timeline(
    page: Page, base_url: str
) -> None:
    socket = play_a_round_on_a_phone(page, base_url)
    guesses = sent_guesses(socket)
    scroll_the_timeline(page, 5000)

    drop_the_new_song_at(page, -5)

    expect(timeline(page).locator(".song-entry").last).to_have_id("new-song")
    page.wait_for_timeout(MESSAGE_ARRIVAL_MS)
    assert guesses == [15]


def test_the_new_song_can_be_dropped_into_the_first_gap_of_a_long_timeline(
    page: Page, base_url: str
) -> None:
    socket = play_a_round_on_a_phone(page, base_url)
    guesses = sent_guesses(socket)

    drop_the_new_song_at(page, 5)

    expect(timeline(page).locator(".song-entry").first).to_have_id("new-song")
    page.wait_for_timeout(MESSAGE_ARRIVAL_MS)
    assert guesses == [0]


def timeline_scroll_position(page: Page) -> int:
    return int(timeline(page).evaluate("el => el.scrollTop"))


def test_the_timeline_keeps_its_scroll_position_when_a_new_round_redraws_it(
    page: Page, base_url: str
) -> None:
    socket = play_a_round_on_a_phone(page, base_url)
    scroll_the_timeline(page, 400)
    expect(timeline(page).get_by_text("Song 1", exact=True)).not_to_be_in_viewport()
    scrolled = timeline_scroll_position(page)

    send(socket, your_turn(timeline_songs(15), target_song_count=20))
    page.wait_for_timeout(MESSAGE_ARRIVAL_MS)

    assert timeline_scroll_position(page) == scrolled


def guess_result(
    result: str, song_list: list[dict[str, Any]], index: int
) -> dict[str, Any]:
    return {
        "type": "guess_result",
        "result": result,
        "message": "Guess done.",
        "last_song": LANDED_SONG,
        "last_index": str(index),
        "song_list": song_list,
        "other_players": [],
        "game_over": False,
        "winner": "",
        "target_song_count": 20,
    }


def test_a_correct_guess_scrolls_the_timeline_to_where_the_song_landed(
    page: Page, base_url: str
) -> None:
    socket = play_a_round_on_a_phone(page, base_url)

    send(
        socket, guess_result("correct", [*timeline_songs(15), LANDED_SONG], index=15)
    )

    expect(timeline(page).get_by_text("Landed Song")).to_be_in_viewport()


def test_a_wrong_guess_scrolls_the_timeline_to_show_it(
    page: Page, base_url: str
) -> None:
    socket = play_a_round_on_a_phone(page, base_url)

    send(socket, guess_result("wrong", timeline_songs(15), index=15))

    expect(timeline(page).get_by_text("Landed Song")).to_be_in_viewport()


def top_of(locator: Locator) -> float:
    box = locator.bounding_box()
    assert box is not None
    return box["y"]


def race(page: Page) -> Locator:
    return page.get_by_role("list", name="Race")


def test_the_own_progress_line_sits_above_the_new_song_and_names_the_player(
    page: Page, base_url: str
) -> None:
    play_a_round_on_a_phone(page, base_url)

    progress_line = page.get_by_role("region", name="Progress")
    expect(progress_line).to_contain_text("alice")
    expect(progress_line).to_contain_text("Almost there!")
    assert top_of(page.get_by_role("progressbar")) < top_of(page.locator("#new-song"))


def test_the_race_sits_below_the_timeline_and_is_open_by_default(
    page: Page, base_url: str
) -> None:
    play_a_round_on_a_phone(page, base_url)

    expect(race(page)).to_be_visible()
    assert top_of(race(page)) > top_of(timeline(page))


def test_the_race_can_be_collapsed(page: Page, base_url: str) -> None:
    play_a_round_on_a_phone(page, base_url)

    page.get_by_text("Race", exact=True).click()

    expect(race(page)).to_be_hidden()
