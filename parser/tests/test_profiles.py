import pymupdf
import pytest

from parser import patterns
from parser.profiles import base, get_profile
from parser.samples import generate

PROFILE = get_profile("itau", "v1")


@pytest.fixture(scope="module")
def doc():
    with pymupdf.open(generate.SAMPLES_DIR / "itau_v1.pdf") as opened:
        yield opened


@pytest.fixture(scope="module")
def statement():
    return generate.itau_v1()


def test_get_profile():
    assert PROFILE.bank == "itau"
    assert PROFILE.version == "v1"


@pytest.mark.parametrize("bank, version", [("itau", "v2"), ("nubank", "v1"), ("bb", "v1"), ("itau", "v9")])
def test_banks_without_profile(bank, version):
    assert get_profile(bank, version) is None


def test_columns_are_ordered_and_do_not_overlap():
    columns = PROFILE.columns
    assert [c.name for c in columns] == [base.DATE, base.DESCRIPTION, base.VALUE, base.BALANCE]
    for left, right in zip(columns, columns[1:]):
        assert left.x1 <= right.x0


def test_description_stops_before_razao_social():
    # measured on the real layout, razão social starts at 227.6
    assert PROFILE.column(base.DESCRIPTION).x1 < 227.6


def test_regions_fit_the_page():
    width, height = PROFILE.page_size
    regions = [PROFILE.account_region, PROFILE.period_region]
    regions += [PROFILE.table_region(c.name, 0, height) for c in PROFILE.columns]
    for region in regions:
        assert 0 <= region.x0 < region.x1 <= width
        assert 0 <= region.y0 < region.y1 <= height


def test_labels_are_folded():
    for label in PROFILE.opening_labels + PROFILE.day_balance_labels + PROFILE.closing_labels:
        assert label == patterns.fold(label)


def test_account_region_has_only_the_account(doc, statement):
    text = doc[0].get_text("text", clip=PROFILE.account_region.rect)
    match = patterns.find_account(text)
    assert (match.agency, match.number) == (statement.agency, statement.account)
    # the customer name and CNPJ on the same line stay outside
    assert statement.company not in text
    assert statement.company_cnpj not in text


def test_period_region_has_only_the_period(doc, statement):
    text = doc[0].get_text("text", clip=PROFILE.period_region.rect)
    assert patterns.find_period(text) == (statement.period_start, statement.period_end)
    # the summary block above it has balance and limit values
    assert not patterns.has_money(text)


def test_title_cells_fall_in_the_right_columns(doc):
    # each title is a word on the title row, right aligned titles use their right edge
    words = [w for w in doc[0].get_text("words") if 200 < w[1] < PROFILE.table_top_first_page]
    left = {w[4]: w[0] for w in words}
    right = {w[4]: w[2] for w in words}
    assert PROFILE.column(base.DATE).contains_x(left["Data"])
    assert PROFILE.column(base.DESCRIPTION).contains_x(left["Lançamentos"])
    assert PROFILE.column(base.VALUE).contains_x(right["Valor"] - 1)
    assert PROFILE.column(base.BALANCE).contains_x(right["Saldo"] - 1)
    for third_party in ("Razão", "CNPJ/CPF"):
        assert not any(c.contains_x(left[third_party]) for c in PROFILE.columns)


def test_columns_never_see_third_party_data(doc, statement):
    # razão social and CNPJ/CPF are filled with invented data in the sample to prove this
    secrets = {t.counterparty_id for t in statement.transactions() if t.counterparty_id}
    names = {word for t in statement.transactions() for word in t.counterparty.split()}
    names -= {word for t in statement.transactions() for word in t.description.split()}
    for page in doc:
        for column in PROFILE.columns:
            region = PROFILE.table_region(column.name, page.number, page.rect.height)
            words = {w[4] for w in page.get_text("words", clip=region.rect)}
            assert not words & secrets, column.name
            assert not words & names, column.name


def test_values_and_balances_land_in_their_columns(doc, statement):
    values = {generate.brl(t.amount) for t in statement.transactions()}
    found = set()
    for page in doc:
        region = PROFILE.table_region(base.VALUE, page.number, page.rect.height)
        found |= {w[4] for w in page.get_text("words", clip=region.rect)}
    assert values <= found
    last = doc[-1]
    balance = PROFILE.table_region(base.BALANCE, last.number, last.rect.height)
    assert generate.brl(statement.closing_balance()) in {w[4] for w in last.get_text("words", clip=balance.rect)}


def test_dates_under_the_table_do_not_start_a_row(doc):
    # the closing block has Atualizado em dd/mm/yyyy, its date starts far from the date cells
    last = doc[-1]
    region = PROFILE.table_region(base.DATE, last.number, last.rect.height)
    dates = [w for w in last.get_text("words") if patterns.DATE_RE.fullmatch(w[4])]
    cells = [w for w in dates if region.contains_x(w[0]) and w[0] < PROFILE.date_x0_max]
    footer_dates = [w for w in dates if w[0] >= PROFILE.date_x0_max]
    assert cells and footer_dates
    assert all(w[0] < PROFILE.date_x0_max for w in cells)
