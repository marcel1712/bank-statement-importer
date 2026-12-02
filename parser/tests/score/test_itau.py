from dataclasses import replace

import pytest

from parser import reader
from parser.features import Features, features_from_pdf
from parser.samples import generate
from parser.score import base, itau


def load(name):
    with reader.open_pdf(generate.SAMPLES_DIR / f"{name}.pdf") as opened:
        return features_from_pdf(opened.doc)


@pytest.fixture(scope="module")
def samples():
    return {name: load(name) for name in ("itau_v1", "itau_v2", "nubank_v1", "unknown_bank", "ambiguous")}


def test_itau_v1_sample(samples):
    result = itau.detect(samples["itau_v1"])
    assert result.bank == "itau"
    assert result.version == "v1"
    assert result.score >= base.MIN_SCORE
    assert result.matched == (
        "title:Lançamentos",
        "producer:openhtmltopdf.com",
        "account:agencia 9999 conta 9999999-9",
        "titles:Data Lançamentos Razão Social CNPJ/CPF Valor (R$) Saldo (R$)",
    )


def test_itau_v2_sample(samples):
    result = itau.detect(samples["itau_v2"])
    assert result.version == "v2"
    assert result.score >= base.MIN_SCORE
    assert "header_line:extrato mensal" in result.matched
    assert "titles:data descrição entradas R$ saídas R$ saldo R$" in result.matched


@pytest.mark.parametrize("name", ["nubank_v1", "unknown_bank", "ambiguous"])
def test_other_samples_score_low(samples, name):
    result = itau.detect(samples[name])
    assert result.score < base.MIN_SCORE
    # nubank and ambiguous share only the producer, which counts almost nothing
    assert round(result.score, 6) <= base.WEIGHTS[base.PRODUCER]


def test_nubank_with_an_itau_pix_still_scores_low(samples):
    # the trap is in the nubank body and must not move the itau score
    features = samples["nubank_v1"]
    assert any("itau.com.br" in text for text in features.weak_body_text)
    assert itau.detect(features).score < base.MIN_SCORE


def test_itau_font_raises_v1(samples):
    # synthetic pdfs cannot embed ItauDisplay, so the real font is added by hand
    without = itau.detect(samples["itau_v1"])
    with_font = itau.detect(replace(samples["itau_v1"], fonts=("ItauDisplay-Regular",)))
    assert with_font.version == "v1"
    assert with_font.score > without.score
    assert "font:ItauDisplay" in with_font.matched


def test_itau_font_alone_is_not_enough():
    result = itau.detect(Features(fonts=("ItauDisplay-Regular",)))
    assert result.score == pytest.approx(base.WEIGHTS[base.FONT])
    assert result.score < base.MIN_SCORE


def test_v2_font_and_header_by_hand():
    features = Features(fonts=("POSTP_Novo_ExtCons", "MyriadPro-SemiCn"), header_text=("extrato mensal",))
    result = itau.detect(features)
    assert result.version == "v2"
    assert result.score >= base.MIN_SCORE


def test_v1_with_v2_header_is_still_v1(samples):
    # the stronger version wins, so a stray header line cannot flip the version
    features = replace(samples["itau_v1"], header_text=samples["itau_v1"].header_text + ("extrato mensal",))
    assert itau.detect(features).version == "v1"


def test_detection_is_deterministic(samples):
    assert itau.detect(samples["itau_v1"]) == itau.detect(samples["itau_v1"])


def test_v2_header_needs_the_exact_line():
    # Bradesco prints Extrato Mensal / Por Período, which is not the Itaú line
    bradesco_like = Features(header_text=("extrato mensal / por periodo",))
    assert itau.detect(bradesco_like).score == 0.0
