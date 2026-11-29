import json
import re
from typing import Any

import pytest
from playwright.sync_api import Locator, Page, WebSocketRoute, expect

SONG = {"title": "Song", "artist": "Artist", "release_year": 1999}


def songs(count: int) -> list[dict[str, Any]]:
    return [SONG] * count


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


def progress_section(page: Page) -> Locator:
    return page.get_by_role("region", name="Progress")


def send(socket: WebSocketRoute, message: dict[str, Any]) -> None:
    socket.send(json.dumps(message))


def your_turn(
    own_count: int, target: int, others: dict[str, int] | None = None
) -> dict[str, Any]:
    return {
        "type": "your_turn",
        "message": "Place the new Song in your Timeline!",
        "next_player": "alice",
        "song_list": songs(own_count),
        "target_song_count": target,
        "other_players": [
            {"name": name, "song_list": songs(count), "connected": True}
            for name, count in (others or {}).items()
        ],
    }


def guess_result(
    result: str, own_count: int, target: int, others: dict[str, int] | None = None
) -> dict[str, Any]:
    won = result == "correct" and own_count >= target
    return {
        "type": "guess_result",
        "result": result,
        "message": "Guess done.",
        "last_song": SONG,
        "last_index": "0",
        "song_list": songs(own_count),
        "other_players": [
            {"name": name, "song_list": songs(count), "connected": True}
            for name, count in (others or {}).items()
        ],
        "game_over": won,
        "winner": "alice" if won else "",
        "target_song_count": target,
    }


def test_the_bar_shows_the_song_count_toward_the_target(
    page: Page, base_url: str
) -> None:
    socket = host_a_game_with_a_fake_socket(page, base_url)

    send(socket, your_turn(own_count=1, target=4))

    bar = page.get_by_role("progressbar")
    expect(page.get_by_text("1 / 4")).to_be_visible()
    expect(bar).to_have_attribute("aria-valuenow", "1")
    expect(bar).to_have_attribute("aria-valuemax", "4")
    expect(bar).to_have_attribute("aria-valuetext", "1 of 4 Songs")


def test_a_correct_guess_moves_the_bar_and_a_wrong_guess_keeps_it(
    page: Page, base_url: str
) -> None:
    socket = host_a_game_with_a_fake_socket(page, base_url)
    send(socket, your_turn(own_count=1, target=4))
    bar = page.get_by_role("progressbar")

    send(socket, guess_result("correct", own_count=2, target=4))
    expect(page.get_by_text("2 / 4")).to_be_visible()
    expect(bar).to_have_attribute("aria-valuenow", "2")

    send(socket, guess_result("wrong", own_count=2, target=4))
    expect(page.get_by_text("Guess was wrong")).to_be_visible()
    expect(page.get_by_text("2 / 4")).to_be_visible()
    expect(bar).to_have_attribute("aria-valuenow", "2")


@pytest.mark.parametrize(
    ("own_count", "target", "text"),
    [
        (1, 10, "Just getting started"),
        (5, 10, "Halfway!"),
        (8, 10, "Almost there!"),
        (9, 10, "One more song to win! 🔥"),
        (3, 4, "One more song to win! 🔥"),
        (0, 1, "One more song to win! 🔥"),
    ],
)
def test_a_milestone_text_shows_how_close_the_player_is(
    page: Page, base_url: str, own_count: int, target: int, text: str
) -> None:
    socket = host_a_game_with_a_fake_socket(page, base_url)

    send(socket, your_turn(own_count=own_count, target=target))

    expect(progress_section(page)).to_contain_text(text)


def race_rows(page: Page) -> Locator:
    return page.get_by_role("list", name="Race").get_by_role("listitem")


def race_row(page: Page, name: str) -> Locator:
    return race_rows(page).filter(has_text=name)


def expect_race_order(page: Page, *names: str) -> None:
    expect(race_rows(page)).to_have_text([re.compile(name) for name in names])


def test_the_race_lists_every_player_by_song_count_with_the_own_row_highlighted(
    page: Page, base_url: str
) -> None:
    socket = host_a_game_with_a_fake_socket(page, base_url)

    send(
        socket,
        your_turn(own_count=2, target=4, others={"carol": 0, "dave": 2, "bob": 3}),
    )

    expect_race_order(page, "bob", "alice", "dave", "carol")
    expect(race_row(page, "alice")).to_have_attribute("aria-current", "true")
    expect(race_row(page, "bob")).not_to_have_attribute("aria-current", "true")


def test_a_runner_moves_when_another_player_guesses_correctly(
    page: Page, base_url: str
) -> None:
    socket = host_a_game_with_a_fake_socket(page, base_url)
    send(socket, your_turn(own_count=2, target=4, others={"bob": 1}))
    expect_race_order(page, "alice", "bob")

    send(
        socket,
        {
            "type": "other_player_guess",
            "player": "bob",
            "result": "correct",
            "message": "bob made a guess. Guess was correct.",
            "song_count": 3,
        },
    )

    expect_race_order(page, "bob", "alice")


