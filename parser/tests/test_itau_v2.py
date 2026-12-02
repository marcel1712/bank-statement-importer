"""Itaú v2, the monthly statement. Its approach is different from v1 in almost every step."""
from collections import Counter
from datetime import date

import pymupdf
import pytest

from parser import balances, extract, normalize
from parser.extract import RawRow
from parser.profiles import base, get_profile
from parser.samples import generate

PROFILE = get_profile("itau", "v2")
V1 = get_profile("itau", "v1")


@pytest.fixture(scope="module")
def statement():
    return generate.itau_v2()


@pytest.fixture(scope="module")
def doc():
    with pymupdf.open(generate.SAMPLES_DIR / "itau_v2.pdf") as opened:
        yield opened


@pytest.fixture(scope="module")
def rows(doc):
    return extract.extract_rows(doc, PROFILE)


def test_profile_approach_differs_from_v1():
    assert (PROFILE.row_anchor, V1.row_anchor) == (base.ANCHOR_MONEY, base.ANCHOR_DATE)
    assert PROFILE.inherit_date and not V1.inherit_date
    assert (PROFILE.amount_style, V1.amount_style) == (base.SPLIT_COLUMNS, base.SIGNED_VALUE)
    assert (PROFILE.period_style, V1.period_style) == (base.PERIOD_MONTH, base.PERIOD_PRINTED)
    assert not PROFILE.wrap_between_rows and V1.wrap_between_rows
    assert [c.name for c in PROFILE.columns] == [base.DATE, base.DESCRIPTION, base.CREDIT, base.DEBIT, base.BALANCE]


def test_account_and_period_come_from_the_header(doc, statement):
    assert extract.extract_account(doc, PROFILE) == extract.Account(statement.agency, statement.account)
    assert extract.extract_period(doc, PROFILE) == (statement.month, statement.period_end)


def test_header_region_never_sees_the_customer_block(doc):
    text = doc[0].get_text("text", clip=PROFILE.account_region.rect)
    for word in ("PADARIA", "RUA", "INVENTADA", "SAO PAULO"):
        assert word not in text


def test_row_kinds(rows, statement):
    kinds = Counter(r.kind for r in rows)
    assert kinds[extract.OPENING] == 1
    assert kinds[extract.TRANSACTION] == 3
    assert kinds[extract.CLOSING] == 1
    assert kinds[extract.INVESTMENT] == sum(1 for r in statement.rows if r.kind == "investment")
    assert kinds[extract.OTHER] == 0


def test_rows_without_a_date_take_the_date_above(rows):
    transactions = [r for r in rows if r.kind == extract.TRANSACTION]
    # only the first one prints 03/11, the next two inherit it
    assert [r.date for r in transactions] == ["03/11", "03/11", "03/11"]


def test_credit_and_debit_columns_become_a_sign(rows):
    transactions = [r for r in rows if r.kind == extract.TRANSACTION]
    assert [r.value for r in transactions] == ["-150,00", "2.300,00", "850,00"]
    # the last transaction of the day has the account balance on the same line
    assert [r.balance for r in transactions] == [None, None, "4.000,00"]


def test_date_inside_a_description_does_not_start_a_row(rows):
    assert any(r.description == "PAG BOLETO ENERGIA 03/11" for r in rows)
    assert len([r for r in rows if r.kind == extract.TRANSACTION]) == 3


def test_table_stops_at_saldo_final(rows):
    # after it come future entries and earnings, with money in the same columns
    text = " ".join(r.description for r in rows)
    assert "Saldo final" not in text
    for word in ("futuros", "Rendimentos", "total", "histórico", "Cheque"):
        assert word not in text
    assert rows[-1].kind == extract.CLOSING
    assert {r.page for r in rows} == {1, 2}


def test_legend_and_summary_are_never_read(rows):
    text = " ".join(r.description for r in rows)
    for word in ("agendamento", "compensar", "siglas", "Conta Corrente", "PADARIA", "saldo em"):
        assert word not in text


def test_only_profile_regions_are_read(monkeypatch, doc):
    calls = []
    original = pymupdf.Page.get_text

    def recording(page, *args, **kwargs):
        calls.append(kwargs.get("clip"))
        return original(page, *args, **kwargs)

    monkeypatch.setattr(pymupdf.Page, "get_text", recording)
    extract.extract_rows(doc, PROFILE)
    extract.extract_account(doc, PROFILE)
    allowed = {PROFILE.account_region.rect}
    allowed |= {PROFILE.table_region(c.name, page.number, page.rect.height).rect for page in doc for c in PROFILE.columns}
    assert calls and all(clip is not None and pymupdf.Rect(clip) in allowed for clip in calls)


def test_normalized_transactions(rows, statement):
    got = normalize.normalize_transactions(rows, (statement.month, statement.period_end))
    assert [(t.date, t.amount, t.type) for t in got] == [
        ("2026-11-03", "150.00", "debit"),
        ("2026-11-03", "2300.00", "credit"),
        ("2026-11-03", "850.00", "credit"),
    ]


def test_opening_row_from_the_month_before_gets_the_right_year(rows, statement):
    opening = next(r for r in rows if r.kind == extract.OPENING)
    assert normalize.normalize_date(opening.date, (statement.month, statement.period_end)) == "2026-10-30"


def test_balances_with_automatic_investment_are_unavailable(rows, statement):
    transactions = normalize.normalize_transactions(rows, (statement.month, statement.period_end))
    result = balances.build_balances(rows, transactions)
    # opening is Saldo anterior and closing is Saldo em C/C, the account alone
    assert (result.opening, result.closing, result.check) == ("1000.00", "0.00", balances.UNAVAILABLE)


def raw(kind, value=None, balance=None):
    return RawRow(page=1, kind=kind, date="03/11", description="X", value=value, balance=balance)


def test_without_investment_rows_the_normal_check_applies():
    rows = [raw(extract.OPENING, balance="100,00"), raw(extract.TRANSACTION, value="50,00"),
            raw(extract.CLOSING, balance="150,00")]
    transactions = normalize.normalize_transactions(rows, (date(2026, 11, 1), date(2026, 11, 30)))
    assert balances.build_balances(rows, transactions).check == balances.OK


def test_investment_rows_make_even_a_closing_sum_unavailable():
    rows = [raw(extract.OPENING, balance="100,00"), raw(extract.TRANSACTION, value="50,00"),
            raw(extract.INVESTMENT, balance="999,00"), raw(extract.CLOSING, balance="150,00")]
    transactions = normalize.normalize_transactions(rows, (date(2026, 11, 1), date(2026, 11, 30)))
    assert balances.build_balances(rows, transactions).check == balances.UNAVAILABLE


def test_row_with_credit_and_debit_is_not_a_transaction():
    cols = {base.CREDIT: [extract.Cell(10, 360, "10,00")], base.DEBIT: [extract.Cell(10, 420, "5,00")]}
    assert extract.signed_value(cols, 10, PROFILE) is None


def test_debit_with_its_own_minus_keeps_one_sign():
    cols = {base.CREDIT: [], base.DEBIT: [extract.Cell(10, 420, "-5,00")]}
    assert extract.signed_value(cols, 10, PROFILE) == "-5,00"
