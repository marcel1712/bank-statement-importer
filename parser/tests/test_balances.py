from dataclasses import replace
from decimal import Decimal

import pymupdf
import pytest

from parser import balances, extract, normalize
from parser.extract import RawRow
from parser.profiles import get_profile
from parser.samples import generate


def raw(kind, balance=None, value=None, description=""):
    return RawRow(page=1, kind=kind, date="03/11/2026", description=description, value=value, balance=balance)


def tx(amount, kind):
    return normalize.Transaction(
        index=0, page=1, date="2026-11-03", description="X", normalized_description="X",
        amount=amount, type=kind,
    )


@pytest.fixture(scope="module")
def sample():
    statement = generate.itau_v1()
    with pymupdf.open(generate.SAMPLES_DIR / "itau_v1.pdf") as doc:
        rows = extract.extract_rows(doc, get_profile("itau", "v1"))
    transactions = normalize.normalize_transactions(rows, (statement.period_start, statement.period_end))
    return statement, rows, transactions


def test_sample_is_ok(sample):
    statement, rows, transactions = sample
    result = balances.build_balances(rows, transactions)
    assert result == balances.Balances(
        opening=normalize.format_money(statement.opening_balance),
        closing=normalize.format_money(statement.closing_balance()),
        check=balances.OK,
    )
    assert result.opening == "15000.00"


def test_missing_transaction_is_a_mismatch(sample):
    _, rows, transactions = sample
    assert balances.build_balances(rows, transactions[1:]).check == balances.MISMATCH


def test_one_cent_off_is_a_mismatch(sample):
    _, rows, transactions = sample
    changed = list(transactions)
    first = changed[0]
    changed[0] = replace(first, amount=normalize.format_money(Decimal(first.amount) + Decimal("0.01")))
    assert balances.build_balances(rows, changed).check == balances.MISMATCH


def test_ok_mismatch_and_unavailable():
    rows = [raw(extract.OPENING, "100,00"), raw(extract.DAY_BALANCE, "130,00")]
    assert balances.build_balances(rows, [tx("50.00", "credit"), tx("20.00", "debit")]).check == balances.OK
    assert balances.build_balances(rows, [tx("50.00", "credit")]).check == balances.MISMATCH
    assert balances.build_balances(rows[1:], []).check == balances.UNAVAILABLE
    assert balances.build_balances(rows[:1], []).check == balances.UNAVAILABLE


def test_unavailable_keeps_the_balance_it_has():
    result = balances.build_balances([raw(extract.OPENING, "100,00")], [])
    assert (result.opening, result.closing, result.check) == ("100.00", None, balances.UNAVAILABLE)


def test_closing_label_wins_over_day_balance():
    rows = [
        raw(extract.OPENING, "0,00"),
        raw(extract.DAY_BALANCE, "10,00"),
        raw(extract.CLOSING, "12,00"),
        raw(extract.DAY_BALANCE, "99,00"),
    ]
    assert balances.closing_balance(rows) == Decimal("12.00")


def test_last_day_balance_is_the_closing():
    rows = [raw(extract.OPENING, "0,00"), raw(extract.DAY_BALANCE, "10,00"), raw(extract.DAY_BALANCE, "15,00")]
    assert balances.closing_balance(rows) == Decimal("15.00")


def test_negative_balances():
    # an account in overdraft, the balance itself can be negative even though amounts are not
    rows = [raw(extract.OPENING, "-100,00"), raw(extract.DAY_BALANCE, "-50,00")]
    result = balances.build_balances(rows, [tx("50.00", "credit")])
    assert (result.opening, result.closing, result.check) == ("-100.00", "-50.00", balances.OK)


def test_cents_add_up_exactly():
    # with float, 0.10 plus 0.20 is not 0.30
    rows = [raw(extract.OPENING, "0,00"), raw(extract.DAY_BALANCE, "0,30")]
    assert balances.build_balances(rows, [tx("0.10", "credit"), tx("0.20", "credit")]).check == balances.OK


def test_unknown_type_is_a_bug():
    with pytest.raises(ValueError):
        balances.movement([tx("1.00", "refund")])