def test_the_race_stays_live_while_a_wrong_guess_is_shown(
    page: Page, base_url: str
) -> None:
    socket = host_a_game_with_a_fake_socket(page, base_url)
    send(socket, your_turn(own_count=2, target=4, others={"bob": 1}))
    send(socket, guess_result("wrong", own_count=2, target=4, others={"bob": 1}))
    expect(page.get_by_text("Guess was wrong")).to_be_visible()

    send(socket, your_turn(own_count=2, target=4, others={"bob": 3}))

    expect(race_rows(page)).to_have_text(
        [re.compile("bob"), re.compile("alice")], timeout=1000
    )


def test_a_disconnected_player_sleeps_until_they_rejoin(
    page: Page, base_url: str
) -> None:
    socket = host_a_game_with_a_fake_socket(page, base_url)
    send(socket, your_turn(own_count=2, target=4, others={"bob": 1}))

    send(
        socket,
        {
            "type": "user_disconnected",
            "user_name": "bob",
            "message": "bob disconnected. bob can try to re-join the game.",
            "player_names": ["alice", "bob"],
        },
    )
    expect(race_row(page, "bob")).to_contain_text("💤")

    send(
        socket,
        {
            "type": "player_rejoined",
            "user_name": "bob",
            "song_list": songs(1),
            "message": "bob re-joined the game! There are now 2 players: alice, bob.",
            "target_song_count": 4,
            "other_players": [
                {"name": "alice", "song_list": songs(2), "connected": True}
            ],
        },
    )
    expect(page.get_by_text("bob re-joined the game!")).to_be_visible()
    expect(race_row(page, "bob")).not_to_contain_text("💤")


def test_a_rejoining_player_gets_their_bar_and_the_race_back(
    page: Page, base_url: str
) -> None:
    socket = host_a_game_with_a_fake_socket(page, base_url)

    send(
        socket,
        {
            "type": "player_rejoined",
            "user_name": "alice",
            "song_list": songs(2),
            "message": "alice re-joined the game! There are now 3 players.",
            "target_song_count": 5,
            "other_players": [
                {"name": "bob", "song_list": songs(3), "connected": True},
                {"name": "carol", "song_list": songs(1), "connected": False},
            ],
        },
    )

    expect(page.get_by_role("progressbar")).to_have_attribute(
        "aria-valuetext", "2 of 5 Songs"
    )
    expect_race_order(page, "bob", "alice", "carol")
    expect(race_row(page, "carol")).to_contain_text("💤")


def test_the_winner_crosses_the_finish_with_a_trophy(page: Page, base_url: str) -> None:
    socket = host_a_game_with_a_fake_socket(page, base_url)
    send(socket, your_turn(own_count=2, target=4, others={"bob": 3}))

    send(
        socket,
        {
            "type": "other_player_guess",
            "player": "bob",
            "result": "correct",
            "message": "bob made a guess. Guess was correct.",
            "song_count": 4,
        },
    )
    send(socket, {"type": "game_over", "winner": "bob", "message": "bob has won!"})

    expect(page.get_by_text("bob won the game.")).to_be_visible()
    expect(race_row(page, "bob")).to_contain_text("🏆")
    expect(race_row(page, "alice")).not_to_contain_text("🏆")


def test_the_own_winning_guess_fills_the_bar_and_shows_the_trophy(
    page: Page, base_url: str
) -> None:
    socket = host_a_game_with_a_fake_socket(page, base_url)
    send(socket, your_turn(own_count=3, target=4, others={"bob": 1}))

    send(socket, guess_result("correct", own_count=4, target=4, others={"bob": 1}))

    expect(page.get_by_role("progressbar")).to_have_attribute("aria-valuenow", "4")
    expect(race_row(page, "alice")).to_contain_text("🏆")


def test_the_progress_does_not_pulse_when_reduced_motion_is_requested(
    page: Page, base_url: str
) -> None:
    page.emulate_media(reduced_motion="reduce")
    socket = host_a_game_with_a_fake_socket(page, base_url)

    send(socket, your_turn(own_count=3, target=4))

    expect(progress_section(page)).to_contain_text("One more song to win!")
    expect(page.get_by_role("progressbar")).to_have_css("animation-name", "none")


def test_the_progress_fits_a_narrow_phone_screen(page: Page, base_url: str) -> None:
    page.set_viewport_size({"width": 320, "height": 640})
    socket = host_a_game_with_a_fake_socket(page, base_url)

    send(
        socket,
        your_turn(
            own_count=7,
            target=10,
            others={"a-very-long-username-indeed": 10, "bob": 0},
        ),
    )

    expect(race_rows(page)).to_have_count(3)
    page_width = page.evaluate("document.documentElement.scrollWidth")
    assert page_width <= 320
