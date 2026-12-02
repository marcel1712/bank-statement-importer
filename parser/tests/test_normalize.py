from dataclasses import replace
from datetime import date
from decimal import Decimal

import pymupdf
import pytest

from parser import extract, normalize
from parser.extract import RawRow
from parser.profiles import get_profile
from parser.samples import generate

NOVEMBER = (date(2026, 11, 1), date(2026, 11, 30))
NEW_YEAR = (date(2026, 12, 15), date(2027, 1, 14))


def row(raw_date="03/11/2026", description="PIX RECEBIDO", value="10,00", kind=extract.TRANSACTION, page=1):
    return RawRow(page=page, kind=kind, date=raw_date, description=description, value=value, balance=None)


# money

@pytest.mark.parametrize("value, text", [
    (Decimal("1250.5"), "1250.50"),
    (Decimal("0.07"), "0.07"),
    (Decimal("1000000.01"), "1000000.01"),
    (Decimal("1E+2"), "100.00"),
    (Decimal("-45"), "-45.00"),
    (Decimal("0"), "0.00"),
])
def test_format_money(value, text):
    assert normalize.format_money(value) == text


# descriptions

@pytest.mark.parametrize("text, expected", [
    ("PIX RECEBIDO", "PIX RECEBIDO"),
    ("Transferência recebida pelo Pix", "TRANSFERENCIA RECEBIDA PELO PIX"),
    ("  PAG   BOLETO\tENERGIA  ", "PAG BOLETO ENERGIA"),
    ("SALDO TOTAL DISPONÍVEL DIA", "SALDO TOTAL DISPONIVEL DIA"),
    ("Lançamento ação çÇ ãõ", "LANCAMENTO ACAO CC AO"),
    ("PIX nbsp", "PIX NBSP"),
    ("pix itau.com.br/empresas", "PIX ITAU.COM.BR/EMPRESAS"),
])
def test_normalize_description(text, expected):
    assert normalize.normalize_description(text) == expected


# account

@pytest.mark.parametrize("number, expected", [
    ("5678901-2", "5678901-2"),
    ("56.789-0", "56789-0"),
    (" 123456789-0 ", "123456789-0"),
    ("12345-x", "12345-X"),
    ("12345", "12345"),
    ("1234", "1234"),
])
def test_normalize_account_number(number, expected):
    assert normalize.normalize_account_number(number) == expected


def test_normalize_agency():
    assert normalize.normalize_agency("1234") == "1234"
    assert normalize.normalize_agency("999-9") == "999-9"


# dates

def test_full_date():
    assert normalize.normalize_date("03/11/2026", NOVEMBER) == "2026-11-03"


def test_day_and_month_take_the_year_from_the_period():
    assert normalize.normalize_date("03/11", NOVEMBER) == "2026-11-03"


def test_new_year():
    # the Itaú monthly statement only prints day and month
    assert normalize.normalize_date("28/12", NEW_YEAR) == "2026-12-28"
    assert normalize.normalize_date("02/01", NEW_YEAR) == "2027-01-02"


# transactions

def test_sign_becomes_type_and_amount_stays_positive():
    rows = [row(value="1.250,50"), row(value="-480,00"), row(value="12,00 D"), row(value="0,00")]
    got = [(t.amount, t.type) for t in normalize.normalize_transactions(rows, NOVEMBER)]
    assert got == [("1250.50", "credit"), ("480.00", "debit"), ("12.00", "debit"), ("0.00", "credit")]


def test_only_transactions_are_kept_and_indexed_in_order():
    rows = [
        row(kind=extract.OPENING, value=None),
        row(description="A"),
        row(kind=extract.DAY_BALANCE, value=None),
        row(description="B", page=2),
        row(kind=extract.OTHER, value=None),
    ]
    got = [(t.index, t.description, t.page) for t in normalize.normalize_transactions(rows, NOVEMBER)]
    assert got == [(0, "A", 1), (1, "B", 2)]


