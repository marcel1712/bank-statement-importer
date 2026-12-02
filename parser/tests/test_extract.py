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
