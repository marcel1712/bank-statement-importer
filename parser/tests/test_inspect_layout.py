import pymupdf
import pytest

from parser.tools import inspect_layout

# everything here is invented, the point is to check none of it leaks into the output
SECRETS = [
    "FULANO", "BELTRANO", "Rua", "Inventada", "1234", "56789", "123.456.789",
    "MERCADINHO", "SICRANO", "1.234,56", "350,50", "9.999,00",
]


def make_pdf(path, pages=2):
    doc = pymupdf.open()
    for n in range(pages):
        page = doc.new_page(width=595, height=842)
        page.insert_text((40, 40), "Banco Ficticio S.A.", fontsize=14)
        page.insert_text((40, 60), "Extrato de Conta Corrente", fontsize=10)
        page.insert_text((40, 80), "FULANO BELTRANO CPF 123.456.789-00", fontsize=9)
        page.insert_text((40, 95), "Agência: 1234 Conta: 56789-0 Saldo 9.999,00", fontsize=9)
        # each title is its own line, like most pdf writers do
        for x, title in [(40, "Data"), (100, "Descrição"), (460, "Valor"), (520, "Saldo")]:
            page.insert_text((x, 140), title, fontsize=9)
        y = 160
        for desc, value in [("PIX MERCADINHO SICRANO", "1.234,56"), ("TED Rua Inventada", "-350,50"), ("TARIFA", "-12,00")]:
            page.insert_text((40, y), f"0{n + 3}/11", fontsize=9)
            page.insert_text((100, y), desc, fontsize=9)
            # values are right aligned like in a real statement
            width = pymupdf.get_text_length(value, fontsize=9)
            page.insert_text((500 - width, y), value, fontsize=9)
            y += 15
        page.insert_text((40, 800), "Ouvidoria 0800 000 0000", fontsize=8)
    doc.set_metadata({"producer": "FakeWriter 1.2", "title": "Extrato FULANO"})
    doc.save(path)
    doc.close()


@pytest.fixture
def statement(tmp_path):
    path = tmp_path / "fake.pdf"
    make_pdf(path)
    return path


def run(capsys, *args):
    assert inspect_layout.main([str(a) for a in args]) == 0
    return capsys.readouterr().out


def test_output_has_no_sensitive_content(statement, capsys):
    out = run(capsys, statement)
    for secret in SECRETS:
        assert secret not in out


def test_output_keeps_layout_structure(statement, capsys):
    out = run(capsys, statement)
    assert "status: ok" in out
    assert "pages: 2" in out
    assert "page_size: 595 x 842" in out
    assert "producer: FakeWriter 9.9" in out
    assert "title: Extrato ***" in out
    assert "Extrato de Conta Corrente" in out
    assert "Agência: 9999 Conta: 99999-9 Saldo <money>" in out
    assert "*** *** CPF 999.999.999-99" in out
    assert "Data Descrição Valor Saldo" in out
    assert "Ouvidoria 9999 999 9999" in out


def test_header_and_footer_repeat_on_every_page(statement, capsys):
    out = run(capsys, statement)
    repeated = out.split("== repeated on every inspected page")[1].split("==")[0]
    assert "Extrato de Conta Corrente" in repeated
    assert "Ouvidoria" in repeated


def test_body_only_gives_column_positions(statement, capsys):
    out = run(capsys, statement)
    columns = out.split("== body columns")[1]
    assert "date x0=40" in columns
    assert "money x1=" in columns
    assert "text x0=100" in columns


def test_allow_unmasks_a_checked_word(statement, capsys):
    out = run(capsys, statement, "--allow", "Ficticio")
    assert "Banco Ficticio S.A." in out


def test_initials_are_masked_but_sa_stays(tmp_path, capsys):
    path = tmp_path / "initials.pdf"
    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)
    page.insert_text((40, 40), "Banco Ficticio S.A.", fontsize=12)
    page.insert_text((40, 60), "Cliente J. R. Q. W. Inventada", fontsize=9)
    page.insert_text((40, 80), "Codigo B12X", fontsize=9)
    doc.save(path)
    doc.close()

    out = run(capsys, path)
    assert "Banco *** S.A." in out
    assert "Cliente * * * * ***" in out
    for initial in ("J.", "R.", "Q.", "W.", "B99X"):
        assert initial not in out


def test_transaction_rows_in_header_zone_only_show_shape(tmp_path, capsys):
    # the second page starts right away with transactions, like the real Itaú export
    path = tmp_path / "continuation.pdf"
    doc = pymupdf.open()
    first = doc.new_page(width=595, height=842)
    first.insert_text((40, 40), "Extrato de Conta Corrente", fontsize=12)
    second = doc.new_page(width=595, height=842)
    second.insert_text((40, 40), "05/11/2026", fontsize=9)
    second.insert_text((100, 40), "PAGAMENTO DE TARIFA", fontsize=9)
    second.insert_text((100, 51), "CONTA CORRENTE", fontsize=9)
    second.insert_text((470, 40), "-12,00", fontsize=9)
    doc.save(path)
    doc.close()

    out = run(capsys, path)
    assert "<date> <text> <money>" in out
    assert "<text>" in out
    # these words are in the layout vocabulary, so only the shape rule hides them here
    assert "PAGAMENTO DE TARIFA" not in out
    assert "CONTA CORRENTE" not in out
    assert "Extrato de Conta Corrente" in out


def test_invalid_and_encrypted_files(tmp_path, capsys):
    bad = tmp_path / "bad.pdf"
    bad.write_bytes(b"not a pdf at all")
    assert "status: invalid_pdf" in run(capsys, bad)

    locked = tmp_path / "locked.pdf"
    doc = pymupdf.open()
    doc.new_page().insert_text((40, 40), "secret")
    doc.save(locked, encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw="pw", owner_pw="pw")
    doc.close()
    out = run(capsys, locked)
    assert "status: encrypted" in out
    assert "secret" not in out
