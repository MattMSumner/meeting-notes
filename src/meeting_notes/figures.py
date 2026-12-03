"""Finds the numbers in a summary that nobody said in the meeting.

The summary model sometimes works out a number (the rest of a total, say) and states it as
if someone said it. Every number in the summary is looked for in what was said, whether it
was written in digits ("$120,000", "120k") or, as speech recognition often does, in words
("a hundred and twenty thousand")."""

import re
from collections.abc import Iterator
from dataclasses import dataclass
from decimal import Decimal

from meeting_notes.summary import Summary

_TOKEN = re.compile(r"\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?|[a-z]+", re.IGNORECASE)
# The transcript's line labels and timestamps, which nobody said.
_SPEAKER = re.compile(r"(?m)^\[\d+:\d\d:\d\d\][ \t]+[^:\n]+:[ \t]*")
_TIMESTAMP = re.compile(r"\[\d+:\d\d:\d\d\]")
_RANGE = re.compile(r"[ \t]*(?:to|[-–—])[ \t]*", re.IGNORECASE)

_UNITS = {
    word: value
    for value, word in enumerate(
        "zero one two three four five six seven eight nine ten eleven twelve thirteen "
        "fourteen fifteen sixteen seventeen eighteen nineteen".split()
    )
}
_DIGITS = {word: str(value) for word, value in _UNITS.items() if value < 10}
_TENS = {
    word: 10 * value
    for value, word in enumerate(
        "twenty thirty forty fifty sixty seventy eighty ninety".split(), start=2
    )
}
_SCALES = {"thousand": 1e3, "million": 1e6, "billion": 1e9}
# After digits: "120k", "1.5M", "80 thousand".
_SUFFIXES = {"k": 1e3, "m": 1e6, "bn": 1e9, **_SCALES}
_NUMBER_WORDS = {*_UNITS, *_TENS, "hundred", *_SCALES}

# Smaller numbers are mostly counts ("two options", "one more thing"), which are rarely
# what goes wrong and often aren't said in so many words.
SMALLEST_CHECKED = 10


@dataclass(frozen=True)
class _Number:
    start: int
    end: int
    value: float
    scaled: bool = False
    range_scale: float = 1


def _numbers(text: str) -> Iterator[_Number]:
    tokens = list(_TOKEN.finditer(text))
    words = [token[0].lower() for token in tokens]

    def joined(i: int) -> bool:
        """Token i follows the one before with only a space or hyphen between."""
        return i > 0 and text[tokens[i - 1].end() : tokens[i].start()].strip(" -") == ""

    def spaced(i: int) -> bool:
        gap = text[tokens[i - 1].end() : tokens[i].start()] if i > 0 else ""
        return bool(gap) and gap.strip(" \t") == ""

    def spoken_decimal(start: int, value: int, j: int) -> tuple[_Number, int] | None:
        if j >= len(tokens) or words[j] != "point" or not spaced(j):
            return None
        j += 1
        fraction = ""
        while j < len(tokens) and words[j] in _DIGITS and spaced(j):
            fraction += _DIGITS[words[j]]
            j += 1
        # Do not accept a valid prefix of a malformed or mixed fractional phrase.
        if not fraction or (
            j < len(tokens)
            and (spaced(j) or tokens[j - 1].end() == tokens[j].start())
            and (words[j] in (*_UNITS, *_TENS, "hundred", "point", "oh") or words[j][0].isdigit())
        ):
            return None
        scale = 1.0
        if j < len(tokens) and words[j] in _SUFFIXES and spaced(j):
            scale = _SUFFIXES[words[j]]
            j += 1
        amount = float(Decimal(f"{value}.{fraction}") * Decimal(scale))
        return _Number(start, tokens[j - 1].end(), amount, scale != 1, scale), j

    i = 0
    while i < len(tokens):
        start = tokens[i].start() - (text[tokens[i].start() - 1 : tokens[i].start()] == "$")
        if words[i][0].isdigit():
            value = Decimal(words[i].replace(",", ""))
            decimal = spoken_decimal(start, int(value), i + 1) if "." not in words[i] else None
            if decimal is not None:
                number, i = decimal
                yield number
                continue
            scale = 1.0
            if i + 1 < len(tokens) and words[i + 1] in _SUFFIXES and joined(i + 1):
                i += 1
                scale = _SUFFIXES[words[i]]
            yield _Number(start, tokens[i].end(), float(value * Decimal(scale)), scale != 1, scale)
            i += 1
            continue
        total = current = 0.0
        scaled = False
        range_scale = 1.0
        end: int | None = None
        j = i
        while j < len(tokens) and (j == i or joined(j)):
            word = words[j]
            following = words[j + 1] if j + 1 < len(tokens) else ""
            if word in _UNITS and current % 10 == 0 and (current % 100 == 0 or _UNITS[word] < 10):
                current += _UNITS[word]
            elif word in _TENS and current % 100 == 0:
                current += _TENS[word]
            elif word == "hundred":
                current = (current or 1) * 100
            elif word in _SCALES:
                total += (current or 1) * _SCALES[word]
                current = 0
                range_scale = 1 if scaled else _SCALES[word]
                scaled = True
            elif word == "a" and end is None and following in ("hundred", *_SCALES):
                pass  # "a hundred", "a million"
            elif word == "and" and end is not None and following in _NUMBER_WORDS:
                pass  # "a hundred and twenty"
            else:
                break
            if word not in ("a", "and"):
                end = tokens[j].end()
                if word not in _SCALES:
                    range_scale = 1
            j += 1
        if end is None:
            i += 1
        else:
            decimal = spoken_decimal(start, int(current), j) if not scaled else None
            if decimal is not None:
                number, i = decimal
                yield number
                continue
            yield _Number(start, end, total + current, scaled, range_scale)
            i = j


def numbers(text: str) -> Iterator[tuple[str, float]]:
    """Each number as written and as a value, including local range shorthand."""
    # Keep a boundary so masking an inline timestamp cannot join spoken phrases.
    text = _TIMESTAMP.sub(lambda match: "[" + " " * (len(match[0]) - 2) + "]", text)
    found = list(_numbers(text))
    for i, number in enumerate(found):
        value = number.value
        if i + 1 < len(found):
            following = found[i + 1]
            # Only the adjacent range bound can supply an omitted scale. Explicit
            # amounts and numbers in other phrases retain their original magnitude.
            if (
                not number.scaled
                and number.value < following.range_scale
                and _RANGE.fullmatch(text[number.end : following.start])
            ):
                scaled_value = float(Decimal(str(value)) * Decimal(following.range_scale))
                # Preserve expanded amounts when multiplying would reverse the range.
                if scaled_value <= following.value:
                    value = scaled_value
        yield text[number.start : number.end], value


def unsaid_numbers(summary: Summary, said: str) -> list[str]:
    """The numbers in the summary that aren't in what was said, as the summary wrote them."""
    said = _SPEAKER.sub(lambda match: " " * len(match[0]), said)
    heard = {value for _, value in numbers(said)}
    texts = [
        summary.overview,
        *summary.key_points,
        *summary.decisions,
        *(f"{item.task} {item.due or ''}" for item in summary.action_items),
    ]
    unsaid: list[str] = []
    for text in texts:
        for written, value in numbers(text):
            if value >= SMALLEST_CHECKED and value not in heard and written not in unsaid:
                unsaid.append(written)
    return unsaid
