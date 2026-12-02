from dataclasses import replace

import pytest

from parser import classify, reader, status
from parser.features import Features, features_from_pdf
from parser.samples import generate
from parser.score import base

SAMPLES = ("itau_v1", "itau_v2", "nubank_v1", "unknown_bank", "ambiguous")


def load(name):
    with reader.open_pdf(generate.SAMPLES_DIR / f"{name}.pdf") as opened:
        return features_from_pdf(opened.doc)


@pytest.fixture(scope="module")
def samples():
    return {name: load(name) for name in SAMPLES}


# the trap, a bank name inside a pix description must never decide the bank

def test_nubank_with_itau_pix_in_body_and_top_of_page_is_nubank(samples):
    features = samples["nubank_v1"]
    # both traps are there, one in the middle of page 1 and one opening page 2
    assert sum("itau.com.br/empresas" in text for text in features.weak_body_text) == 1
    with reader.open_pdf(generate.SAMPLES_DIR / "nubank_v1.pdf") as opened:
        traps = [l for l in reader.read_layout(opened.doc).lines if "itau.com.br" in l.text]
    assert [line.page for line in traps] == [0, 1]
    assert traps[1].top < 0.15 * 842

    result = classify.classify(features)
    assert result.identified
    assert (result.bank, result.version) == ("nubank", "v1")


def test_itau_with_nubank_pix_is_itau_v1(samples):
    result = classify.classify(samples["itau_v1"])
    assert result.identified
    assert (result.bank, result.version) == ("itau", "v1")


def test_itau_v2(samples):
    result = classify.classify(samples["itau_v2"])
    assert (result.status, result.bank, result.version) == (None, "itau", "v2")


@pytest.mark.parametrize("name", ["unknown_bank", "ambiguous"])
def test_unknown_and_ambiguous(samples, name):
    result = classify.classify(samples[name])
    assert result.status == status.UNKNOWN_BANK
    assert result.bank is None
    assert result.version is None


def test_runner_up_is_reported(samples):
    result = classify.classify(samples["itau_v1"])
    assert result.runner_up.bank == "nubank"
    assert result.runner_up.score < base.MIN_SCORE
    assert result.score - result.runner_up.score >= classify.MIN_MARGIN
    assert [r.bank for r in result.results] == ["itau", "nubank", "bb"]


def test_strong_signals_from_two_banks_is_unknown(samples):
    # itau layout with the nubank font and footer, neither side is clearly ahead
    mixed = replace(
        samples["itau_v1"],
        fonts=("Graphik-Regular",),
        footer_text=("ouvidoria@nubank.com.br",),
    )
    result = classify.classify(mixed)
    assert min(r.score for r in result.results[:2]) >= base.MIN_SCORE
    assert result.status == status.UNKNOWN_BANK


def test_below_minimum_is_unknown():
    result = classify.classify(Features(fonts=("ItauDisplay-Regular",)))
    assert result.score < classify.MIN_SCORE
    assert result.status == status.UNKNOWN_BANK


def test_known_bank_without_known_version_is_unsupported():
    features = Features(fonts=("Graphik-Regular",), footer_text=("ouvidoria@nubank.com.br",))
    result = classify.classify(features)
    assert result.status == status.UNSUPPORTED_VERSION
    assert result.bank == "nubank"
    assert result.version is None


def test_no_evidence_at_all():
    result = classify.classify(Features())
    assert result.status == status.UNKNOWN_BANK
    assert result.score == 0.0


def test_tie_keeps_the_detector_order_and_is_unknown():
    same = (base.Rule("a", base.HEADER, lambda f: True),)
    first = base.Detector("first", versions=(("v1", same),))
    second = base.Detector("second", versions=(("v1", same),))
    result = classify.classify(Features(), detectors=(first, second))
    assert [r.bank for r in result.results] == ["first", "second"]
    assert result.status == status.UNKNOWN_BANK


def test_single_detector_has_no_runner_up():
    only = base.Detector("only", versions=(("v1", (base.Rule("a", base.FONT, lambda f: True),
                                                    base.Rule("b", base.COLUMN_TITLES, lambda f: True))),))
    result = classify.classify(Features(), detectors=(only,))
    assert result.runner_up is None
    assert result.identified


@pytest.mark.parametrize("name", SAMPLES)
def test_classification_is_deterministic(samples, name):
    assert classify.classify(samples[name]) == classify.classify(samples[name])
