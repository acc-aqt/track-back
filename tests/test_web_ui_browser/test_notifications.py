from playwright.sync_api import Page, expect

from .fake_socket import host_a_game_with_a_fake_socket, send


def open_notifications(page: Page) -> None:
    page.get_by_text("📬 Notifications", exact=True).click()


def test_notifications_say_nothing_yet_until_the_first_message(
    page: Page, base_url: str
) -> None:
    page.goto(base_url)
    expect(page.get_by_text("No notifications yet")).to_be_visible()

    page.get_by_label("Username").fill("alice")
    page.get_by_role("button", name="Host a").click()

    expect(page.locator("#log")).to_contain_text("Joined game: Game-by-alice")
    expect(page.get_by_text("No notifications yet")).to_have_count(0)


def test_notifications_opened_before_the_first_message_stop_saying_nothing_yet(
    page: Page, base_url: str
) -> None:
    page.goto(base_url)
    open_notifications(page)

    page.get_by_label("Username").fill("alice")
    page.get_by_role("button", name="Host a").click()

    expect(page.get_by_text("Joined game: Game-by-alice")).to_be_visible()
    expect(page.get_by_text("No notifications yet")).to_have_count(0)


def test_notifications_start_collapsed_showing_only_the_newest(
    page: Page, base_url: str
) -> None:
    host_a_game_with_a_fake_socket(page, base_url)

    expect(page.get_by_text("Connected to game session.")).to_be_visible()
    expect(page.get_by_text("Joined game: Game-by-alice")).to_be_hidden()


def test_opening_notifications_shows_older_ones(page: Page, base_url: str) -> None:
    host_a_game_with_a_fake_socket(page, base_url)

    open_notifications(page)

    expect(page.get_by_text("Joined game: Game-by-alice")).to_be_visible()
    expect(page.get_by_text("Connected to game session.")).to_be_visible()


def test_an_error_shows_in_the_collapsed_notifications_without_opening_them(
    page: Page, base_url: str
) -> None:
    socket = host_a_game_with_a_fake_socket(page, base_url)

    send(socket, {"type": "error", "message": "Game not running."})

    expect(page.get_by_text("Game not running.")).to_be_visible()
    expect(page.get_by_text("Connected to game session.")).to_be_hidden()


def test_reclosed_notifications_show_only_the_newest(page: Page, base_url: str) -> None:
    socket = host_a_game_with_a_fake_socket(page, base_url)
    open_notifications(page)
    expect(page.get_by_text("Joined game: Game-by-alice")).to_be_visible()
    open_notifications(page)

    send(socket, {"type": "error", "message": "Game not running."})

    expect(page.get_by_text("Game not running.")).to_be_visible()
    expect(page.get_by_text("Connected to game session.")).to_be_hidden()
