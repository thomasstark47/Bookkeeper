"""Service: number_words — turns spoken English numbers into digits inside a sentence (no aiogram code here).

"grab one hundred twenty to office" becomes "grab 120 to office" and
"coffee forty five point five" becomes "coffee 45.5". Only whole words are
matched, so "someone", "often" and "weight" are left alone, and every word
that is not part of a number keeps its original spelling and spacing.
"""
import re
from dataclasses import dataclass

UNITS = {
    "zero": 0, "one": 1, "two": 2, "three": 3, "four": 4,
    "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9,
}  # fmt: skip
TEENS = {
    "ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14,
    "fifteen": 15, "sixteen": 16, "seventeen": 17, "eighteen": 18, "nineteen": 19,
}  # fmt: skip
TENS = {
    "twenty": 20, "thirty": 30, "forty": 40, "fifty": 50,
    "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90,
}  # fmt: skip
SCALES = {"thousand": 1_000, "million": 1_000_000}

# A word, or a hyphenated word such as "twenty-five".
_WORD = re.compile(r"[A-Za-z]+(?:-[A-Za-z]+)*")


@dataclass(frozen=True)
class _Token:
    start: int
    end: int
    words: tuple[str, ...]  # lowercase; two parts for "twenty-five"; empty if not a number word


def _number_parts(word: str) -> tuple[str, ...]:
    """The number words in one token, or () when it is not a number word.

    "fifty" -> ("fifty",), "twenty-five" -> ("twenty", "five"). Other hyphenated
    words, such as "seven-eleven", are not numbers.
    """
    parts = tuple(word.lower().split("-"))
    if len(parts) == 1:
        word = parts[0]
        if word in UNITS or word in TEENS or word in TENS or word in SCALES or word in (
            "hundred", "and", "point"
        ):
            return parts
        return ()
    if len(parts) == 2 and parts[0] in TENS and parts[1] in UNITS and parts[1] != "zero":
        return parts
    return ()


def _kind(word: str) -> str:
    if word in UNITS:
        return "zero" if word == "zero" else "unit"
    if word in TEENS:
        return "teen"
    if word in TENS:
        return "tens"
    return word if word in ("hundred", "and", "point") else "scale"


class _Reader:
    """Reads one number from a run of tokens; ``feed`` returns False at the first word that doesn't fit."""

    def __init__(self) -> None:
        self.total = 0
        self.current = 0
        self.last: str | None = None
        self.smallest_scale = 10**12

    def accepts(self, word: str) -> bool:
        """Whether ``word`` can continue the number read so far."""
        kind = _kind(word)
        last = self.last
        if kind == "zero":
            return last is None
        if kind == "unit":
            return last in (None, "tens", "hundred", "scale", "and")
        if kind in ("teen", "tens"):
            return last in (None, "hundred", "scale", "and")
        if kind == "hundred":
            return last in ("unit", "teen", "tens") and 0 < self.current < 100
        if kind == "scale":
            return last in ("unit", "teen", "tens", "hundred") and SCALES[word] < self.smallest_scale
        return False  # "and" and "point" are checked by the caller, which can look ahead

    def feed(self, word: str) -> None:
        kind = _kind(word)
        if kind in ("zero", "unit", "teen", "tens"):
            self.current += UNITS.get(word) or TEENS.get(word) or TENS.get(word, 0)
        elif kind == "hundred":
            self.current *= 100
        elif kind == "scale":
            self.total += self.current * SCALES[word]
            self.current = 0
            self.smallest_scale = SCALES[word]
        self.last = kind

    @property
    def started(self) -> bool:
        return self.last is not None

    @property
    def value(self) -> int:
        return self.total + self.current


def _tokens(text: str) -> list[_Token]:
    return [_Token(m.start(), m.end(), _number_parts(m.group())) for m in _WORD.finditer(text)]


def _joined(text: str, left: _Token, right: _Token) -> bool:
    """Whether two tokens are separated by whitespace only, so they can be one number."""
    gap = text[left.end : right.start]
    return gap != "" and gap.isspace()


def _read_number(text: str, tokens: list[_Token], i: int) -> tuple[int, str] | None:
    """Read a number starting at token ``i``: (index after it, digits), or None if there is none."""
    reader = _Reader()
    j = i
    while j < len(tokens):
        token = tokens[j]
        if j > i and not _joined(text, tokens[j - 1], token):
            break
        if not token.words:
            break
        first = token.words[0]
        if first == "and":
            # "one hundred and twenty": "and" counts only between two number words.
            nxt = tokens[j + 1] if j + 1 < len(tokens) else None
            if (
                reader.last in ("hundred", "scale")
                and nxt is not None
                and nxt.words
                and _joined(text, token, nxt)
                and _kind(nxt.words[0]) in ("unit", "teen", "tens")
            ):
                reader.last = "and"
                j += 1
                continue
            break
        if first == "point":
            break
        if not all(_accept_and_feed(reader, word) for word in token.words):
            break
        j += 1
        if reader.last == "zero":
            break

    if not reader.started or reader.last == "and":
        return None
    digits = str(reader.value)

    # "forty five point five": digit words after "point" are the decimals.
    if j + 1 < len(tokens) and tokens[j].words == ("point",) and _joined(text, tokens[j - 1], tokens[j]):
        decimals = ""
        k = j + 1
        while (
            k < len(tokens)
            and len(tokens[k].words) == 1
            and tokens[k].words[0] in UNITS
            and _joined(text, tokens[k - 1], tokens[k])
        ):
            decimals += str(UNITS[tokens[k].words[0]])
            k += 1
        if decimals:
            return k, f"{digits}.{decimals}"
    return j, digits


def _accept_and_feed(reader: _Reader, word: str) -> bool:
    if word in ("and", "point") or not reader.accepts(word):
        return False
    reader.feed(word)
    return True


def words_to_digits(text: str) -> str:
    """Return ``text`` with spoken English numbers written as digits.

    Handles zero up to the millions ("fifty", "one hundred and twenty",
    "two thousand five hundred", "twenty-five") and decimals ("forty five point
    five" -> "45.5"). Everything else, including "baht" and "bucks", is kept
    exactly as it was. Two numbers that can't be one ("one two") stay separate.
    """
    tokens = _tokens(text)
    out: list[str] = []
    pos = 0
    i = 0
    while i < len(tokens):
        result = _read_number(text, tokens, i)
        if result is None:
            i += 1
            continue
        end, digits = result
        out.append(text[pos : tokens[i].start])
        out.append(digits)
        pos = tokens[end - 1].end
        i = end
    out.append(text[pos:])
    return "".join(out)
