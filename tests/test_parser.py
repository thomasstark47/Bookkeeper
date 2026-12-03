"""Tests for bot.services.parser.parse."""
from decimal import Decimal

import pytest

from bot.services.parser import ParsedEntry, parse


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("noodle 50", ParsedEntry("noodle", Decimal(50))),
        ("50 noodle", ParsedEntry("noodle", Decimal(50))),
        ("grab 120 to office", ParsedEntry("grab", Decimal(120), note="to office")),
        ("chicken rice 50", ParsedEntry("chicken rice", Decimal(50))),
        ("chicken rice 50 baht", ParsedEntry("chicken rice", Decimal(50))),
        ("chicken rice 50 THB", ParsedEntry("chicken rice", Decimal(50))),
        ("coffee 45.50", ParsedEntry("coffee", Decimal("45.50"))),
        ("1,200 rent", ParsedEntry("rent", Decimal(1200))),
        ("7-eleven 85", ParsedEntry("7-eleven", Decimal(85))),
        ("lunch 60 tip 10", ParsedEntry("lunch", Decimal(60), note="tip 10")),
        ("taxi ฿120", ParsedEntry("taxi", Decimal(120))),
        ("+30000 salary", ParsedEntry("salary", Decimal(30000), is_income=True)),
    ],
)
def test_parses_examples(text: str, expected: ParsedEntry) -> None:
    assert parse(text) == expected


@pytest.mark.parametrize(
    "text",
    [
        "noodle",  # no amount
        "noodle50",  # number touching letters is not standalone
        "noodle 0",  # zero
        "noodle 0.00",  # zero with decimals
        "",  # empty
        "   ",  # whitespace only
        None,  # nothing at all
        "/start",  # command
        "/report 50",  # command with a number
        "  /help",  # command after leading spaces
    ],
)
def test_returns_none(text: str | None) -> None:
    assert parse(text) is None


def test_amount_is_decimal_not_float() -> None:
    entry = parse("coffee 45.50")
    assert entry is not None
    assert isinstance(entry.amount, Decimal)
    assert str(entry.amount) == "45.50"


def test_expense_by_default() -> None:
    entry = parse("noodle 50")
    assert entry is not None
    assert entry.is_income is False


def test_number_inside_word_is_not_amount() -> None:
    assert parse("7-eleven") is None


def test_amount_too_large_for_column() -> None:
    assert parse("house 10000000000") is None
