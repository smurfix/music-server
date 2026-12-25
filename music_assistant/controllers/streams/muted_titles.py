"""
Silence a radio station while it sends a stream title the user muted for it.

Some stations name what is not music (news, ads, a moderator) with a fixed title such as
"Unknown". A user can list such titles for a station; while the latest title the station
sent matches one of them, the audio of the station is replaced with silence, until the
station sends a title that does not match. An empty title changes nothing, unless the
user listed the empty title itself, as ``""`` or ``''``.

The title is read where the station put it into the audio, which is where the audio is
silenced: in the PCM that leaves the decoder, ahead of every buffer. The audio fades out
where the silence starts and fades in where it ends, so the cut does not click. Only titles that are
part of the audio (ICY and chained Ogg) are used; a title polled next to the audio (HLS)
is not tied to a position in it.
"""

from __future__ import annotations

import re
from fnmatch import translate
from functools import lru_cache
from typing import TYPE_CHECKING, Any, Final, cast

from music_assistant_models.enums import ContentType

if TYPE_CHECKING:
    from collections.abc import Iterable

    from music_assistant_models.media_items import AudioFormat
    from music_assistant_models.streamdetails import StreamDetails

# StreamDetails.data key with the key of the station the muted titles are stored under
STREAMDETAILS_MUTED_TITLES_STATION_KEY: Final[str] = "muted_titles_station"
# StreamDetails.data key that is True while the station sends a muted title
STREAMDETAILS_TITLE_MUTED_KEY: Final[str] = "title_muted"
# seconds the audio fades out where the silence starts and in where it ends, so the cut
# does not click
MUTE_FADE_SECONDS: Final[float] = 0.05
# the bytes of one sample of the PCM formats the fade reads
_SAMPLE_BYTES: Final[dict[ContentType, int]] = {
    ContentType.PCM_S16LE: 2,
    ContentType.PCM_S24LE: 3,
    ContentType.PCM_S32LE: 4,
    ContentType.PCM_F32LE: 4,
}
# the entries that stand for the empty title, as an ICY station sends it with StreamTitle=''
EMPTY_TITLE_PATTERN: Final[str] = '""'
_EMPTY_TITLE_PATTERNS: Final[frozenset[str]] = frozenset({EMPTY_TITLE_PATTERN, "''"})


@lru_cache(maxsize=256)
def _compile(pattern: str) -> re.Pattern[str]:
    """Return the regular expression for a shell-style pattern, ignoring case."""
    return re.compile(translate(pattern.strip().casefold()), re.DOTALL)


def is_empty_title_pattern(pattern: str) -> bool:
    """
    Return whether a pattern stands for the empty title: ``""`` or ``''``.

    :param pattern: A muted title as the user entered it.
    """
    return pattern.strip() in _EMPTY_TITLE_PATTERNS


def title_matches(patterns: Iterable[str], *titles: str | None) -> bool:
    """
    Return whether one of the titles matches one of the patterns.

    A pattern matches the whole title, ignoring case and the spaces around both; it may
    use the shell wildcards ``*``, ``?`` and ``[...]``. The pattern ``""`` (or ``''``)
    matches only the empty title, which no other pattern matches. A blank pattern
    matches nothing.

    :param patterns: The muted titles of the station.
    :param titles: The titles to check, such as the title as sent and as cleaned up.
    """
    folded = [title.strip().casefold() for title in titles if title and title.strip()]
    for pattern in patterns:
        if not pattern or not pattern.strip():
            continue
        if is_empty_title_pattern(pattern):
            if not folded:
                return True
            continue
        regex = _compile(pattern)
        if any(regex.fullmatch(title) for title in folded):
            return True
    return False


def station_key(streamdetails: StreamDetails) -> str | None:
    """
    Return the key the muted titles of the station of a stream are stored under.

    :param streamdetails: The stream details of a radio stream.
    """
    # a provider may keep its own object in data, such as a FileSystemItem of Local files
    if not isinstance(streamdetails.data, dict):
        return None
    key = streamdetails.data.get(STREAMDETAILS_MUTED_TITLES_STATION_KEY)
    return key if isinstance(key, str) else None


def set_title_muted(streamdetails: StreamDetails, muted: bool) -> bool:
    """
    Set whether the station of a stream sends a muted title now.

    :param streamdetails: The stream details of the radio stream.
    :param muted: Whether the latest title is a muted one.
    :returns: True when this changed the state.
    """
    if streamdetails.data is None:
        streamdetails.data = {}
    was_muted = bool(streamdetails.data.get(STREAMDETAILS_TITLE_MUTED_KEY))
    streamdetails.data[STREAMDETAILS_TITLE_MUTED_KEY] = muted
    return was_muted != muted


def is_title_muted(streamdetails: StreamDetails) -> bool:
    """
    Return whether the audio of a stream is silenced for a muted title now.

    :param streamdetails: The stream details of the stream.
    """
    data = streamdetails.data
    return isinstance(data, dict) and bool(data.get(STREAMDETAILS_TITLE_MUTED_KEY))


