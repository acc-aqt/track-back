"""Each Player shows up as the same animal and colour everywhere on the page.

The expected animals and colours are the ones these Usernames have had on the
race track since it was added: alice 🐸, bob 🐼 (orange), carol 🐼 (yellow), dave 🦄.
"""

import re
from typing import Any

from playwright.sync_api import Locator, Page, expect

from .fake_socket import SONG, host_a_game_with_a_fake_socket, send, your_turn

BOB_ORANGE = "rgb(255, 159, 28)"
CAROL_YELLOW = "rgb(255, 210, 63)"
TINT_TOLERANCE = 0.02


def notification(page: Page, text: str) -> Locator:
    return page.locator("#log").get_by_text(text)


def player_joined(name: str, player_names: list[str]) -> dict[str, Any]:
    return {
        "type": "player_joined",
        "message": f"{name} joined the game! There are now "
        f"{len(player_names)} players: {', '.join(player_names)}.",
        "user_name": name,
        "player_names": player_names,
    }


def user_disconnected(name: str, player_names: list[str]) -> dict[str, Any]:
    return {
        "type": "user_disconnected",
        "message": f"{name} disconnected. {name} can try to re-join the game.",
        "user_name": name,
        "player_names": player_names,
    }


def srgb_channels(css_color: str) -> list[float]:
    """Return the red, green and blue of an ``rgb()`` or ``color(srgb)`` value, 0 to 1."""
    numbers = [float(n) for n in re.findall(r"[\d.]+", css_color)]
    if css_color.startswith("rgb"):
        return [n / 255 for n in numbers[:3]]
    return numbers[:3]


def is_tint_of(tint: str, colour: str) -> bool:
    """Return True if ``tint`` is ``colour`` mixed with some, not all, white."""
    tint_channels, colour_channels = srgb_channels(tint), srgb_channels(colour)
    whiteness = [
        (t - c) / (1 - c)
        for t, c in zip(tint_channels, colour_channels, strict=True)
        if c < 1
    ]
    return (
        TINT_TOLERANCE < whiteness[0] < 1 - TINT_TOLERANCE
        and max(whiteness) - min(whiteness) < TINT_TOLERANCE
    )


def test_notifications_about_a_player_start_with_their_animal(
    page: Page, base_url: str
) -> None:
    socket = host_a_game_with_a_fake_socket(page, base_url)

    send(socket, player_joined("bob", ["alice", "bob"]))
    send(socket, player_joined("dave", ["alice", "bob", "dave"]))
    send(socket, your_turn([SONG], 4, others={"bob": 1, "dave": 1}))
    send(
        socket,
        {
            "type": "other_player_guess",
            "player": "bob",
            "result": "correct",
            "message": "bob made a guess. Guess was correct.",
            "song_count": 2,
        },
    )
    send(socket, user_disconnected("dave", ["alice", "bob", "dave"]))
    send(
        socket,
        {
            "type": "player_rejoined",
            "user_name": "dave",
            "song_list": [SONG],
            "message": "dave re-joined the game! There are now 3 players: "
            "alice, bob, dave.",
            "target_song_count": 4,
            "other_players": [],
        },
    )
    send(socket, {"type": "game_over", "winner": "bob", "message": "bob has won!"})

    expect(notification(page, "bob joined the game!")).to_have_text(
        re.compile(r"^🐼 👋🏻 bob joined the game!")
    )
    expect(notification(page, "bob made a guess.")).to_have_text(
        re.compile(r"^🐼 bob made a guess\.")
    )
    expect(notification(page, "dave disconnected.")).to_have_text(
        re.compile(r"^🦄 💤 dave disconnected\.")
    )
    expect(notification(page, "dave re-joined the game!")).to_have_text(
        re.compile(r"^🦄 👋🏻 dave re-joined the game!")
    )
    expect(notification(page, "Winner: bob")).to_have_text(re.compile(r"^🐼 🏁"))


def test_a_player_has_the_same_animal_and_colour_on_the_race_track_and_in_notifications(
    page: Page, base_url: str
) -> None:
    socket = host_a_game_with_a_fake_socket(page, base_url)
    send(socket, your_turn([SONG], 4, others={"bob": 1, "carol": 1}))

    for name in ["bob", "carol"]:
        send(
            socket,
            {
                "type": "other_player_guess",
                "player": name,
                "result": "wrong",
                "message": f"{name} made a guess. Guess was wrong.",
                "song_count": 1,
            },
        )

    page.get_by_text("📬 Notifications", exact=True).click()
    race = page.get_by_role("list", name="Race")
    for name, colour in [("bob", BOB_ORANGE), ("carol", CAROL_YELLOW)]:
        runner = race.get_by_role("listitem").filter(has_text=name).get_by_text("🐼")
        chip = notification(page, f"{name} made a guess.").get_by_text("🐼")
        expect(runner).to_have_css("background-color", colour)
        expect(chip).to_be_visible()
        chip_background = chip.evaluate("el => getComputedStyle(el).backgroundColor")
        assert is_tint_of(chip_background, colour), chip_background
        expect(chip).to_have_attribute("aria-hidden", "true")


def test_own_notifications_have_no_animal(page: Page, base_url: str) -> None:
    socket = host_a_game_with_a_fake_socket(page, base_url)

    send(socket, {"type": "welcome", "message": "Welcome alice, you're connected."})
    send(socket, {"type": "error", "message": "Game not running."})
    send(socket, {"type": "game_over", "winner": "alice", "message": "alice has won!"})

    expect(notification(page, "Winner: alice")).to_have_text(re.compile(r"^🏁"))
    expect(notification(page, "Welcome alice")).to_have_text(
        re.compile(r"^👋🏻 Welcome alice")
    )
    expect(notification(page, "Game not running.")).to_have_text(
        re.compile(r"^🚨 Error")
    )


def test_the_start_button_shows_the_animals_of_the_players_in_the_lobby(
    page: Page, base_url: str
) -> None:
    socket = host_a_game_with_a_fake_socket(page, base_url)
    start = page.get_by_role("button", name="Start!")
    expect(start).to_have_text(re.compile(r"Start!\s*🐸\s*$"))

    send(socket, player_joined("bob", ["alice", "bob"]))
    send(socket, player_joined("dave", ["alice", "bob", "dave"]))
    expect(start).to_have_text(re.compile(r"Start!\s*🐸🐼🦄\s*$"))

    send(socket, user_disconnected("bob", ["alice", "dave"]))
    expect(start).to_have_text(re.compile(r"Start!\s*🐸🦄\s*$"))


def test_no_rock_star_emoji_stands_for_a_player(page: Page, base_url: str) -> None:
    socket = host_a_game_with_a_fake_socket(page, base_url)
    send(socket, your_turn([SONG], 4, others={"bob": 1}))
    send(
        socket,
        {
            "type": "other_player_guess",
            "player": "bob",
            "result": "correct",
            "message": "bob made a guess. Guess was correct.",
            "song_count": 2,
        },
    )
    send(socket, {"type": "game_over", "winner": "alice", "message": "alice has won!"})
    expect(page.get_by_text("You win!")).to_be_visible()

    assert "‍🎤" not in page.content()
    expect(page.get_by_text("📬 Notifications", exact=True)).to_be_visible()
