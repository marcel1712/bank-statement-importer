from dataclasses import replace

import pytest

from parser import reader
from parser.features import Features, features_from_pdf
from parser.samples import generate
from parser.score import base, itau, nubank


def load(name):
    with reader.open_pdf(generate.SAMPLES_DIR / f"{name}.pdf") as opened:
        return features_from_pdf(opened.doc)


@pytest.fixture(scope="module")
def samples():
    return {name: load(name) for name in ("nubank_v1", "itau_v1", "itau_v2", "unknown_bank", "ambiguous")}


def test_nubank_v1_sample(samples):
    result = nubank.detect(samples["nubank_v1"])
    assert result.bank == "nubank"
    assert result.version == "v1"
    assert result.score >= base.MIN_SCORE
    assert result.matched == (
        "producer:openhtmltopdf.com",
        "footer:extrato gerado dia",
        "footer:ouvidoria@nubank.com.br",
        "account:agencia 9999 conta 999999999-9",
    )


@pytest.mark.parametrize("name", ["itau_v1", "itau_v2", "unknown_bank", "ambiguous"])
def test_other_samples_score_low(samples, name):
    result = nubank.detect(samples[name])
    assert result.score < base.MIN_SCORE
    assert round(result.score, 6) <= base.WEIGHTS[base.PRODUCER]


def test_itau_with_a_nubank_pix_still_scores_low(samples):
    # the itau sample has PIX RECEBIDO nubank.com.br at the top of page 2
    features = samples["itau_v1"]
    assert any("nubank.com.br" in text for text in features.weak_body_text)
    assert nubank.detect(features).score < base.MIN_SCORE


def test_ombudsman_address_in_the_body_does_not_count():
    # someone can paste the address in a description, only the trusted footer counts
    features = Features(weak_body_text=("pix enviado ouvidoria@nubank.com.br",))
    assert nubank.detect(features).score == 0.0


def test_graphik_font_raises_the_score(samples):
    # synthetic pdfs cannot embed Graphik, so the real fonts are added by hand
    without = nubank.detect(samples["nubank_v1"])
    with_font = nubank.detect(replace(samples["nubank_v1"], fonts=("Graphik-Regular", "GraphikApp-Semibold")))
    assert with_font.score > without.score
    assert "font:Graphik" in with_font.matched


def test_bank_signals_without_the_v1_layout_are_unsupported():
    # font and ombudsman footer say nubank, but nothing of the v1 layout is there
    features = Features(fonts=("Graphik-Regular",), footer_text=("ouvidoria@nubank.com.br",))
    result = nubank.detect(features)
    assert result.score >= base.MIN_SCORE
    assert result.version is None


def test_shared_producer_does_not_tip_the_balance(samples):
    # same producer in both samples, each detector still wins its own file by far
    for name, own, other in (("nubank_v1", nubank, itau), ("itau_v1", itau, nubank)):
        assert own.detect(samples[name]).score - other.detect(samples[name]).score > 0.5


def test_detection_is_deterministic(samples):
    assert nubank.detect(samples["nubank_v1"]) == nubank.detect(samples["nubank_v1"])
