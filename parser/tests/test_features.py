import re
from dataclasses import astuple

import pytest

from parser import features, reader
from parser.samples import generate

SAMPLES = ("itau_v1", "itau_v2", "nubank_v1", "unknown_bank", "ambiguous")


def load(name):
    with reader.open_pdf(generate.SAMPLES_DIR / f"{name}.pdf") as opened:
        return features.features_from_pdf(opened.doc)


@pytest.fixture(scope="module")
def all_features():
    return {name: load(name) for name in SAMPLES}


def all_strings(value):
    # every string inside the features, so the privacy tests can scan them all
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for v in value.values():
            yield from all_strings(v)
    elif isinstance(value, (tuple, list)):
        for v in value:
            yield from all_strings(v)


def test_itau_v1_has_no_agency_account_or_values(all_features):
    statement = generate.itau_v1()
    secrets = [statement.agency, statement.account, statement.company_cnpj, "5678901", "1234"]
    secrets += [generate.brl(abs(t.amount)) for t in statement.transactions()]
    secrets += [generate.brl(statement.opening_balance), generate.brl(statement.closing_balance())]
    text = " ".join(all_strings(astuple(all_features["itau_v1"])))
    for secret in secrets:
        assert secret not in text


@pytest.mark.parametrize("name", SAMPLES)
def test_only_nines_left_outside_metadata(all_features, name):
    f = all_features[name]
    zones = (f.header_text, f.footer_text, f.repeated_text, f.column_titles, f.weak_body_text)
    for text in all_strings(zones):
        assert not re.search(r"[0-8]", text), text


def test_itau_v1_evidence(all_features):
    f = all_features["itau_v1"]
    assert f.page_count == 3
    assert f.page_size == (595, 842)
    assert f.metadata["producer"] == "openhtmltopdf.com"
    assert f.metadata["title"] == "lancamentos"
    assert f.column_titles == ("data lancamentos razao social cnpj/cpf valor (r$) saldo (r$)",)
    assert f.account_shape == "agencia 9999 conta 9999999-9"
    assert f.has_account_line
    assert f.footer_text == ()


def test_itau_v1_trap_is_only_weak_evidence(all_features):
    f = all_features["itau_v1"]
    assert any("nubank.com.br" in text for text in f.weak_body_text)
    edges = f.header_text + f.footer_text + f.repeated_text
    assert not any("nubank" in text for text in edges)


def test_itau_v2_evidence(all_features):
    f = all_features["itau_v2"]
    assert f.metadata["creator"] == "estatements"
    assert f.metadata["producer"] == "pdf export"
    assert f.account_shape == "ag 9999 cc 99999-9"
    assert "extrato mensal" in f.header_text
    assert "data descricao entradas r$ saidas r$ saldo r$" in f.column_titles


def test_nubank_evidence(all_features):
    f = all_features["nubank_v1"]
    assert f.account_shape == "agencia 9999 conta 999999999-9"
    assert f.column_titles == ()
    assert any("ouvidoria@nubank.com.br" in text for text in f.footer_text)
    assert "padaria ficticia do bairro ltda" in f.repeated_text


def test_nubank_traps_are_only_weak_evidence(all_features):
    f = all_features["nubank_v1"]
    assert sum("itau.com.br/empresas" in text for text in f.weak_body_text) == 1
    edges = f.header_text + f.footer_text + f.repeated_text
    assert not any("itau" in text for text in edges)


def test_unknown_bank_account_line_in_body(all_features):
    # it shares a row with a period full of dates, so it is not trusted
    f = all_features["unknown_bank"]
    assert f.account_shape is None
    assert f.body_account_shape == "agencia: 9999 conta: 99999-9"
    assert "banco exemplo s.a." in f.header_text


def test_ambiguous_has_almost_no_evidence(all_features):
    f = all_features["ambiguous"]
    assert f.account_shape is None
    assert f.column_titles == ()
    assert f.footer_text == ()
    assert f.metadata["producer"] == "openhtmltopdf.com"


def test_mask():
    assert features.mask("Agência 1234 Conta 5678901-2") == "agencia 9999 conta 9999999-9"
    assert features.mask("Saldo  R$ 1.250,50") == "saldo r$ <money>"
    assert features.mask("  SALDO TOTAL DISPONÍVEL DIA  ") == "saldo total disponivel dia"


@pytest.mark.parametrize("name", SAMPLES)
def test_features_are_deterministic(name):
    assert load(name) == load(name)


def test_features_can_be_built_by_hand():
    f = features.Features(fonts=("ItauDisplay-Regular",), metadata={"producer": "openhtmltopdf.com"})
    assert f.fonts == ("ItauDisplay-Regular",)
    assert f.header_text == ()
    assert f.account_shape is None
    assert not f.has_account_line
