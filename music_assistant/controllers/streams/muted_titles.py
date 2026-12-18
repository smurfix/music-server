"""
Silence a radio station while it sends a stream title the user muted for it.

Some stations name what is not music (news, ads, a moderator) with a fixed title such as
"Unknown". A user can list such titles for a station; while the latest title the station
sent matches one of them, the audio of the station is replaced with silence, until the
station sends a title that does not match. An empty title changes nothing, unless the
user listed the empty title itself, as ``""`` or ``''``.

The title is read where the station put it into the audio, which is where the audio is
silenced: in the PCM that leaves the decoder, ahead of every buffer. Only titles that are
part of the audio (ICY and chained Ogg) are used; a title polled next to the audio (HLS)
is not tied to a position in it.
"""

from __future__ import annotations

import re
from fnmatch import translate
from functools import lru_cache
from typing import TYPE_CHECKING, Final

if TYPE_CHECKING:
    from collections.abc import Iterable

    from music_assistant_models.streamdetails import StreamDetails

# StreamDetails.data key with the key of the station the muted titles are stored under
STREAMDETAILS_MUTED_TITLES_STATION_KEY: Final[str] = "muted_titles_station"
# StreamDetails.data key that is True while the station sends a muted title
STREAMDETAILS_TITLE_MUTED_KEY: Final[str] = "title_muted"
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
    if not streamdetails.data:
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
    return bool(streamdetails.data and streamdetails.data.get(STREAMDETAILS_TITLE_MUTED_KEY))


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
