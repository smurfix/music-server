"""Tests for silencing a radio station while it sends a stream title muted for it."""

from __future__ import annotations

import logging
from unittest.mock import MagicMock

import numpy as np
import pytest
from music_assistant_models.enums import ContentType, MediaType, StreamType
from music_assistant_models.media_items import AudioFormat
from music_assistant_models.streamdetails import StreamDetails

from music_assistant.controllers.streams.muted_titles import (
    MUTE_FADE_SECONDS,
    STREAMDETAILS_MUTED_TITLES_STATION_KEY,
    TitleMute,
    is_title_muted,
    mute_transition,
    normalize_patterns,
    set_title_muted,
    station_key,
    title_matches,
)
from music_assistant.controllers.streams.radio import RadioStreams
from music_assistant.providers.filesystem_local.helpers import FileSystemItem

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


def test_stream_with_provider_object_in_data_is_never_muted() -> None:
    """A local file keeps its FileSystemItem in data, which holds no muted title."""
    sd = StreamDetails(
        item_id="track.flac",
        provider="filesystem_local",
        audio_format=AudioFormat(content_type=ContentType.FLAC, channels=2),
        media_type=MediaType.TRACK,
        stream_type=StreamType.LOCAL_FILE,
        path="/music/track.flac",
        duration=180,
        data=FileSystemItem(
            filename="track.flac",
            relative_path="track.flac",
            absolute_path="/music/track.flac",
            is_dir=False,
        ),
    )

    assert not is_title_muted(sd)
    assert station_key(sd) is None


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


SAMPLE_RATE = 44100
FADE_FRAMES = int(SAMPLE_RATE * MUTE_FADE_SECONDS)
# numpy dtype of the formats with whole-byte samples numpy reads directly
_DTYPES = {
    ContentType.PCM_S16LE: "<i2",
    ContentType.PCM_S32LE: "<i4",
    ContentType.PCM_F32LE: "<f4",
}
_LEVELS = {
    ContentType.PCM_S16LE: 10000,
    ContentType.PCM_S24LE: 3_000_000,
    ContentType.PCM_S32LE: 500_000_000,
    ContentType.PCM_F32LE: 0.5,
}


def _pcm_format(content_type: ContentType) -> AudioFormat:
    bit_depth = 24 if content_type == ContentType.PCM_S24LE else 32
    if content_type == ContentType.PCM_S16LE:
        bit_depth = 16
    return AudioFormat(
        content_type=content_type, sample_rate=SAMPLE_RATE, bit_depth=bit_depth, channels=2
    )


def _encode(values: np.ndarray, content_type: ContentType) -> bytes:
    if content_type == ContentType.PCM_S24LE:
        ints = values.astype(np.int32) & 0xFFFFFF
        out = np.stack([ints & 0xFF, (ints >> 8) & 0xFF, (ints >> 16) & 0xFF], axis=1)
        return out.astype(np.uint8).tobytes()
    return values.astype(_DTYPES[content_type]).tobytes()


def _decode(pcm: bytes, content_type: ContentType) -> np.ndarray:
    if content_type == ContentType.PCM_S24LE:
        packed = np.frombuffer(pcm, dtype=np.uint8).reshape(-1, 3).astype(np.int32)
        values = packed[:, 0] | (packed[:, 1] << 8) | (packed[:, 2] << 16)
        return np.where(values & 0x800000, values - 0x1000000, values).astype(np.float64)
    return np.frombuffer(pcm, dtype=_DTYPES[content_type]).astype(np.float64)


def _second_of(content_type: ContentType) -> tuple[bytes, float]:
    """Return a second of stereo PCM that alternates around zero, and its level."""
    level = _LEVELS[content_type]
    signs = np.where(np.arange(SAMPLE_RATE * 2) // 2 % 2, -1.0, 1.0)
    return _encode(signs * level, content_type), level


@pytest.mark.parametrize("content_type", list(_LEVELS))
def test_fade_out_ends_in_silence(content_type: ContentType) -> None:
    """Fading out, the chunk falls smoothly from full level to silence and stays silent."""
    chunk, level = _second_of(content_type)

    faded = mute_transition(chunk, _pcm_format(content_type), fade_in=False)

    assert len(faded) == len(chunk)
    peaks = np.abs(_decode(faded, content_type)).reshape(-1, 2)[:, 0]
    assert peaks[0] == pytest.approx(level)
    assert peaks[FADE_FRAMES // 2] == pytest.approx(level / 2, rel=0.01)
    assert np.all(np.diff(peaks[:FADE_FRAMES]) <= level * 1e-6)
    assert not peaks[FADE_FRAMES:].any()


@pytest.mark.parametrize("content_type", list(_LEVELS))
def test_fade_in_starts_from_silence(content_type: ContentType) -> None:
    """Fading in, the chunk rises from silence and then plays as it was."""
    chunk, level = _second_of(content_type)
    frame_bytes = len(chunk) // SAMPLE_RATE

    faded = mute_transition(chunk, _pcm_format(content_type), fade_in=True)

    assert len(faded) == len(chunk)
    peaks = np.abs(_decode(faded, content_type)).reshape(-1, 2)[:, 0]
    assert peaks[0] == 0
    assert peaks[FADE_FRAMES // 2] == pytest.approx(level / 2, rel=0.01)
    assert faded[FADE_FRAMES * frame_bytes :] == chunk[FADE_FRAMES * frame_bytes :]


def test_fade_of_a_short_chunk_takes_the_whole_chunk() -> None:
    """A chunk shorter than the fade is faded over its whole length."""
    chunk, _level = _second_of(ContentType.PCM_S16LE)
    short = chunk[: 100 * 4]

    faded = mute_transition(short, _pcm_format(ContentType.PCM_S16LE), fade_in=False)

    assert len(faded) == len(short)
    assert _decode(faded, ContentType.PCM_S16LE)[0] == 10000


@pytest.mark.asyncio
async def test_title_mute_fades_only_where_the_state_changes() -> None:
    """Chunks play, fade out, stay silent, fade in and play, following the muted title."""
    chunk, _level = _second_of(ContentType.PCM_S16LE)
    pcm_format = _pcm_format(ContentType.PCM_S16LE)
    _radio_streams, sd = _radio([])
    mute = TitleMute(sd, pcm_format)

    played = await mute.apply(chunk)
    set_title_muted(sd, True)
    fading_out = await mute.apply(chunk)
    silent = await mute.apply(chunk)
    set_title_muted(sd, False)
    fading_in = await mute.apply(chunk)
    playing_again = await mute.apply(chunk)

    assert played == chunk
    assert fading_out == mute_transition(chunk, pcm_format, fade_in=False)
    assert silent == bytes(len(chunk))
    assert fading_in == mute_transition(chunk, pcm_format, fade_in=True)
    assert playing_again == chunk
