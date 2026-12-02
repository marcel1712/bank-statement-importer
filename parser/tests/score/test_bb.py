from dataclasses import replace

import pytest

from parser import reader
from parser.features import Features, features_from_pdf
from parser.samples import generate
from parser.score import base, bb, itau, nubank

NAMES = ("bb_v1", "bb_v2", "itau_v1", "itau_v2", "nubank_v1", "unknown_bank", "ambiguous")


def load(name):
    with reader.open_pdf(generate.SAMPLES_DIR / f"{name}.pdf") as opened:
        return features_from_pdf(opened.doc)


@pytest.fixture(scope="module")
def samples():
    return {name: load(name) for name in NAMES}


def test_bb_v1_sample(samples):
    result = bb.detect(samples["bb_v1"])
    assert (result.bank, result.version) == ("bb", "v1")
    assert result.score >= base.MIN_SCORE
    assert result.matched == (
        "title:Banco do Brasil",
        "header:banco do brasil",
        "header:consultas - extrato de conta corrente",
        "titles:Ag. origem Lote Histórico Documento Valor R$ Saldo",
    )


def test_bb_v2_sample(samples):
    result = bb.detect(samples["bb_v2"])
    assert (result.bank, result.version) == ("bb", "v2")
    assert result.score >= base.MIN_SCORE
    assert "titles:Dia Lote Documento Histórico Valor" in result.matched
    assert "account:agencia: 999-9 conta: 99999-9" in result.matched


@pytest.mark.parametrize("name", ["itau_v1", "itau_v2", "nubank_v1", "ambiguous"])
def test_other_banks_score_zero(samples, name):
    assert bb.detect(samples[name]).score == 0.0


def test_generic_title_alone_stays_below_the_minimum(samples):
    # the unknown bank sample also opens with Extrato de Conta Corrente
    result = bb.detect(samples["unknown_bank"])
    assert result.matched == ("header_line:extrato de conta corrente",)
    assert result.score < base.MIN_SCORE


@pytest.mark.parametrize("name", ["bb_v1", "bb_v2"])
def test_other_detectors_stay_out_of_bb(samples, name):
    assert itau.detect(samples[name]).score == 0.0
    assert nubank.detect(samples[name]).score == 0.0


def test_bank_name_in_a_description_does_not_count():
    features = Features(weak_body_text=("pix recebido banco do brasil", "ouvidoria bb"))
    assert bb.detect(features).score == 0.0


def test_ombudsman_footer_and_title_row_without_header(samples):
    # the iText download has no page title, the ombudsman footer stands in for it
    features = replace(samples["bb_v1"], metadata={}, header_text=("consultas - extrato de conta corrente",),
                       footer_text=("central de atendimento bb - sac 9999 999 9999 ouvidoria bb 9999 999 9999",))
    result = bb.detect(features)
    assert result.version == "v1"
    assert "footer:ouvidoria bb" in result.matched
    assert result.score >= base.MIN_SCORE


def test_bank_signals_without_a_known_layout_are_unsupported():
    features = Features(metadata={"title": "banco do brasil"}, header_text=("banco do brasil",),
                        footer_text=("ouvidoria bb 9999 999 9999",))
    result = bb.detect(features)
    assert result.score >= base.MIN_SCORE
    assert result.version is None


def test_detection_is_deterministic(samples):
    assert bb.detect(samples["bb_v1"]) == bb.detect(samples["bb_v1"])
