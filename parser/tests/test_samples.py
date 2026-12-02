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


def stable(paths):
    return [p for p in paths if p.name not in generate.WRITE_ONCE]


def test_generator_is_deterministic(tmp_path):
    first = stable(generate.write_samples(tmp_path / "a"))
    second = stable(generate.write_samples(tmp_path / "b"))
    assert [p.name for p in first] == [p.name for p in second]
    for a, b in zip(first, second):
        assert a.read_bytes() == b.read_bytes(), a.name


def test_committed_samples_match_generator(tmp_path):
    # if this fails run python -m parser.samples.generate and commit the new pdfs
    for path in stable(generate.write_samples(tmp_path)):
        assert path.read_bytes() == (generate.SAMPLES_DIR / path.name).read_bytes(), path.name


def test_every_sample_is_committed():
    for name in generate.SAMPLES:
        assert (generate.SAMPLES_DIR / name).exists(), name


def test_write_once_sample_is_not_rewritten(tmp_path):
    generate.write_samples(tmp_path)
    before = (tmp_path / "encrypted.pdf").read_bytes()
    generate.write_samples(tmp_path)
    assert (tmp_path / "encrypted.pdf").read_bytes() == before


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


def open_sample(name):
    return pymupdf.open(generate.SAMPLES_DIR / name)


def rows_of(page):
    # words grouped by their rounded top, in reading order
    rows = {}
    for w in page.get_text("words"):
        rows.setdefault(round(w[1]), []).append(w)
    return [(y, " ".join(w[4] for w in sorted(rows[y], key=lambda w: w[0]))) for y in sorted(rows)]


def test_nubank_shares_the_itau_producer():
    with open_sample("nubank_v1.pdf") as nubank, open_sample("itau_v1.pdf") as itau:
        assert nubank.metadata["producer"] == itau.metadata["producer"]
        assert nubank.page_count == 2


def test_nubank_footer_only_on_page_one():
    with open_sample("nubank_v1.pdf") as doc:
        bottom = 0.9 * doc[0].rect.height
        footer = [text for y, text in rows_of(doc[0]) if y >= bottom]
        assert any("ouvidoria@nubank.com.br" in text for text in footer)
        assert "ouvidoria@nubank.com.br" not in doc[1].get_text()


def test_nubank_header_moves_between_pages():
    # same header text, different height, so a strict repeated block check misses it
    with open_sample("nubank_v1.pdf") as doc:
        tops = [next(y for y, text in rows_of(page) if "PADARIA" in text) for page in doc]
        assert tops[0] - tops[1] == 6


def test_nubank_has_no_column_title_row(capsys):
    assert inspect_layout.main([str(generate.SAMPLES_DIR / "nubank_v1.pdf")]) == 0
    out = capsys.readouterr().out
    candidates = out.split("== column title candidates")[1].split("==")[0]
    assert "Data" not in candidates
    assert "Valor" not in candidates


def test_nubank_trap_in_body_and_at_top_of_page_two():
    with open_sample("nubank_v1.pdf") as doc:
        height = doc[0].rect.height
        page_one = [y for y, text in rows_of(doc[0]) if "itau.com.br/empresas" in text]
        assert len(page_one) == 1
        assert 0.15 * height < page_one[0] < 0.9 * height

        # first row under the repeated header of page 2
        header_bottom = max(y for y, text in rows_of(doc[1]) if "123456789-0" in text)
        first_y, first_text = next((y, t) for y, t in rows_of(doc[1]) if y > header_bottom)
        assert "itau.com.br/empresas" in first_text
        assert first_y < 0.15 * height


def test_itau_v2_structure(capsys):
    with open_sample("itau_v2.pdf") as doc:
        assert doc.metadata["creator"] == "eStatements"
        assert doc.metadata["producer"] == "PDF Export"
        for page in doc:
            top = " ".join(text for y, text in rows_of(page) if y < 0.15 * page.rect.height)
            assert "extrato mensal" in top
            assert "ag 1234 cc 56789-0" in top
    assert inspect_layout.main([str(generate.SAMPLES_DIR / "itau_v2.pdf")]) == 0
    assert "data descrição entradas R$ saídas R$ saldo R$" in capsys.readouterr().out


def test_unknown_bank_has_no_known_bank_names():
    with open_sample("unknown_bank.pdf") as doc:
        text = (doc[0].get_text() + str(doc.metadata)).lower()
        for name in ("itau", "itaú", "nubank", "nu pagamentos"):
            assert name not in text
        assert "Banco Exemplo S.A." in doc[0].get_text()


def test_ambiguous_names_only_in_the_body():
    with open_sample("ambiguous.pdf") as doc:
        assert doc.metadata["producer"] == "openhtmltopdf.com"
        page = doc[0]
        height = page.rect.height
        named = [y for y, text in rows_of(page) if "itau" in text.lower() or "nubank" in text.lower()]
        assert len(named) == 4
        assert all(0.15 * height < y < 0.9 * height for y in named)
        assert "Agência" not in page.get_text()


def test_scanned_has_no_text_layer():
    with open_sample("scanned.pdf") as doc:
        assert all(not page.get_text().strip() for page in doc)
        assert len(doc[0].get_images()) == 1


def test_encrypted_needs_a_password():
    with open_sample("encrypted.pdf") as doc:
        assert doc.needs_pass
        assert doc.authenticate(generate.ENCRYPTED_PASSWORD)
        assert "Banco Exemplo S.A." in doc[0].get_text()


def test_invalid_is_not_a_pdf():
    with pytest.raises(Exception):
        pymupdf.open(generate.SAMPLES_DIR / "invalid.pdf")


def test_money_format():
    assert generate.brl(Decimal("1234.5")) == "1.234,50"
    assert generate.brl(Decimal("-45")) == "-45,00"
    assert generate.brl(Decimal("1000000.01")) == "1.000.000,01"
    assert generate.brl(Decimal("0.07")) == "0,07"
