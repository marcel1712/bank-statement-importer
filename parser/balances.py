"""Opening and closing balance and the check between them.

check is ok when opening plus credits minus debits gives the closing balance,
mismatch when it does not and unavailable when the statement lacks one of the balances.
A mismatch sends the import to a person on the C# side, so it has to be exact, all in Decimal.
"""
from dataclasses import dataclass
from decimal import Decimal
from typing import Optional

from parser import patterns
from parser.extract import CLOSING, DAY_BALANCE, INVESTMENT, OPENING
from parser.normalize import CREDIT, DEBIT, format_money

OK = "ok"
MISMATCH = "mismatch"
UNAVAILABLE = "unavailable"


@dataclass(frozen=True)
class Balances:
    opening: Optional[str]
    closing: Optional[str]
    check: str


def opening_balance(rows: list) -> Optional[Decimal]:
    for row in rows:
        if row.kind == OPENING and row.balance:
            return patterns.parse_money(row.balance)
    return None


def closing_balance(rows: list) -> Optional[Decimal]:
    # a closing label wins, without one the last balance of the day is the closing balance
    closing = [row for row in rows if row.kind == CLOSING and row.balance]
    if closing:
        return patterns.parse_money(closing[-1].balance)
    days = [row for row in rows if row.kind == DAY_BALANCE and row.balance]
    if days:
        return patterns.parse_money(days[-1].balance)
    return None


def movement(transactions: list) -> Decimal:
    total = Decimal("0")
    for t in transactions:
        amount = Decimal(t.amount)
        if t.type == CREDIT:
            total += amount
        elif t.type == DEBIT:
            total -= amount
        else:
            raise ValueError("transaction type must be credit or debit")
    return total


def check_balances(opening: Optional[Decimal], closing: Optional[Decimal], transactions: list) -> str:
    if opening is None or closing is None:
        return UNAVAILABLE
    return OK if opening + movement(transactions) == closing else MISMATCH


def build_balances(rows: list, transactions: list) -> Balances:
    opening = opening_balance(rows)
    closing = closing_balance(rows)
    check = check_balances(opening, closing, transactions)
    if any(row.kind == INVESTMENT for row in rows):
        # with automatic investment the bank moves money to the investment and credits its earnings
        # without printing them as transactions, so the sum can never close (decided with Marcel)
        check = UNAVAILABLE
    return Balances(
        opening=format_money(opening) if opening is not None else None,
        closing=format_money(closing) if closing is not None else None,
        check=check,
    )
