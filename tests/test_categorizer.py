"""Tests for bot.services.categorizer.match_category, using plain objects (no database)."""
from dataclasses import dataclass

import pytest

from bot.services.categorizer import match_category
from core.models import Category
from core.seed import DEFAULT_CATEGORIES


@dataclass
class Cat:
    """A plain stand-in for the Category model."""

    name: str
    type: str
    keywords: str = ""
    is_active: bool = True
    sort_order: int = 0

    @property
    def keyword_list(self) -> list[str]:
        return [k.strip().lower() for k in self.keywords.split(",") if k.strip()]


FOOD = Cat("Food", "expense", "rice,coffee", sort_order=1)
TRANSPORT = Cat("Transport", "expense", "grab,taxi", sort_order=2)
APPLIANCES = Cat("Appliances", "expense", "rice cooker", sort_order=3)
OTHER = Cat("Other", "expense", "misc", sort_order=7)
INCOME = Cat("Income", "income", "salary,bonus", sort_order=8)
CATS = [FOOD, TRANSPORT, APPLIANCES, OTHER, INCOME]


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("coffee", FOOD),
        ("grab", TRANSPORT),
        ("icedcoffee", FOOD),  # keyword inside a longer word
        ("taxifare", TRANSPORT),
        ("Iced COFFEE", FOOD),  # case-insensitive
        ("Grab to office", TRANSPORT),
    ],
)
def test_matches_by_substring(text: str, expected: Cat) -> None:
    assert match_category(text, CATS, "expense") is expected


def test_longest_keyword_wins() -> None:
    assert match_category("new rice cooker", CATS, "expense") is APPLIANCES


def test_tie_goes_to_lower_sort_order() -> None:
    a = Cat("A", "expense", "tea", sort_order=5)
    b = Cat("B", "expense", "tea", sort_order=2)
    assert match_category("tea", [a, b], "expense") is b


def test_skips_inactive_categories() -> None:
    inactive = Cat("Snacks", "expense", "coffee", is_active=False)
    assert match_category("coffee", [inactive, OTHER], "expense") is OTHER


def test_only_matches_the_requested_type() -> None:
    assert match_category("salary", CATS, "expense") is OTHER
    assert match_category("salary", CATS, "income") is INCOME
    assert match_category(" BONUS ", CATS, "income") is INCOME


@pytest.mark.parametrize("text", ["something new", "", "   ", None])
def test_falls_back_to_other_for_expense(text: str | None) -> None:
    assert match_category(text, CATS, "expense") is OTHER


def test_falls_back_to_income_for_income() -> None:
    assert match_category("gift from mum", CATS, "income") is INCOME


def test_fallback_matches_name_case_insensitively() -> None:
    other = Cat("OTHER", "expense")
    assert match_category("unknown", [other], "expense") is other


def test_returns_none_without_match_or_fallback() -> None:
    assert match_category("unknown", [FOOD, TRANSPORT], "expense") is None
    assert match_category("unknown", [], "income") is None


def test_inactive_fallback_is_not_used() -> None:
    other = Cat("Other", "expense", is_active=False)
    assert match_category("unknown", [other], "expense") is None


@pytest.mark.parametrize(
    ("text", "type_", "expected"),
    [
        ("noodle", "expense", "Food"),
        ("coffee", "expense", "Food"),
        ("grab", "expense", "Transport"),
        ("petrol", "expense", "Transport"),
        ("netflix", "expense", "Entertainment"),
        ("clinic", "expense", "Health"),
        ("electricity", "expense", "Bills"),
        ("anything else", "expense", "Other"),
        ("salary", "income", "Income"),
        ("bonus", "income", "Income"),
    ],
)
def test_default_seed_categories(text: str, type_: str, expected: str) -> None:
    """The seeded categories work as unsaved model objects, with no database."""
    cats = [Category(sort_order=i, is_active=True, **d) for i, d in enumerate(DEFAULT_CATEGORIES)]
    result = match_category(text, cats, type_)
    assert result is not None
    assert result.name == expected
