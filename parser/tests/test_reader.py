import hashlib

import pymupdf
import pytest

from parser import reader, status
from parser.samples.generate import SAMPLES_DIR


def sample(name):
    return SAMPLES_DIR / name


@pytest.mark.parametrize("name, pages", [
    ("itau_v1.pdf", 3),
    ("itau_v2.pdf", 3),
    ("nubank_v1.pdf", 2),
    ("unknown_bank.pdf", 1),
    ("ambiguous.pdf", 1),
])
def test_readable_samples_open(name, pages):
    with reader.open_pdf(sample(name)) as opened:
        assert opened.ok
        assert opened.status is None
        assert opened.message is None
        assert opened.pages == pages
        assert opened.doc.page_count == pages


@pytest.mark.parametrize("name, code, pages", [
    ("scanned.pdf", status.NO_TEXT_LAYER, 1),
    ("encrypted.pdf", status.ENCRYPTED, 0),
    ("invalid.pdf", status.INVALID_PDF, 0),
])
def test_known_failures_become_status(name, code, pages):
    opened = reader.open_pdf(sample(name))
    assert not opened.ok
    assert opened.status == code
    assert opened.message == reader.MESSAGES[code]
    assert opened.pages == pages
    assert opened.doc is None


def test_sha256_is_from_the_file_bytes():
    path = sample("itau_v1.pdf")
    with reader.open_pdf(path) as opened:
        assert opened.sha256 == hashlib.sha256(path.read_bytes()).hexdigest()


def test_sha256_is_there_even_when_the_file_fails():
    path = sample("invalid.pdf")
    assert reader.open_pdf(path).sha256 == hashlib.sha256(path.read_bytes()).hexdigest()


def test_empty_file_is_invalid(tmp_path):
    path = tmp_path / "empty.pdf"
    path.write_bytes(b"")
    assert reader.open_pdf(path).status == status.INVALID_PDF


