"""On a phone the game screen fits the viewport and only the Timeline scrolls."""

import json
from typing import Any

from playwright.sync_api import Locator, Page, ViewportSize, WebSocketRoute, expect

from .fake_socket import host_a_game_with_a_fake_socket, send, your_turn

PHONE: ViewportSize = {"width": 390, "height": 844}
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
    send(
        socket,
        your_turn(
            timeline_songs(15), target_song_count=20, others={"bob": 3, "carol": 5}
        ),
    )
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


def timeline_scroll_position(page: Page) -> int:
    return int(timeline(page).evaluate("el => el.scrollTop"))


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


def top_of(locator: Locator) -> float:
    box = locator.bounding_box()
    assert box is not None
    return box["y"]


def race(page: Page) -> Locator:
    return page.get_by_role("list", name="Race")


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


def test_a_very_short_screen_falls_back_to_scrolling_the_page(
    page: Page, base_url: str
) -> None:
    play_a_round_on_a_phone(page, base_url)

    page.set_viewport_size({"width": 844, "height": 390})

    assert page_scroll_room(page) > 0
    timeline_box = timeline(page).bounding_box()
    assert timeline_box is not None
    assert timeline_box["height"] >= 200


def test_the_game_over_screen_keeps_the_layout_with_the_winner_banner(
    page: Page, base_url: str
) -> None:
    socket = play_a_round_on_a_phone(page, base_url)

    send(socket, {"type": "game_over", "winner": "alice", "message": "alice has won!"})

    winner_banner = page.get_by_text("You win!")
    expect(winner_banner).to_be_visible()
    expect(race(page)).to_be_visible()
    assert page_scroll_room(page) == 0
    assert top_of(winner_banner) < top_of(timeline(page))
    scroll_the_timeline(page, 5000)
    expect(timeline(page).get_by_text("Song 15")).to_be_in_viewport()


def test_a_rejoining_player_gets_the_same_layout_with_their_timeline(
    page: Page, base_url: str
) -> None:
    page.set_viewport_size(PHONE)
    socket = host_a_game_with_a_fake_socket(page, base_url)

    send(
        socket,
        {
            "type": "player_rejoined",
            "user_name": "alice",
            "song_list": timeline_songs(15),
            "message": "alice re-joined the game!",
            "target_song_count": 20,
            "other_players": [],
        },
    )

    expect(timeline(page).get_by_text("Song 1", exact=True)).to_be_in_viewport()
    expect(page.get_by_label("Username")).to_be_hidden()
    assert page_scroll_room(page) == 0


def test_the_new_song_stays_visible_at_the_newest_end_of_the_timeline(
    page: Page, base_url: str
) -> None:
    play_a_round_on_a_phone(page, base_url)

    scroll_the_timeline(page, 5000)

    expect(timeline(page).get_by_text("Song 15")).to_be_in_viewport()
    expect(page.locator("#new-song")).to_be_in_viewport()


def test_dragging_to_the_bottom_edge_scrolls_only_the_timeline(
    page: Page, base_url: str
) -> None:
    play_a_round_on_a_phone(page, base_url)
    song = page.locator("#new-song").bounding_box()
    box = timeline(page).bounding_box()
    assert song is not None
    assert box is not None

    page.mouse.move(song["x"] + song["width"] / 2, song["y"] + song["height"] / 2)
    page.mouse.down()
    bottom_edge = box["y"] + box["height"] - 10
    for _ in range(20):
        page.mouse.move(box["x"] + box["width"] / 2, bottom_edge)
        page.wait_for_timeout(50)

    assert timeline_scroll_position(page) > 0
    assert page_scroll_room(page) == 0
    page.mouse.up()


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


def test_a_correct_guess_scrolls_the_timeline_to_where_the_song_landed(
    page: Page, base_url: str
) -> None:
    socket = play_a_round_on_a_phone(page, base_url)

    send(socket, guess_result("correct", [*timeline_songs(15), LANDED_SONG], index=15))

    expect(timeline(page).get_by_text("Landed Song")).to_be_in_viewport()


def test_a_wrong_guess_scrolls_the_timeline_to_show_it(
    page: Page, base_url: str
) -> None:
    socket = play_a_round_on_a_phone(page, base_url)

    send(socket, guess_result("wrong", timeline_songs(15), index=15))

    expect(timeline(page).get_by_text("Landed Song")).to_be_in_viewport()


def test_the_own_progress_line_sits_above_the_new_song_and_names_the_player(
    page: Page, base_url: str
) -> None:
    play_a_round_on_a_phone(page, base_url)

    progress_line = page.get_by_role("region", name="Progress")
    expect(progress_line).to_contain_text("alice")
    assert top_of(page.get_by_role("progressbar")) < top_of(page.locator("#new-song"))