def normalize_patterns(patterns: Iterable[str]) -> list[str]:
    """
    Return the patterns stripped, without blank ones and duplicates, in their order.

    Both spellings of the empty title are stored as ``""``.

    :param patterns: The muted titles as the user entered them.
    """
    result: list[str] = []
    seen: set[str] = set()
    for pattern in patterns:
        if not isinstance(pattern, str) or not (stripped := pattern.strip()):
            continue
        if is_empty_title_pattern(stripped):
            stripped = EMPTY_TITLE_PATTERN
        if (folded := stripped.casefold()) in seen:
            continue
        seen.add(folded)
        result.append(stripped)
    return result


class TitleMute:
    """Silences the PCM of one stream while its station sends a muted title."""

    def __init__(self, streamdetails: StreamDetails, pcm_format: AudioFormat) -> None:
        """
        Initialize the mute of a stream, which starts with the audio playing.

        :param streamdetails: The stream details that tell whether a muted title plays.
        :param pcm_format: The PCM format of the chunks of the stream.
        """
        self._streamdetails = streamdetails
        self._pcm_format = pcm_format
        self._muted = False

    async def apply(self, chunk: bytes) -> bytes:
        """
        Return the next chunk of the stream, silenced while a muted title plays.

        :param chunk: The next chunk of PCM, as the decoder delivered it.
        """
        muted = is_title_muted(self._streamdetails)
        if muted != self._muted:
            self._muted = muted
            await load_numpy()
            return mute_transition(chunk, self._pcm_format, fade_in=not muted)
        # silence, in a signed PCM format, is all zero bytes
        return bytes(len(chunk)) if muted else chunk


def mute_transition(chunk: bytes, pcm_format: AudioFormat, fade_in: bool) -> bytes:
    """
    Return a chunk of PCM that starts or ends the silence of a muted title, with a fade.

    The fade takes the first MUTE_FADE_SECONDS of the chunk (or the whole chunk, when it
    is shorter). Fading out, the rest of the chunk is silence; fading in, it plays as it
    is. A PCM format the fade cannot read is cut without a fade. Needs numpy loaded,
    see load_numpy().

    :param chunk: The chunk where the silence starts or ends, in the given format.
    :param pcm_format: The PCM format of the chunk.
    :param fade_in: True where the silence ends, False where it starts.
    """
    sample_bytes = _SAMPLE_BYTES.get(pcm_format.content_type)
    if sample_bytes is None:
        return chunk if fade_in else bytes(len(chunk))
    frame_bytes = sample_bytes * pcm_format.channels
    frames = min(int(pcm_format.sample_rate * MUTE_FADE_SECONDS), len(chunk) // frame_bytes)
    head = chunk[: frames * frame_bytes]
    rest = chunk[len(head) :] if fade_in else bytes(len(chunk) - len(head))
    if not frames:
        return head + rest
    # numpy is imported here to keep it off the server startup path
    import numpy as np  # noqa: PLC0415

    # a raised cosine, which starts and ends without a kink
    ramp = 0.5 - 0.5 * np.cos(np.linspace(0.0, np.pi, frames, endpoint=False))
    if not fade_in:
        ramp = 1.0 - ramp
    return _scale(np, head, pcm_format.content_type, pcm_format.channels, ramp) + rest


async def load_numpy() -> None:
    """Import numpy off the event loop, ahead of the first mute_transition()."""
    import asyncio  # noqa: PLC0415
    import importlib  # noqa: PLC0415
    import sys  # noqa: PLC0415

    if "numpy" not in sys.modules:
        await asyncio.to_thread(importlib.import_module, "numpy")


def _scale(np: Any, pcm: bytes, content_type: ContentType, channels: int, ramp: Any) -> bytes:
    """Return PCM of whole frames with each frame scaled by its factor in ramp."""
    if content_type == ContentType.PCM_S24LE:
        packed = np.frombuffer(pcm, dtype=np.uint8).reshape(-1, 3).astype(np.int32)
        values = packed[:, 0] | (packed[:, 1] << 8) | (packed[:, 2] << 16)
        values = np.where(values & 0x800000, values - 0x1000000, values)
        scaled = np.rint(values.reshape(-1, channels) * ramp[:, None]).astype(np.int32)
        scaled = scaled.reshape(-1) & 0xFFFFFF
        out = np.stack([scaled & 0xFF, (scaled >> 8) & 0xFF, (scaled >> 16) & 0xFF], axis=1)
        return cast("bytes", out.astype(np.uint8).tobytes())
    dtype = {
        ContentType.PCM_S16LE: "<i2",
        ContentType.PCM_S32LE: "<i4",
        ContentType.PCM_F32LE: "<f4",
    }[content_type]
    values = np.frombuffer(pcm, dtype=dtype).reshape(-1, channels)
    scaled = values * ramp[:, None]
    if content_type != ContentType.PCM_F32LE:
        scaled = np.rint(scaled)
    return cast("bytes", scaled.astype(dtype).tobytes())
