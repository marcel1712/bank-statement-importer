from collections import Counter
from dataclasses import replace
from datetime import date

import pymupdf
import pytest

from parser import extract
from parser.profiles import get_profile
from parser.samples import generate

PROFILE = get_profile("itau", "v1")


def open_sample(name):
    return pymupdf.open(generate.SAMPLES_DIR / name)


@pytest.fixture(scope="module")
def statement():
    return generate.itau_v1()


@pytest.fixture
def spy(monkeypatch):
    # records every get_text call, so the tests can prove only profile regions are read
    calls = []
    original = pymupdf.Page.get_text

    def recording(page, *args, **kwargs):
        calls.append(kwargs.get("clip"))
        return original(page, *args, **kwargs)

    monkeypatch.setattr(pymupdf.Page, "get_text", recording)
    return calls


def test_account(statement):
    with open_sample("itau_v1.pdf") as doc:
        account = extract.extract_account(doc, PROFILE)
    assert account == extract.Account(agency=statement.agency, number=statement.account)


def test_period_printed_on_the_page(statement):
    with open_sample("itau_v1.pdf") as doc:
        assert extract.extract_period(doc, PROFILE) == (statement.period_start, statement.period_end)


def test_printed_period_wins_over_transaction_dates(statement):
    dates = [date(2026, 11, 3), date(2026, 11, 27)]
    with open_sample("itau_v1.pdf") as doc:
        assert extract.extract_period(doc, PROFILE, dates) == (statement.period_start, statement.period_end)


def test_period_from_transactions_when_not_printed():
    # the unknown bank sample has nothing in the itau period region
    dates = [date(2026, 11, 10), date(2026, 11, 3), date(2026, 11, 5)]
    with open_sample("unknown_bank.pdf") as doc:
        assert extract.extract_period(doc, PROFILE) is None
        assert extract.extract_period(doc, PROFILE, dates) == (date(2026, 11, 3), date(2026, 11, 10))


def test_profile_without_period_region_uses_transactions():
    profile = replace(PROFILE, period_region=None)
    with open_sample("itau_v1.pdf") as doc:
        assert extract.extract_period(doc, profile, [date(2026, 11, 4)]) == (date(2026, 11, 4), date(2026, 11, 4))


def test_missing_account_is_none():
    # the unknown bank prints its account at the left, outside the itau region
    with open_sample("unknown_bank.pdf") as doc:
        assert extract.extract_account(doc, PROFILE) is None


def test_only_profile_regions_are_read(spy):
    with open_sample("itau_v1.pdf") as doc:
        extract.extract_account(doc, PROFILE)
        extract.extract_period(doc, PROFILE)
    allowed = {PROFILE.account_region.rect, PROFILE.period_region.rect}
    assert spy, "nothing was read"
    assert all(clip is not None for clip in spy)
    assert all(pymupdf.Rect(clip) in allowed for clip in spy)


def test_customer_name_and_cnpj_never_come_out(statement):
    with open_sample("itau_v1.pdf") as doc:
        values = [extract.extract_account(doc, PROFILE), extract.extract_period(doc, PROFILE)]
    text = repr(values)
    assert statement.company not in text
    assert statement.company_cnpj not in text
    for word in statement.company.split():
        assert word not in text


# table rows


@pytest.fixture(scope="module")
def rows():
    with open_sample("itau_v1.pdf") as doc:
        return extract.extract_rows(doc, PROFILE)


def of_kind(rows, kind):
    return [r for r in rows if r.kind == kind]


def test_transactions_match_what_the_generator_wrote(rows, statement):
    got = [(r.date, r.description, r.value) for r in of_kind(rows, extract.TRANSACTION)]
    want = [(t.day.strftime("%d/%m/%Y"), t.description, generate.brl(t.amount)) for t in statement.transactions()]
    assert got == want


def test_long_description_is_joined(rows):
    # it wraps into three lines in the sample, above, on and below the date
    long = [r for r in rows if "EMBALAGENS" in r.description]
    assert [r.description for r in long] == ["PAGAMENTO DE BOLETO FORNECEDOR DE EMBALAGENS ESPERANCA"]


def test_balances_are_kept_apart(rows, statement):
    opening = of_kind(rows, extract.OPENING)
    assert [(r.date, r.balance, r.value) for r in opening] == [
        (statement.opening_day.strftime("%d/%m/%Y"), generate.brl(statement.opening_balance), None),
    ]
    day_balances = of_kind(rows, extract.DAY_BALANCE)
    assert len(day_balances) == len(statement.days)
    assert day_balances[-1].balance == generate.brl(statement.closing_balance())
    assert all(r.value is None for r in day_balances)
    assert of_kind(rows, extract.OTHER) == []


def test_rows_keep_pdf_order_and_page(rows):
    pages = [r.page for r in rows]
    assert pages == sorted(pages)
    assert Counter(pages).keys() == {1, 2, 3}
    trap = next(r for r in rows if "nubank.com.br" in r.description)
    first_on_page_two = next(r for r in rows if r.page == 2)
    assert trap == first_on_page_two


def test_third_party_columns_never_show_up(rows, statement):
    text = " ".join(f"{r.date} {r.description} {r.value} {r.balance}" for r in rows)
    for t in statement.transactions():
        if t.counterparty_id:
            assert t.counterparty_id not in text
        if t.counterparty:
            assert t.counterparty not in text


def test_text_under_the_table_is_left_out(rows):
    text = " ".join(r.description for r in rows)
    assert "Os saldos acima" not in text
    assert "Ouvidoria" not in text
    assert "Atualizado" not in text
    # the date of Atualizado em sits inside the date column but does not start a row
    assert "01/12/2026" not in {r.date for r in rows}


def test_rows_read_only_the_column_regions(spy):
    with open_sample("itau_v1.pdf") as doc:
        extract.extract_rows(doc, PROFILE)
        allowed = {
            PROFILE.table_region(c.name, page.number, page.rect.height).rect
            for page in doc for c in PROFILE.columns
        }
    assert spy and all(clip is not None and pymupdf.Rect(clip) in allowed for clip in spy)


def test_row_without_money_is_not_a_row():
    # a date cell alone, like a date written at the left of a note, starts nothing
    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)
    page.insert_text((35, 300), "05/11/2026", fontsize=9)
    page.insert_text((91, 300), "NOTA SEM VALOR", fontsize=9)
    assert extract.extract_rows(doc, PROFILE) == []


def test_unknown_label_with_only_a_balance_is_other():
    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)
    page.insert_text((35, 300), "05/11/2026", fontsize=9)
    page.insert_text((91, 300), "SALDO BLOQUEADO", fontsize=9)
    page.insert_text((520, 300), "100,00", fontsize=9)
    rows = extract.extract_rows(doc, PROFILE)
    assert [(r.kind, r.balance) for r in rows] == [(extract.OTHER, "100,00")]


def test_extraction_is_deterministic():
    with open_sample("itau_v1.pdf") as doc:
        first = extract.extract_rows(doc, PROFILE)
        second = extract.extract_rows(doc, PROFILE)
    assert first == second
