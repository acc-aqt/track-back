from track_back.game.game_logic import GameLogic
from track_back.game.player import Player
from track_back.music_service.mock import MockMusicService

SONGS = MockMusicService().playlist


def test_two_players_simulteneous_game() -> None:
    game = GameLogic(
        target_song_count=3,
        music_service=MockMusicService(),
    )
    assert game.running is False

    player1 = Player("player1")
    player2 = Player("player2")

    game.start_game(players=[player1, player2])
    assert game.is_game_over() is False
    assert len(player1.timeline) == 0
    assert len(player2.timeline) == 0

    # Player1: Send the first guess
    game.handle_guess(player1.name, 0, SONGS[0])
    assert len(player1.timeline) == 1
    assert len(player2.timeline) == 0
    assert game.is_game_over() is False

    # Player1: Make another guess --> already guessed this song
    game.handle_guess(player1.name, 1, SONGS[0])
    assert len(player1.timeline) == 1
    assert len(player2.timeline) == 0
    assert game.is_game_over() is False

    # Player2: Send his first guess
    game.handle_guess(player2.name, 0, SONGS[0])
    assert len(player1.timeline) == 1
    assert len(player2.timeline) == 1
    assert game.is_game_over() is False

    # new round

    # Player2: Make another, correct guess
    game.handle_guess(player2.name, 1, SONGS[1])
    assert len(player1.timeline) == 1
    assert len(player2.timeline) == 2
    assert game.is_game_over() is False

    # Player1: Make correct guess
    game.handle_guess(player1.name, 1, SONGS[1])
    assert len(player1.timeline) == 2
    assert len(player2.timeline) == 2
    assert game.is_game_over() is False
    assert game.winner is None

    # new round

    # Player1: Make wrong guess
    game.handle_guess(player1.name, 0, SONGS[2])
    assert len(player1.timeline) == 2
    assert len(player2.timeline) == 2
    assert game.is_game_over() is False
    assert game.winner is None

    # Player2: Make correct guess
    game.handle_guess(player2.name, 2, SONGS[2])
    assert len(player1.timeline) == 2
    assert len(player2.timeline) == 3
    assert game.is_game_over() is True
    assert game.winner == player2
