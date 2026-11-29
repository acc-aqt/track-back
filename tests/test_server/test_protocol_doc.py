"""Tests that the WebSocket protocol document keeps up with the code."""

import re
from pathlib import Path
from typing import Any

import pytest

from track_back.server.messages import (
    MessageType,
    player_disconnected_message,
    player_joined_message,
)
from track_back.server.server import CLIENT_MESSAGE_HANDLERS

PROTOCOL_DOC = Path(__file__).parents[2] / "docs" / "websocket-protocol.md"


@pytest.mark.parametrize("message_type", list(MessageType))
def test_every_server_message_type_is_documented(message_type: MessageType) -> None:
    assert f"`{message_type}`" in PROTOCOL_DOC.read_text()


@pytest.mark.parametrize("message_type", list(CLIENT_MESSAGE_HANDLERS))
def test_every_client_message_type_is_documented(message_type: str) -> None:
    assert f"`{message_type}`" in PROTOCOL_DOC.read_text()


def _documented_fields(message_type: str) -> set[str]:
    section = PROTOCOL_DOC.read_text().split(f"### `{message_type}`\n", 1)[1]
    section = section.split("\n### ", 1)[0]
    return set(re.findall(r"^\| `(\w+)` \|", section, flags=re.MULTILINE))


@pytest.mark.parametrize(
    "message",
    [
        player_joined_message("bob", ["alice", "bob"]),
        player_disconnected_message("bob", ["alice", "bob"]),
    ],
    ids=lambda message: str(message["type"]),
)
def test_every_field_of_a_lobby_message_is_documented(message: dict[str, Any]) -> None:
    assert set(message) - {"type"} <= _documented_fields(message["type"])
