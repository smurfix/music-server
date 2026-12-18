"""Tests for silencing a radio station while it sends a stream title muted for it."""

from __future__ import annotations

import logging
from unittest.mock import MagicMock

import pytest
from music_assistant_models.enums import ContentType, MediaType, StreamType
from music_assistant_models.media_items import AudioFormat
from music_assistant_models.streamdetails import StreamDetails

from music_assistant.controllers.streams.muted_titles import (
    STREAMDETAILS_MUTED_TITLES_STATION_KEY,
    is_title_muted,
    normalize_patterns,
    title_matches,
)
from music_assistant.controllers.streams.radio import RadioStreams

STATION = "library://radio/1"


@pytest.mark.parametrize(
    ("patterns", "title", "expected"),
    [
        (["Unknown"], "Unknown", True),
        (["unknown"], "  UNKNOWN ", True),
        (["Unknown"], "Unknown Artist - Song", False),
        (["*Werbung*"], "Jetzt: Werbung", True),
        (["News ??:00"], "News 14:00", True),
        ([""], "Unknown", False),
        ([], "Unknown", False),
        (["Unknown"], "", False),
        (['""'], "", True),
        (["''"], "  ", True),
        (['""'], "Unknown", False),
        (["*"], "", False),
        (['""'], '""', False),
    ],
)
def test_title_matches(patterns: list[str], title: str, expected: bool) -> None:
    """A pattern matches the whole title, ignoring case, with shell wildcards."""
    assert title_matches(patterns, title) is expected


def test_normalize_patterns() -> None:
    """Stored patterns are stripped, without empty ones and case-insensitive duplicates."""
    assert normalize_patterns([" Unknown ", "", "unknown", "News", "  "]) == ["Unknown", "News"]
    assert normalize_patterns(["''", ' "" ']) == ['""']


def _radio(patterns: list[str]) -> tuple[RadioStreams, StreamDetails]:
    mass = MagicMock()
    mass.metadata.normalize_radio_artist_name.side_effect = lambda artist: artist
    mass.metadata.get_radio_stream_station_image.return_value = None
    mass.music.radio.get_muted_titles_by_key.side_effect = lambda key: (
        patterns if key == STATION else []
    )
    sd = StreamDetails(
        item_id="radio1",
        provider="test",
        audio_format=AudioFormat(content_type=ContentType.MP3, channels=2),
        media_type=MediaType.RADIO,
        stream_type=StreamType.ICY,
        path="http://example.invalid/stream",
        duration=0,
        queue_id="queue1",
        data={STREAMDETAILS_MUTED_TITLES_STATION_KEY: STATION},
    )
    return RadioStreams(mass, logging.getLogger(__name__)), sd


def _icy(radio: RadioStreams, sd: StreamDetails, title: str) -> None:
    radio._parse_icy_metadata(f"StreamTitle='{title}';".encode(), sd)


def test_icy_title_mutes_until_a_different_title() -> None:
    """A muted ICY title silences the station until a title that is not muted arrives."""
    radio, sd = _radio(["Unknown"])

    _icy(radio, sd, "Daft Punk - One More Time")
    assert not is_title_muted(sd)
    _icy(radio, sd, "Unknown")
    assert is_title_muted(sd)
    # the title repeats in every metadata block, and an empty title changes nothing
    _icy(radio, sd, "Unknown")
    _icy(radio, sd, "")
    assert is_title_muted(sd)
    _icy(radio, sd, "Queen - Bohemian Rhapsody")
    assert not is_title_muted(sd)


def test_icy_title_of_another_station_is_not_muted() -> None:
    """Muted titles apply only to the station they were set for."""
    radio, sd = _radio(["Unknown"])
    assert sd.data is not None
    sd.data[STREAMDETAILS_MUTED_TITLES_STATION_KEY] = "library://radio/2"

    _icy(radio, sd, "Unknown")

    assert not is_title_muted(sd)


def test_stream_without_station_key_is_never_muted() -> None:
    """A stream that does not know its station (no queue) is not muted."""
    radio, sd = _radio(["Unknown"])
    sd.data = None

    _icy(radio, sd, "Unknown")

    assert not is_title_muted(sd)


def test_inband_ogg_title_mutes() -> None:
    """A muted title in a chained Ogg stream silences the station as well."""
    radio, sd = _radio(["Unknown"])

    radio.handle_inband_metadata(sd, {"title": "Unknown"})
    assert is_title_muted(sd)
    radio.handle_inband_metadata(sd, {"title": "One More Time", "artist": "Daft Punk"})
    assert not is_title_muted(sd)


def test_muted_title_matches_the_title_as_sent() -> None:
    """A title the cleanup would drop or rewrite still matches as the station sent it."""
    radio, sd = _radio(["*advert*"])

    _icy(radio, sd, "Advert: Buy Stuff")

    assert is_title_muted(sd)


def test_empty_icy_title_mutes_when_listed() -> None:
    """With the empty title listed, StreamTitle='' mutes until a title arrives."""
    radio, sd = _radio(['""'])

    _icy(radio, sd, "Daft Punk - One More Time")
    assert not is_title_muted(sd)
    _icy(radio, sd, "")
    assert is_title_muted(sd)
    _icy(radio, sd, "Queen - Bohemian Rhapsody")
    assert not is_title_muted(sd)


def test_listed_empty_title_keeps_the_silence_of_a_muted_title() -> None:
    """With the empty title listed too, an empty title after a muted one stays silent."""
    radio, sd = _radio(["Unknown", '""'])

    _icy(radio, sd, "Unknown")
    _icy(radio, sd, "")
    assert is_title_muted(sd)


def test_icy_block_without_stream_title_is_no_empty_title() -> None:
    """A metadata block that carries no StreamTitle field is not an empty title."""
    radio, sd = _radio(['""'])

    radio._parse_icy_metadata(b"StreamUrl='http://example.invalid/';", sd)

    assert not is_title_muted(sd)
