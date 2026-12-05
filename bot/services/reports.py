"""Service: reports — formats amounts, confirmations, and summaries as plain text (no aiogram code here).

Returned text is plain and not HTML-escaped (except strikethrough_html); escape it
before sending with parse_mode="HTML".
"""
import html
from collections.abc import Iterable
from decimal import Decimal

from core.config import settings
from core.models import Category, Transaction

NO_CATEGORY = "❓ No category"
PAYMENT_LABELS = {"cash": "Cash", "bank": "Bank"}
NO_AMOUNT = "🤔 I couldn't find an amount.\nTry something like: noodle 50"


def strikethrough_html(text: str) -> str:
    """Return ``text`` HTML-escaped and struck through, for parse_mode="HTML"."""
    return f"<s>{html.escape(text, quote=False)}</s>"


def money(amount: Decimal) -> str:
    """Format an amount with thousands commas, and 2 decimals only when needed.

    50 -> "50", 45.5 -> "45.50", 1200 -> "1,200".
    """
    value = Decimal(amount).quantize(Decimal("0.01"))
    if value == value.to_integral_value():
        return f"{value:,.0f}"
    return f"{value:,.2f}"


def _capitalize(text: str) -> str:
    """Upper-case only the first character, keeping the rest ("7-Eleven" stays)."""
    return text[:1].upper() + text[1:]


def _category_label(category: Category | None) -> str:
    if category is None:
        return NO_CATEGORY
    return f"{category.emoji} {category.name}".strip()


def confirmation(tx: Transaction) -> str:
    """Return the saved-entry message, e.g. "✅ Noodle — 50 THB · 🍜 Food · Cash".

    A slip's receiver follows the payment method ("· Bank → NOODLE SHOP")
    unless it is already the description. A note, when present, goes on a
    second line.
    """
    payment = PAYMENT_LABELS.get(tx.payment_method, tx.payment_method.title())
    line = (
        f"✅ {_capitalize(tx.description)} — {money(tx.amount)} {settings.currency}"
        f" · {_category_label(tx.category)} · {payment}"
    )
    if tx.receiver and tx.receiver.casefold() != tx.description.casefold():
        line += f" → {tx.receiver}"
    if tx.note:
        line += f"\n📝 {tx.note}"
    return line


def brief(tx: Transaction) -> str:
    """Return a one-line reference to a transaction, e.g. "Noodle — 350 THB on 4 Dec"."""
    return (
        f"{_capitalize(tx.description)} — {money(tx.amount)} {settings.currency}"
        f" on {tx.date.day} {tx.date:%b}"
    )


def day_summary(transactions: Iterable[Transaction], title: str) -> str:
    """Return a summary grouped by category with subtotals, total spent, and total income.

    Expense groups come first, largest subtotal first, then income groups.
    """
    txs = list(transactions)
    if not txs:
        return f"{title}\n\nNo transactions."

    groups: dict[tuple[str, Category | None], list[Transaction]] = {}
    for tx in txs:
        groups.setdefault((tx.type, tx.category), []).append(tx)

    def order(key: tuple[str, Category | None]) -> tuple[int, Decimal]:
        subtotal = sum((t.amount for t in groups[key]), Decimal(0))
        return (0 if key[0] == "expense" else 1, -subtotal)

    currency = settings.currency
    lines = [title, ""]
    for key in sorted(groups, key=order):
        items = groups[key]
        subtotal = sum((t.amount for t in items), Decimal(0))
        lines.append(f"{_category_label(key[1])} — {money(subtotal)} {currency}")
        for t in items:
            note = f" ({t.note})" if t.note else ""
            lines.append(f"  • {_capitalize(t.description)} — {money(t.amount)}{note}")

    spent = sum((t.amount for t in txs if t.type == "expense"), Decimal(0))
    income = sum((t.amount for t in txs if t.type == "income"), Decimal(0))
    lines += ["", f"💸 Spent: {money(spent)} {currency}", f"💰 Income: {money(income)} {currency}"]
    return "\n".join(lines)
