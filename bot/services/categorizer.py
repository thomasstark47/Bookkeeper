"""Service: categorizer — picks a category for an item by keyword (no aiogram code here)."""
from collections.abc import Iterable
from typing import Protocol, TypeVar

FALLBACK_NAMES = {"expense": "other", "income": "income"}


class CategoryLike(Protocol):
    """Anything with the Category fields the matcher reads (a model or a plain object)."""

    name: str
    type: str
    is_active: bool

    @property
    def keyword_list(self) -> list[str]: ...


C = TypeVar("C", bound=CategoryLike)


def match_category(text: str | None, categories: Iterable[C], type: str) -> C | None:
    """Return the best active category of ``type`` for ``text``, or None.

    A keyword matches when it appears anywhere in the text, ignoring case, so
    "coffee" also matches "icedcoffee". The longest matching keyword wins, then
    the lowest sort_order. With no match, the active "Other" (expense) or
    "Income" (income) category is returned, or None if that does not exist either.
    """
    candidates = [c for c in categories if c.is_active and c.type == type]
    haystack = (text or "").casefold()

    best: C | None = None
    best_key: tuple[int, int] | None = None
    if haystack.strip():
        for category in candidates:
            lengths = [len(k) for k in category.keyword_list if k and k.casefold() in haystack]
            if not lengths:
                continue
            # Longer keyword first; on a tie, the lower sort_order.
            key = (-max(lengths), getattr(category, "sort_order", 0))
            if best_key is None or key < best_key:
                best, best_key = category, key
    if best is not None:
        return best

    fallback = FALLBACK_NAMES.get(type)
    return next((c for c in candidates if c.name.casefold() == fallback), None)
