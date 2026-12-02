import hashlib

import pytest

from parser import reader, status
from parser.samples.generate import SAMPLES_DIR


def sample(name):
    return SAMPLES_DIR / name


@pytest.mark.parametrize("name, pages", [
    ("itau_v1.pdf", 3),
    ("itau_v2.pdf", 2),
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