def test_truncated_file_is_invalid(tmp_path, capfd):
    # mupdf can repair half a file and open it with missing rows, so we refuse it
    data = sample("itau_v1.pdf").read_bytes()
    path = tmp_path / "half.pdf"
    path.write_bytes(data[: len(data) // 2])
    assert reader.open_pdf(path).status == status.INVALID_PDF
    # and the repair warnings from mupdf never reach stderr
    assert capfd.readouterr().err == ""


def test_messages_never_carry_the_path(tmp_path):
    path = tmp_path / "Extrato FULANO 1234.pdf"
    path.write_bytes(b"not a pdf")
    opened = reader.open_pdf(path)
    assert "FULANO" not in opened.message
    assert "1234" not in opened.message


def test_missing_file_is_an_error_of_the_caller(tmp_path):
    with pytest.raises(FileNotFoundError):
        reader.open_pdf(tmp_path / "missing.pdf")


def test_document_is_closed_after_the_with_block():
    with reader.open_pdf(sample("itau_v1.pdf")) as opened:
        doc = opened.doc
    assert opened.doc is None
    assert doc.is_closed


# read_layout


@pytest.fixture(scope="module")
def layouts():
    result = {}
    for name in ("itau_v1", "itau_v2", "nubank_v1", "unknown_bank", "ambiguous"):
        with reader.open_pdf(sample(f"{name}.pdf")) as opened:
            result[name] = reader.read_layout(opened.doc)
    return result


def texts(lines):
    return [line.text for line in lines]


def test_itau_v1_header_only_on_page_one(layouts):
    layout = layouts["itau_v1"]
    header = layout.zone(reader.HEADER)
    assert {line.page for line in header} == {0}
    assert any("Agência" in text for text in texts(header))
    assert layout.zone(reader.FOOTER) == []


def test_itau_v1_top_of_continuation_page_is_body(layouts):
    # the pix with another bank name sits in the top 15 percent of page 2
    trap = next(line for line in layouts["itau_v1"].lines if "nubank.com.br" in line.text)
    assert trap.page == 1
    assert trap.top < 0.15 * 842
    assert trap.zone == reader.BODY


def test_itau_v1_title_row(layouts):
    assert layouts["itau_v1"].title_rows == [
        (0, "Data Lançamentos Razão Social CNPJ/CPF Valor (R$) Saldo (R$)"),
    ]


def test_nubank_header_is_repeated_even_when_it_moves(layouts):
    header = layouts["nubank_v1"].zone(reader.HEADER)
    assert {line.page for line in header} == {0, 1}
    assert all(line.repeated for line in header)
    assert sum("PADARIA" in text for text in texts(header)) == 2


def test_nubank_footer_on_page_one_is_trusted(layouts):
    footer = layouts["nubank_v1"].zone(reader.FOOTER)
    assert any("ouvidoria@nubank.com.br" in text for text in texts(footer))
    assert {line.page for line in footer} == {0}


def test_nubank_traps_stay_in_the_body(layouts):
    traps = [line for line in layouts["nubank_v1"].lines if "itau.com.br" in line.text]
    assert [line.page for line in traps] == [0, 1]
    assert all(line.zone == reader.BODY for line in traps)


def test_nubank_closing_note_is_not_a_title_row(layouts):
    assert layouts["nubank_v1"].title_rows == []


def test_itau_v2_template_lines(layouts):
    layout = layouts["itau_v2"]
    header = texts(layout.zone(reader.HEADER))
    pages = len(layout.page_sizes)
    assert header.count("extrato mensal") == pages
    footer = layout.zone(reader.FOOTER)
    control = [line for line in footer if line.text.startswith("000123")]
    assert len(control) == pages and all(line.repeated for line in control)
    # this one is only on page 1, and the repeated control line next to it has a date
    assert any(text.startswith("Extrato disponível") for text in texts(footer))


def test_single_page_has_nothing_repeated(layouts):
    layout = layouts["unknown_bank"]
    assert not any(line.repeated for line in layout.lines)
    assert "Banco Exemplo S.A." in texts(layout.zone(reader.HEADER))
    assert any(text.startswith("Banco Exemplo S.A. |") for text in texts(layout.zone(reader.FOOTER)))


def test_ambiguous_bank_names_only_in_the_body(layouts):
    named = [line for line in layouts["ambiguous"].lines
             if "itau" in line.text.lower() or "nubank" in line.text.lower()]
    assert len(named) == 4
    assert all(line.zone == reader.BODY for line in named)


def test_layout_metadata_and_fonts(layouts):
    layout = layouts["itau_v1"]
    assert layout.metadata == {
        "format": "PDF 1.7",
        "producer": "openhtmltopdf.com",
        "creator": "",
        "title": "Lançamentos",
    }
    assert layout.fonts == ["Helvetica"]
    assert layout.page_sizes == [(595, 842)] * 3


def make_doc(draw, metadata=None):
    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)
    draw(page)
    if metadata:
        doc.set_metadata(metadata)
    return doc


def test_metadata_leaves_out_personal_fields():
    doc = make_doc(lambda p: p.insert_text((40, 40), "Extrato"),
                   {"author": "FULANO", "subject": "Conta do FULANO", "keywords": "FULANO", "producer": "X"})
    layout = reader.read_layout(doc)
    assert set(layout.metadata) == {"format", "producer", "creator", "title"}
    assert "FULANO" not in str(layout.metadata)


def test_header_cap_is_a_percentage_of_the_page():
    # a line at 20 percent of the height is never header, even above the table
    doc = make_doc(lambda p: p.insert_text((40, 170), "Extrato de Conta Corrente"))
    assert reader.read_layout(doc).lines[0].zone == reader.BODY


def test_wrapped_description_in_footer_zone_is_body():
    # the second line of a description has no date or money, but it hugs the row above
    def draw(page):
        page.insert_text((40, 790), "05/11/2026")
        page.insert_text((100, 790), "PIX RECEBIDO")
        page.insert_text((470, 790), "230,00")
        page.insert_text((100, 801), "itau.com.br/empresas")
        page.insert_text((40, 830), "Ouvidoria 0800 000 0000")
    layout = reader.read_layout(make_doc(draw))
    zones = {line.text: line.zone for line in layout.lines}
    assert zones["itau.com.br/empresas"] == reader.BODY
    assert zones["Ouvidoria 0800 000 0000"] == reader.FOOTER


def test_font_subset_prefix_is_removed():
    assert reader.font_name("ABCDEF+MyriadPro-SemiCn") == "MyriadPro-SemiCn"
    assert reader.font_name("Helvetica") == "Helvetica"
