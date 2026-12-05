"""Tests for bot.services.number_words.words_to_digits."""
import pytest

from bot.services.number_words import words_to_digits
from bot.services.parser import parse


@pytest.mark.parametrize(
    ("spoken", "expected"),
    [
        ("noodle fifty", "noodle 50"),
        ("grab one hundred twenty to office", "grab 120 to office"),
        ("grab one hundred and twenty to office", "grab 120 to office"),
        ("rent two thousand five hundred", "rent 2500"),
        ("coffee forty five point five", "coffee 45.5"),
        ("coffee twenty-five", "coffee 25"),
        ("tea twenty-five point two five baht", "tea 25.25 baht"),
        ("taxi eighty baht", "taxi 80 baht"),
        ("lunch sixty bucks", "lunch 60 bucks"),
        ("Noodle Fifty", "Noodle 50"),
        ("zero", "0"),
        ("water seven", "water 7"),
        ("snack thirteen", "snack 13"),
        ("eleven hundred", "1100"),
        ("one thousand and five", "1005"),
        ("laptop forty two thousand nine hundred ninety", "laptop 42990"),
        ("car one million two hundred thousand", "car 1200000"),
        ("three hundred forty five million", "345000000"),
        ("zero point five", "0.5"),
    ],
)
def test_spoken_numbers_become_digits(spoken: str, expected: str) -> None:
    assert words_to_digits(spoken) == expected


@pytest.mark.parametrize(
    "sentence",
    [
        "someone often weight",
        "bought it for someone at the station",
        "I often buy bread",
        "check my weight",
        "nothing to see here",
        "",
        "noodle 50",
        "grab 120 to office",
        "seven-eleven",
        "hundred",
        "point",
        "bread and butter",
        "tone, phone, done, ten-year-old",
    ],
)
def test_sentences_without_spoken_numbers_stay_unchanged(sentence: str) -> None:
    assert words_to_digits(sentence) == sentence


def test_spacing_and_punctuation_around_numbers_are_kept() -> None:
    assert words_to_digits("  coffee,  forty five!  ") == "  coffee,  45!  "


def test_numbers_split_by_punctuation_stay_separate() -> None:
    assert words_to_digits("fifty, sixty") == "50, 60"


def test_numbers_that_cannot_join_stay_separate() -> None:
    assert words_to_digits("one two three") == "1 2 3"
    assert words_to_digits("twenty twenty") == "20 20"


def test_trailing_and_or_point_is_left_as_a_word() -> None:
    assert words_to_digits("one hundred and") == "100 and"
    assert words_to_digits("fifty point") == "50 point"


def test_seven_eleven_store_name_is_not_a_number() -> None:
    assert words_to_digits("seven-eleven fifty") == "seven-eleven 50"


def test_result_parses_as_an_entry() -> None:
    entry = parse(words_to_digits("grab one hundred twenty to office"))
    assert entry is not None
    assert entry.item == "grab"
    assert str(entry.amount) == "120"
    assert entry.note == "to office"