def test_new_year_rows():
    rows = [row(raw_date="28/12", value="-10,00"), row(raw_date="02/01", value="20,00")]
    assert [t.date for t in normalize.normalize_transactions(rows, NEW_YEAR)] == ["2026-12-28", "2027-01-02"]


def test_amounts_are_strings_built_from_decimal():
    [t] = normalize.normalize_transactions([row(value="0,10")], NOVEMBER)
    assert isinstance(t.amount, str)
    assert Decimal(t.amount) == Decimal("0.10")


def test_itau_v1_sample_matches_the_generator():
    statement = generate.itau_v1()
    profile = get_profile("itau", "v1")
    with pymupdf.open(generate.SAMPLES_DIR / "itau_v1.pdf") as doc:
        rows = extract.extract_rows(doc, profile)
    period = (statement.period_start, statement.period_end)
    got = normalize.normalize_transactions(rows, period)
    want = statement.transactions()
    assert len(got) == len(want)
    for n, (t, w) in enumerate(zip(got, want)):
        assert t.index == n
        assert t.date == w.day.isoformat()
        assert t.description == w.description
        assert t.normalized_description == normalize.normalize_description(w.description)
        assert Decimal(t.amount) == abs(w.amount)
        assert t.type == ("debit" if w.amount < 0 else "credit")


# occurrence

def tx(n, day="2026-11-05", amount="45.00", kind="debit", description="PIX ENVIADO PADARIA"):
    return normalize.Transaction(
        index=n, page=1, date=day, description=description,
        normalized_description=normalize.normalize_description(description),
        amount=amount, type=kind,
    )


def occurrences(transactions):
    return [t.occurrence for t in normalize.number_occurrences(transactions)]


def test_occurrence_two_equal_purchases():
    assert occurrences([tx(0), tx(1)]) == [1, 2]


def test_occurrence_three_in_a_row():
    assert occurrences([tx(0), tx(1), tx(2)]) == [1, 2, 3]


def test_occurrence_keeps_pdf_order_when_interleaved():
    other = tx(1, description="TED RECEBIDA", kind="credit")
    assert occurrences([tx(0), other, tx(2)]) == [1, 1, 2]


@pytest.mark.parametrize("changed", [
    {"day": "2026-11-06"},
    {"amount": "45.01"},
    {"kind": "credit"},
    {"description": "PIX ENVIADO PADARIA 2"},
])
def test_occurrence_any_field_difference_starts_over(changed):
    assert occurrences([tx(0), tx(1, **changed)]) == [1, 1]


def test_occurrence_uses_the_normalized_description():
    # only accents and spaces differ, so it is the same transaction text
    a = tx(0, description="Pagamento  café")
    b = tx(1, description="PAGAMENTO CAFE")
    assert occurrences([a, b]) == [1, 2]


def test_occurrence_ignores_page_and_index():
    a = tx(0)
    b = replace(tx(7), page=3)
    assert occurrences([a, b]) == [1, 2]


def test_occurrence_does_not_change_other_fields():
    original = [tx(0), tx(1)]
    numbered = normalize.number_occurrences(original)
    assert [replace(t, occurrence=1) for t in numbered] == original


def test_itau_v1_sample_duplicate_pair():
    statement = generate.itau_v1()
    profile = get_profile("itau", "v1")
    with pymupdf.open(generate.SAMPLES_DIR / "itau_v1.pdf") as doc:
        rows = extract.extract_rows(doc, profile)
    got = normalize.normalize_transactions(rows, (statement.period_start, statement.period_end))
    repeated = [t for t in got if t.occurrence > 1]
    assert len(repeated) == 1
    second = repeated[0]
    first = [t for t in got if normalize.occurrence_key(t) == normalize.occurrence_key(second)]
    assert [t.occurrence for t in first] == [1, 2]
    assert (second.date, second.amount, second.type) == ("2026-11-05", "45.00", "debit")
    assert second.normalized_description == "PIX ENVIADO"
