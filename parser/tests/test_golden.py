"""End to end tests. The cli output has to match the expected json byte for byte.

The expected files are built from what the generator wrote into each pdf, not from the parser,
so a parser bug shows up here as a diff. Rebuild them with python -m parser.samples.generate.
"""
import json
import subprocess
import sys
from pathlib import Path

import pytest

from parser.samples import generate

REPO_ROOT = Path(__file__).resolve().parents[2]
SAMPLES = list(generate.SAMPLES)


def cli(name):
    return subprocess.run(
        [sys.executable, "-m", "parser.index", str(generate.SAMPLES_DIR / name)],
        cwd=REPO_ROOT,
        capture_output=True,
    )


@pytest.fixture(scope="module")
def runs():
    return {name: cli(name) for name in SAMPLES}


def expected_file(name) -> bytes:
    return (generate.SAMPLES_DIR / generate.expected_name(name)).read_bytes()


@pytest.mark.parametrize("name", SAMPLES)
def test_cli_matches_the_golden_file(runs, name):
    run = runs[name]
    assert run.returncode == 0
    assert run.stdout == expected_file(name)


@pytest.mark.parametrize("name", SAMPLES)
def test_golden_file_is_in_sync_with_the_generator(name):
    # if this fails run python -m parser.samples.generate and commit the new json
    pdf = (generate.SAMPLES_DIR / name).read_bytes()
    assert expected_file(name) == generate.expected_bytes(name, pdf)


@pytest.mark.parametrize("name", SAMPLES)
def test_two_runs_give_the_same_bytes(runs, name):
    assert cli(name).stdout == runs[name].stdout


def test_itau_v1_golden_has_the_cases_that_matter():
    golden = json.loads(expected_file("itau_v1.pdf"))
    transactions = golden["transactions"]
    assert golden["status"] == "success"
    assert golden["balances"]["check"] == "ok"
    # the equal pair on the same day, the second one has occurrence 2
    assert [t["occurrence"] for t in transactions].count(2) == 1
    # the other bank name opens page 2 and is still an Itaú transaction
    trap = next(t for t in transactions if "nubank.com.br" in t["description"])
    assert trap["page"] == 2
    assert trap == next(t for t in transactions if t["page"] == 2)
    # the long description comes back whole
    assert any(t["description"] == "PAGAMENTO DE BOLETO FORNECEDOR DE EMBALAGENS ESPERANCA" for t in transactions)


@pytest.mark.parametrize("name, code, version", [
    ("nubank_v1.pdf", "nubank", "v1"),
    ("itau_v2.pdf", "itau", "v2"),
])
def test_unsupported_versions_keep_their_bank(runs, name, code, version):
    result = json.loads(runs[name].stdout)
    assert result["status"] == "unsupported_version"
    assert (result["bank"]["code"], result["bank"]["layoutVersion"]) == (code, version)


def test_unknown_bank_has_no_bank_but_logs_the_top_two(runs):
    result = json.loads(runs["unknown_bank.pdf"].stdout)
    assert result["bank"] is None
    err = runs["unknown_bank.pdf"].stderr.decode("utf-8")
    assert "top=" in err and "runner_up=" in err


@pytest.mark.parametrize("name, code", [
    ("scanned.pdf", "no_text_layer"),
    ("encrypted.pdf", "encrypted"),
    ("invalid.pdf", "invalid_pdf"),
])
def test_file_problems(runs, name, code):
    assert json.loads(runs[name].stdout)["status"] == code


def test_nothing_from_the_statement_reaches_stderr(runs):
    statement = generate.itau_v1()
    secrets = {statement.agency, statement.account, statement.company, statement.company_cnpj}
    for t in statement.transactions():
        secrets |= {t.description, generate.brl(abs(t.amount))}
        if t.counterparty:
            secrets |= {t.counterparty, t.counterparty_id}
    secrets.discard("")
    for name, run in runs.items():
        err = run.stderr.decode("utf-8")
        assert len(err.splitlines()) == 1, name
        for secret in secrets:
            assert secret not in err, (name, secret)
