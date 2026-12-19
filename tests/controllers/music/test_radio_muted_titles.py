"""Tests for storing the stream titles muted per radio station."""

from __future__ import annotations

from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest
from music_assistant_models.errors import InvalidDataError

from music_assistant.constants import CONF_RADIO_MUTED_TITLES
from music_assistant.controllers.music.media.radio import RadioController


class _FakeConfig:
    """Config double that keeps top-level values."""

    def __init__(self) -> None:
        self.data: dict[str, Any] = {}

    def get(self, key: str, default: Any = None) -> Any:
        return self.data.get(key, default)

    def set(self, key: str, value: Any, immediate: bool = False) -> None:
        self.data[key] = value


def _controller(library_id: str | None) -> tuple[RadioController, _FakeConfig]:
    mass = MagicMock()
    config = _FakeConfig()
    mass.config = config
    controller = RadioController(mass)
    library_item = MagicMock(item_id=library_id) if library_id else None
    controller.get_library_item_by_prov_id = AsyncMock(  # type: ignore[method-assign]
        return_value=library_item
    )
    return controller, config


@pytest.mark.asyncio
async def test_titles_of_a_library_station_are_stored_under_its_library_uri() -> None:
    """Titles set through a provider item of a library station apply to the library station."""
    controller, config = _controller("7")

    stored = await controller.set_muted_titles("st1", "radiobrowser", [" Unknown ", "unknown"])

    assert stored == ["Unknown"]
    assert config.data[CONF_RADIO_MUTED_TITLES] == {"library://radio/7": ["Unknown"]}
    assert await controller.get_muted_titles("7", "library") == ["Unknown"]
    assert controller.get_muted_titles_by_key("library://radio/7") == ["Unknown"]


@pytest.mark.asyncio
async def test_titles_of_a_station_outside_the_library_use_its_provider_uri() -> None:
    """A station that is not in the library keeps its titles under its provider uri."""
    controller, config = _controller(None)

    await controller.set_muted_titles("st1", "radiobrowser", ["Unknown"])

    assert config.data[CONF_RADIO_MUTED_TITLES] == {"radiobrowser://radio/st1": ["Unknown"]}


@pytest.mark.asyncio
async def test_empty_list_removes_the_station() -> None:
    """Setting no titles removes the station from the stored titles."""
    controller, config = _controller("7")
    await controller.set_muted_titles("7", "library", ["Unknown"])

    await controller.set_muted_titles("7", "library", [])

    assert config.data[CONF_RADIO_MUTED_TITLES] == {}
    assert await controller.get_muted_titles("7", "library") == []


@pytest.mark.asyncio
async def test_titles_must_be_a_list() -> None:
    """A single string is refused rather than read as a list of characters."""
    controller, _config = _controller("7")

    with pytest.raises(InvalidDataError):
        await controller.set_muted_titles("7", "library", "Unknown")  # type: ignore[arg-type]
