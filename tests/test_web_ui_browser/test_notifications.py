from playwright.sync_api import Page, expect

from .fake_socket import host_a_game_with_a_fake_socket, send


def open_notifications(page: Page) -> None:
    page.get_by_text("📬 Notifications", exact=True).click()


def test_notifications_stay_out_of_sight_until_the_first_message(
    page: Page, base_url: str
) -> None:
    page.goto(base_url)
    notifications = page.get_by_text("📬 Notifications", exact=True)
    expect(notifications).to_be_hidden()

    page.get_by_label("Username").fill("alice")
    page.get_by_role("button", name="Host a").click()

    expect(notifications).to_be_visible()
    expect(page.locator("#log")).to_contain_text("Joined game: Game-by-alice")


def test_closed_notifications_show_only_their_title(page: Page, base_url: str) -> None:
    host_a_game_with_a_fake_socket(page, base_url)

    expect(page.get_by_text("📬 Notifications", exact=True)).to_be_visible()
    expect(page.get_by_text("Connected to game session.")).to_be_hidden()
    expect(page.get_by_text("Joined game: Game-by-alice")).to_be_hidden()


def test_opening_notifications_shows_every_one(page: Page, base_url: str) -> None:
    host_a_game_with_a_fake_socket(page, base_url)

    open_notifications(page)

    expect(page.get_by_text("Joined game: Game-by-alice")).to_be_visible()
    expect(page.get_by_text("Connected to game session.")).to_be_visible()


def test_an_error_opens_the_notifications_to_show_itself(
    page: Page, base_url: str
) -> None:
    socket = host_a_game_with_a_fake_socket(page, base_url)

    send(socket, {"type": "error", "message": "Game not running."})

    expect(page.get_by_text("Game not running.")).to_be_visible()
    expect(page.get_by_text("Connected to game session.")).to_be_visible()


def test_closed_notifications_stay_closed_for_a_message_that_is_no_error(
    page: Page, base_url: str
) -> None:
    socket = host_a_game_with_a_fake_socket(page, base_url)

    send(
        socket,
        {
            "type": "user_disconnected",
            "user_name": "bob",
            "player_names": ["alice"],
            "message": "bob left.",
        },
    )

    expect(page.locator("#log")).to_contain_text("bob left.")
    expect(page.get_by_text("bob left.")).to_be_hidden()
