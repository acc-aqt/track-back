import json

from playwright.sync_api import Page, expect

from .fake_socket import SONG, host_a_game_with_fake_sockets

# The first reconnect waits 2 s; wait a little longer.
FIRST_RECONNECT_MS = 2500
MESSAGE_ARRIVAL_MS = 200
# The Timeline's Songs slide for 150 ms after the new Song leaves; until then a
# drop below them is ignored.
SONG_SLIDE_MS = 200


def test_coming_back_online_while_a_reconnect_waits_opens_one_socket(
    page: Page, base_url: str
) -> None:
    sockets = host_a_game_with_fake_sockets(page, base_url)
    sockets[0].close()
    expect(page.locator("#log")).to_contain_text("Attempting to reconnect")

    page.evaluate("window.dispatchEvent(new Event('online'))")
    page.wait_for_timeout(FIRST_RECONNECT_MS)

    assert len(sockets) == 2


def test_a_guess_made_while_disconnected_can_be_made_again(
    page: Page, base_url: str
) -> None:
    sockets = host_a_game_with_fake_sockets(page, base_url)
    sockets[0].send(json.dumps({"type": "your_turn", "song_list": [SONG]}))
    new_song_text = "Drag the song to the right place in the timeline."
    new_song = page.get_by_text(new_song_text)
    expect(new_song).to_be_visible()
    sockets[0].close()
    expect(page.locator("#log")).to_contain_text("Attempting to reconnect")

    new_song.drag_to(page.locator("#songTimeline"))

    expect(page.get_by_text("Not connected to the server")).to_be_visible()
    expect(new_song).to_be_visible()

    page.wait_for_timeout(FIRST_RECONNECT_MS)
    assert len(sockets) == 2
    messages: list[dict[str, object]] = []
    sockets[1].on_message(lambda message: messages.append(json.loads(message)))
    new_song.drag_to(page.locator("#songTimeline"))

    expect(page.locator("#songTimeline").get_by_text(new_song_text)).to_be_visible()
    page.wait_for_timeout(MESSAGE_ARRIVAL_MS)
    assert [m["type"] for m in messages if m["type"] == "guess"] == ["guess"]


def test_the_dropped_song_stays_in_place_until_the_guess_result_arrives(
    page: Page, base_url: str
) -> None:
    sockets = host_a_game_with_fake_sockets(page, base_url)
    sockets[0].send(json.dumps({"type": "your_turn", "song_list": [SONG]}))
    timeline = page.locator("#songTimeline")
    dropped_song = timeline.locator("#new-song")
    page.locator("#new-song").drag_to(timeline)

    page.wait_for_timeout(MESSAGE_ARRIVAL_MS)
    expect(timeline.locator(".song-entry")).to_have_count(2)
    expect(dropped_song).to_have_class("song-entry highlight")
    expect(dropped_song.locator("img.song-cover")).to_be_visible()
    expect(dropped_song).to_contain_text(
        "Drag the song to the right place in the timeline."
    )

    sockets[0].send(
        json.dumps(
            {
                "type": "guess_result",
                "result": "correct",
                "message": "Guess done.",
                "last_song": SONG,
                "last_index": "0",
                "song_list": [SONG, SONG],
                "other_players": [],
                "game_over": False,
                "winner": "",
                "target_song_count": 10,
            }
        )
    )
    expect(dropped_song).to_be_hidden()
    expect(timeline.get_by_text("Song", exact=True)).to_have_count(2)


def test_a_guess_the_server_answers_with_an_error_can_be_made_again(
    page: Page, base_url: str
) -> None:
    sockets = host_a_game_with_fake_sockets(page, base_url)
    messages: list[dict[str, object]] = []
    sockets[0].on_message(lambda message: messages.append(json.loads(message)))
    sockets[0].send(json.dumps({"type": "your_turn", "song_list": [SONG]}))
    timeline = page.locator("#songTimeline")
    page.locator("#new-song").drag_to(timeline)
    expect(timeline.locator("#new-song")).to_be_visible()

    sockets[0].send(json.dumps({"type": "error", "message": "Music Service failed."}))

    expect(page.locator("#newSongContainer #new-song")).to_be_visible()
    expect(timeline.locator("#new-song")).to_have_count(0)
    page.wait_for_timeout(SONG_SLIDE_MS)
    page.locator("#new-song").drag_to(timeline)
    expect(timeline.locator("#new-song")).to_be_visible()
    page.wait_for_timeout(MESSAGE_ARRIVAL_MS)
    assert [m["type"] for m in messages if m["type"] == "guess"] == ["guess", "guess"]


def test_an_error_after_the_game_is_over_does_not_bring_the_new_song_back(
    page: Page, base_url: str
) -> None:
    sockets = host_a_game_with_fake_sockets(page, base_url)
    sockets[0].send(json.dumps({"type": "your_turn", "song_list": [SONG]}))
    page.locator("#new-song").drag_to(page.locator("#songTimeline"))

    sockets[0].send(json.dumps({"type": "game_over", "winner": "bob"}))
    sockets[0].send(json.dumps({"type": "error", "message": "Game not running."}))

    expect(page.get_by_text("Game not running.")).to_be_visible()
    expect(page.locator("#newSongContainer #new-song")).to_have_count(0)