def test_the_progress_bar_on_a_phone_leaves_out_the_count_and_milestone_texts(
    page: Page, base_url: str
) -> None:
    play_a_round_on_a_phone(page, base_url)

    expect(page.get_by_text("Almost there!")).to_be_hidden()
    expect(page.get_by_text("15 / 20")).to_be_hidden()
    expect(page.get_by_role("progressbar")).to_have_attribute(
        "aria-valuetext", "15 of 20 Songs"
    )


def test_a_landscape_phone_also_leaves_out_the_progress_texts(
    page: Page, base_url: str
) -> None:
    play_a_round_on_a_phone(page, base_url)

    page.set_viewport_size({"width": 844, "height": 390})

    expect(page.get_by_text("Almost there!")).to_be_hidden()
    expect(page.get_by_text("15 / 20")).to_be_hidden()


def test_the_race_sits_below_the_timeline_and_is_open_by_default(
    page: Page, base_url: str
) -> None:
    play_a_round_on_a_phone(page, base_url)

    expect(race(page)).to_be_visible()
    assert top_of(race(page)) > top_of(timeline(page))


def test_a_race_of_many_players_scrolls_on_its_own_and_keeps_the_page_fitting(
    page: Page, base_url: str
) -> None:
    page.set_viewport_size(PHONE)
    socket = host_a_game_with_a_fake_socket(page, base_url)
    many_others = {f"player{n}": n for n in range(1, 12)}

    send(
        socket, your_turn(timeline_songs(15), target_song_count=20, others=many_others)
    )

    expect(race(page).get_by_role("listitem")).to_have_count(12)
    assert page_scroll_room(page) == 0
    race_box = race(page).bounding_box()
    assert race_box is not None
    assert race_box["height"] <= 5 * 28
    scroll_room = race(page).evaluate("el => el.scrollHeight - el.clientHeight")
    assert scroll_room > 0


def test_the_race_can_be_collapsed(page: Page, base_url: str) -> None:
    play_a_round_on_a_phone(page, base_url)

    page.get_by_text("Race", exact=True).click()

    expect(race(page)).to_be_hidden()


def wrong_guess_badge_top(page: Page) -> float:
    return float(
        page.locator(".wrong-guess").evaluate(
            "el => el.getBoundingClientRect().top"
            " + parseFloat(getComputedStyle(el, '::before').top)"
        )
    )


def oldest_label_bottom(page: Page) -> float:
    return float(
        timeline(page).evaluate(
            """el => {
                const label = getComputedStyle(el, '::before')
                return el.getBoundingClientRect().top + el.clientTop
                    + parseFloat(getComputedStyle(el).paddingTop)
                    + parseFloat(label.height) - el.scrollTop
            }"""
        )
    )


def timeline_inner_top(page: Page) -> float:
    return float(
        timeline(page).evaluate("el => el.getBoundingClientRect().top + el.clientTop")
    )


def test_a_wrong_guess_scrolled_up_to_shows_its_whole_badge(
    page: Page, base_url: str
) -> None:
    page.emulate_media(reduced_motion="reduce")
    socket = play_a_round_on_a_phone(page, base_url)
    scroll_the_timeline(page, 5000)
    expect(timeline(page).get_by_text("Song 15")).to_be_in_viewport()

    send(socket, guess_result("wrong", timeline_songs(15), index=3))

    expect(timeline(page).get_by_text("Landed Song")).to_be_in_viewport()
    assert wrong_guess_badge_top(page) >= timeline_inner_top(page)


def test_a_wrong_guess_in_the_first_gap_leaves_the_oldest_label_uncovered(
    page: Page, base_url: str
) -> None:
    page.emulate_media(reduced_motion="reduce")
    socket = play_a_round_on_a_phone(page, base_url)

    send(socket, guess_result("wrong", timeline_songs(15), index=0))

    expect(timeline(page).get_by_text("Landed Song")).to_be_in_viewport()
    assert wrong_guess_badge_top(page) >= oldest_label_bottom(page)


def test_a_guess_result_on_a_short_screen_scrolls_the_timeline_but_not_the_page(
    page: Page, base_url: str
) -> None:
    page.emulate_media(reduced_motion="reduce")
    socket = play_a_round_on_a_phone(page, base_url)
    page.set_viewport_size({"width": 844, "height": 300})
    assert page_scroll_room(page) > 0

    send(socket, guess_result("wrong", timeline_songs(15), index=15))

    expect(timeline(page).get_by_text("Landed Song")).to_be_visible()
    page.wait_for_timeout(MESSAGE_ARRIVAL_MS)
    assert timeline_scroll_position(page) > 0
    assert page.evaluate("window.scrollY") == 0


def test_an_error_during_a_round_opens_notifications_and_keeps_the_page_fitting(
    page: Page, base_url: str
) -> None:
    socket = play_a_round_on_a_phone(page, base_url)

    send(socket, {"type": "error", "message": "Game not running."})

    expect(page.get_by_text("Game not running.")).to_be_visible()
    assert page_scroll_room(page) == 0
