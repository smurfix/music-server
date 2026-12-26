"""Tests for skipping the renderers the DLNA Receiver plugin publishes for our own players."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from music_assistant.providers.dlna.player import DLNAPlayer
from tests.common import MockProvider, use_player_registry

OWN_IP = "192.168.1.5"
OTHER_IP = "192.168.1.41"


@pytest.fixture(autouse=True)
def _host_addresses(monkeypatch: pytest.MonkeyPatch) -> None:
    """Give this host a fixed address."""
    monkeypatch.setattr(
        "music_assistant.providers.dlna.player.get_ip_addresses",
        AsyncMock(return_value=(OWN_IP,)),
    )


def _player(
    host: str, manufacturer: str = "Music Assistant", model: str = "DLNA Receiver"
) -> DLNAPlayer:
    """
    Return a player whose (connected) device is published on the given host.

    :param host: The host in the description url of the device.
    :param manufacturer: The manufacturer the device reports.
    :param model: The model the device reports.
    """
    device = MagicMock(manufacturer=manufacturer, model_name=model, has_play_media=True)
    device.name = "Music Assistant — Kitchen"
    return DLNAPlayer(
        MockProvider("dlna", instance_id="dlna_test"),  # type: ignore[arg-type]
        "uuid:dlna-player",
        f"http://{host}:8298/description.xml",
        device=device,
    )


@pytest.mark.parametrize(
    ("player", "own"),
    [
        (_player(OWN_IP), True),
        (_player("127.0.0.1"), True),
        (_player(OTHER_IP), False),
        (_player("other-server.local"), False),
        (_player(OWN_IP, manufacturer="Acme"), False),
        (_player(OWN_IP, model="Speaker"), False),
    ],
    ids=["own", "loopback", "other server", "host name", "other brand", "other model"],
)
async def test_only_receivers_of_this_host_are_recognised(player: DLNAPlayer, own: bool) -> None:
    """Another server's receivers and other renderers on this host stay players."""
    assert await player._is_own_dlna_receiver() is own


@pytest.mark.parametrize("stored", [True, False])
async def test_setup_ignores_an_own_receiver(stored: bool) -> None:
    """Setup attaches no own receiver, and removes the player an earlier version made of it."""
    player = _player(OWN_IP)
    record = {"player_id": "pl0123456789ab", "provider": "dlna_test"} if stored else None
    attach = AsyncMock()
    disconnect = AsyncMock()
    remove_protocol = AsyncMock()
    with (
        patch.object(player, "_device_connect", AsyncMock()),
        patch.object(player, "_device_disconnect", disconnect),
        patch.object(player.mass.config, "get_protocol_record", MagicMock(return_value=record)),
        patch.object(player.mass.players, "register", attach),
        patch.object(player.mass.players, "remove_protocol", remove_protocol),
    ):
        assert await player.setup() is False

    attach.assert_not_called()
    disconnect.assert_awaited_once()
    assert remove_protocol.await_count == int(stored)


async def test_setup_keeps_the_receiver_of_another_server() -> None:
    """A receiver on another host is attached like any renderer."""
    player = _player(OTHER_IP)
    registry = use_player_registry(player.mass)._protocols
    attach = AsyncMock(
        side_effect=lambda protocol: registry.update({protocol.protocol_id: protocol})
    )
    with (
        patch.object(player, "_device_connect", AsyncMock()),
        patch.object(player, "set_static_attributes", MagicMock()),
        patch.object(player.mass.players, "register", attach),
    ):
        assert await player.setup() is True

    attach.assert_awaited_once_with(player)
