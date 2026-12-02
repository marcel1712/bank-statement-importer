"""Turn raw rows into the fields of the contract.

Money stays Decimal the whole way and only becomes a string at the end,
with a dot and two decimals, like "1250.50".
"""
import re
import unicodedata
from dataclasses import dataclass, replace
from decimal import Decimal
from typing import Optional

from parser import patterns
from parser.extract import TRANSACTION

CREDIT = "credit"
DEBIT = "debit"

CENTS = Decimal("0.01")


@dataclass(frozen=True)
class Transaction:
    index: int
    page: int
    date: str
    description: str
    normalized_description: str
    amount: str
    type: str
    # filled in by number_occurrences, every transaction starts as the first of its kind
    occurrence: int = 1


def format_money(value: Decimal) -> str:
    # quantize keeps two decimals and the f format avoids things like 1E+2
    return format(value.quantize(CENTS), "f")


def normalize_description(text: str) -> str:
    # upper case, no accents, one space between words, nothing at the ends
    decomposed = unicodedata.normalize("NFKD", text)
    without_accents = "".join(c for c in decomposed if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", without_accents).strip().upper()


def normalize_account_number(number: str) -> str:
    # only digits and the hyphen before the check digit, BB uses X as check digit
    cleaned = re.sub(r"[^0-9Xx-]", "", number).upper()
    body, _, check = cleaned.rpartition("-")
    if not body:
        return check.replace("-", "")
    return f"{body.replace('-', '')}-{check}"


def normalize_agency(agency: str) -> str:
    return normalize_account_number(agency)


def normalize_date(raw: str, period: Optional[tuple]) -> str:
    return patterns.parse_date(raw, period).isoformat()


def normalize_transactions(rows: list, period: Optional[tuple]) -> list:
    transactions = []
    for row in rows:
        if row.kind != TRANSACTION:
            continue
        value = patterns.parse_money(row.value)
        transactions.append(Transaction(
            index=len(transactions),
            page=row.page,
            date=normalize_date(row.date, period),
            description=re.sub(r"\s+", " ", row.description).strip(),
            normalized_description=normalize_description(row.description),
            # the contract keeps amount positive and puts the direction in type
            amount=format_money(abs(value)),
            type=DEBIT if value < 0 else CREDIT,
        ))
    return number_occurrences(transactions)


def occurrence_key(t: Transaction) -> tuple:
    # the same fields the C# side uses in the duplicate key, besides the account
    return (t.date, t.amount, t.type, t.normalized_description)


def number_occurrences(transactions: list) -> list:
    # two equal purchases on the same day are both real, so the second one gets 2
    # sending the same statement again gives the same numbers, that is how C# spots the duplicate
    seen = {}
    numbered = []
    for t in transactions:
        key = occurrence_key(t)
        seen[key] = seen.get(key, 0) + 1
        numbered.append(replace(t, occurrence=seen[key]))
    return numbered
