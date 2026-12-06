import json

import pytest

from parser import extract, pipeline, result, status
from parser.samples import generate

KEYS = ["schemaVersion", "parserVersion", "status", "error", "file", "bank",
        "account", "period", "balances", "transactions"]
TRANSACTION_KEYS = ["index", "page", "date", "description", "normalizedDescription",
                    "amount", "type", "occurrence"]
OPTIONAL = ["bank", "account", "period", "balances", "transactions"]


def run(name):
    return pipeline.parse(generate.SAMPLES_DIR / name).result


@pytest.fixture(scope="module")
def results():
    return {name: run(name) for name in generate.SAMPLES}


@pytest.mark.parametrize("name", list(generate.SAMPLES))
def test_every_key_is_always_there_in_contract_order(results, name):
    assert list(results[name]) == KEYS
    assert results[name]["schemaVersion"] == "1.0"
    assert results[name]["parserVersion"] == result.PARSER_VERSION
    # the C# side reads this json, so it has to serialize without custom types
    json.dumps(results[name])


@pytest.mark.parametrize("name", list(generate.SAMPLES))
def test_error_code_matches_status(results, name):
    r = results[name]
    if r["status"] == status.SUCCESS:
        assert r["error"] is None
    else:
        assert list(r["error"]) == ["code", "message"]
        assert r["error"]["code"] == r["status"]
        assert r["error"]["message"]


@pytest.mark.parametrize("name, code", [
    ("itau_v1.pdf", status.SUCCESS),
    ("itau_v2.pdf", status.SUCCESS),
    ("nubank_v1.pdf", status.UNSUPPORTED_VERSION),
    ("unknown_bank.pdf", status.UNKNOWN_BANK),
    ("ambiguous.pdf", status.UNKNOWN_BANK),
    ("scanned.pdf", status.NO_TEXT_LAYER),
    ("encrypted.pdf", status.ENCRYPTED),
    ("invalid.pdf", status.INVALID_PDF),
])
def test_status_per_sample(results, name, code):
    assert results[name]["status"] == code


def test_itau_v1_success(results):
    statement = generate.itau_v1()
    r = results["itau_v1.pdf"]
    assert r["file"]["pages"] == 3
    assert len(r["file"]["sha256"]) == 64
    assert r["bank"] == {"code": "itau", "layoutVersion": "v1", "score": 0.66,
                         "runnerUp": {"code": "nubank", "score": 0.05}}
    assert r["account"] == {"agency": statement.agency, "number": statement.account}
    assert r["period"] == {"start": "2026-11-01", "end": "2026-11-30"}
    assert r["balances"] == {"opening": "15000.00", "closing": "25563.92", "check": "ok"}
    assert len(r["transactions"]) == len(statement.transactions())
    for t in r["transactions"]:
        assert list(t) == TRANSACTION_KEYS
        assert isinstance(t["amount"], str) and not t["amount"].startswith("-")
    assert sorted(t["occurrence"] for t in r["transactions"])[-1] == 2


def test_scores_have_two_decimals(results):
    bank = results["itau_v1.pdf"]["bank"]
    for value in (bank["score"], bank["runnerUp"]["score"]):
        assert value == round(value, 2)


@pytest.mark.parametrize("name, code, version", [
    ("nubank_v1.pdf", "nubank", "v1"),
    ("bb_v1.pdf", "bb", "v1"),
])
def test_unsupported_keeps_the_bank(results, name, code, version):
    r = results[name]
    assert (r["bank"]["code"], r["bank"]["layoutVersion"]) == (code, version)
    for key in ("account", "period", "balances", "transactions"):
        assert r[key] is None


@pytest.mark.parametrize("name", ["unknown_bank.pdf", "ambiguous.pdf", "scanned.pdf", "encrypted.pdf", "invalid.pdf"])
def test_other_failures_have_no_bank(results, name):
    r = results[name]
    for key in OPTIONAL:
        assert r[key] is None
    assert len(r["file"]["sha256"]) == 64


def test_known_bank_without_any_known_version(monkeypatch):
    # nubank font and footer without the v1 layout, classify says the version is unknown
    from parser.features import Features

    monkeypatch.setattr(pipeline, "features_from_pdf",
                        lambda doc: Features(fonts=("Graphik-Regular",), footer_text=("ouvidoria@nubank.com.br",)))
    r = run("itau_v1.pdf")
    assert r["status"] == status.UNSUPPORTED_VERSION
    assert r["bank"]["code"] == "nubank"
    assert r["bank"]["layoutVersion"] is None


def test_missing_account_is_unsupported(monkeypatch):
    # decided with Marcel, a known layout without its account line is a layout we do not know yet
    monkeypatch.setattr(extract, "extract_account", lambda doc, profile: None)
    r = run("itau_v1.pdf")
    assert r["status"] == status.UNSUPPORTED_VERSION
    assert r["error"]["message"] == result.ACCOUNT_NOT_FOUND
    assert (r["bank"]["code"], r["bank"]["layoutVersion"]) == ("itau", "v1")
    assert r["account"] is None and r["transactions"] is None


def test_missing_period_without_transactions_is_unsupported(monkeypatch):
    monkeypatch.setattr(extract, "extract_period", lambda doc, profile, dates=(): None)
    r = run("itau_v1.pdf")
    assert r["status"] == status.UNSUPPORTED_VERSION
    assert r["error"]["message"] == result.PERIOD_NOT_FOUND


def test_messages_carry_nothing_from_the_statement(results):
    statement = generate.itau_v1()
    secrets = [statement.agency, statement.account, statement.company, statement.company_cnpj]
    for r in results.values():
        if r["error"]:
            for secret in secrets:
                assert secret not in r["error"]["message"]


def test_missing_file_still_raises(tmp_path):
    # not a pdf problem, the caller sent a bad path, the cli turns it into exit 1
    with pytest.raises(FileNotFoundError):
        pipeline.parse(tmp_path / "missing.pdf")


@pytest.mark.parametrize("name", list(generate.SAMPLES))
def test_result_is_deterministic(results, name):
    first = json.dumps(results[name], ensure_ascii=False)
    second = json.dumps(run(name), ensure_ascii=False)
    assert first == second


@pytest.mark.parametrize("name", ["itau_v1.pdf", "itau_v2.pdf", "scanned.pdf", "encrypted.pdf", "unknown_bank.pdf"])
def test_bytes_from_storage_give_the_same_result_as_the_file(name):
    # the worker reads from S3 and the cli reads from disk, both must give the same json
    path = generate.SAMPLES_DIR / name
    assert pipeline.parse_bytes(path.read_bytes()).result == pipeline.parse(path).result
