from collections import Counter
from decimal import Decimal

import pymupdf
import pytest

from parser.samples import generate
from parser.tools import inspect_layout

ITAU_V1_PDF = generate.SAMPLES_DIR / "itau_v1.pdf"


@pytest.fixture(scope="module")
def statement():
    return generate.itau_v1()


@pytest.fixture(scope="module")
def doc():
    with pymupdf.open(ITAU_V1_PDF) as opened:
        yield opened


def test_generator_is_deterministic(tmp_path):
    first = generate.write_samples(tmp_path / "a")
    second = generate.write_samples(tmp_path / "b")
    for a, b in zip(first, second):
        assert a.read_bytes() == b.read_bytes()


def test_committed_sample_matches_generator(tmp_path):
    # if this fails run python -m parser.samples.generate and commit the new pdf
    for path in generate.write_samples(tmp_path):
        assert path.read_bytes() == (generate.SAMPLES_DIR / path.name).read_bytes()


def test_itau_v1_metadata_and_pages(doc):
    assert doc.page_count == 3
    assert doc.metadata["producer"] == "openhtmltopdf.com"
    assert doc.metadata["title"] == "Lançamentos"
    assert (round(doc[0].rect.width), round(doc[0].rect.height)) == (595, 842)


def test_itau_v1_matches_real_structure(capsys):
    assert inspect_layout.main([str(ITAU_V1_PDF)]) == 0
    out = capsys.readouterr().out
    assert "Data Lançamentos Razão Social CNPJ/CPF Valor (R$) Saldo (R$)" in out
    assert "Agência 9999 Conta 9999999-9" in out
    for column in ("date x0=35", "text x0=90", "text x0=230", "text x0=365", "money x1=510", "money x1=560"):
        assert column in out


def test_continuation_page_starts_with_the_trap(doc):
    # the top of page 2 is a transaction with another bank name, not a header
    first_line = sorted(doc[1].get_text("words"), key=lambda w: (round(w[1]), w[0]))
    top_y = round(first_line[0][1])
    top_words = [w[4] for w in first_line if round(w[1]) == top_y]
    assert "nubank.com.br" in top_words
    assert top_y < 0.15 * doc[1].rect.height


def test_balances_add_up(statement, doc):
    closing = statement.closing_balance()
    assert closing == statement.opening_balance + sum(t.amount for t in statement.transactions())
    last_page_text = doc[-1].get_text()
    assert generate.brl(closing) in last_page_text


def test_has_one_same_day_duplicate(statement):
    counts = Counter((t.day, t.description, t.counterparty, t.amount) for t in statement.transactions())
    assert sorted(counts.values())[-1] == 2
    assert sum(1 for n in counts.values() if n == 2) == 1


def test_has_one_wrapped_description(statement):
    width = generate.ITAU_V1["description_width"]
    wrapped = [t for t in statement.transactions() if len(generate.wrap(t.description, width)) > 1]
    assert len(wrapped) == 1


def test_money_format():
    assert generate.brl(Decimal("1234.5")) == "1.234,50"
    assert generate.brl(Decimal("-45")) == "-45,00"
    assert generate.brl(Decimal("1000000.01")) == "1.000.000,01"
    assert generate.brl(Decimal("0.07")) == "0,07"
