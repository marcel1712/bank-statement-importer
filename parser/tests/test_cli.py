import json
import subprocess
import sys
from pathlib import Path

import pytest

from parser import index, log, pipeline
from parser.samples import generate

REPO_ROOT = Path(__file__).resolve().parents[2]


def cli(path):
    # run it the way the C# service will, as a separate process
    return subprocess.run(
        [sys.executable, "-m", "parser.index", str(path)],
        cwd=REPO_ROOT,
        capture_output=True,
    )


@pytest.fixture(scope="module")
def itau():
    return cli(generate.SAMPLES_DIR / "itau_v1.pdf")


def test_success_prints_one_json_and_exits_zero(itau):
    assert itau.returncode == 0
    result = json.loads(itau.stdout.decode("utf-8"))
    assert result == pipeline.parse(generate.SAMPLES_DIR / "itau_v1.pdf").result


def test_json_format(itau):
    text = itau.stdout.decode("utf-8")
    assert text.endswith("}\n")
    assert text.count("\n}\n") == 1
    assert text.startswith('{\n  "schemaVersion": "1.0",\n  "parserVersion"')


def test_output_is_the_same_byte_for_byte(itau):
    assert cli(generate.SAMPLES_DIR / "itau_v1.pdf").stdout == itau.stdout


def test_accents_are_not_escaped():
    data = index.to_json({"description": "Lançamento ção"})
    assert "Lançamento ção".encode("utf-8") in data
    assert b"\\u00e7" not in data


def test_stderr_has_one_safe_line(itau):
    lines = itau.stderr.decode("utf-8").splitlines()
    assert len(lines) == 1
    assert lines[0].startswith("level=info status=success pages=3 bank=itau version=v1 score=0.66 elapsed_ms=")


def test_stderr_carries_nothing_from_the_statement(itau):
    statement = generate.itau_v1()
    err = itau.stderr.decode("utf-8")
    secrets = [statement.agency, statement.account, statement.company, statement.company_cnpj]
    secrets += [t.description for t in statement.transactions()]
    secrets += [generate.brl(abs(t.amount)) for t in statement.transactions()]
    for secret in secrets:
        assert secret not in err


@pytest.mark.parametrize("name, code", [
    ("scanned.pdf", "no_text_layer"),
    ("encrypted.pdf", "encrypted"),
    ("invalid.pdf", "invalid_pdf"),
    ("nubank_v1.pdf", "unsupported_version"),
])
def test_known_errors_exit_zero(name, code):
    run = cli(generate.SAMPLES_DIR / name)
    assert run.returncode == 0
    assert json.loads(run.stdout)["status"] == code
    assert f"status={code}" in run.stderr.decode("utf-8")


def test_unknown_bank_logs_the_top_two_but_not_in_the_json():
    run = cli(generate.SAMPLES_DIR / "unknown_bank.pdf")
    assert run.returncode == 0
    assert json.loads(run.stdout)["bank"] is None
    err = run.stderr.decode("utf-8")
    assert "status=unknown_bank" in err
    # Extrato de Conta Corrente alone gives bb a little, still far below the minimum
    assert "top=bb:0.30" in err
    assert "runner_up=itau:0.00" in err


def test_missing_file_is_exit_one_without_the_path(tmp_path):
    run = cli(tmp_path / "Extrato FULANO 1234.pdf")
    assert run.returncode == 1
    assert run.stdout == b""
    err = run.stderr.decode("utf-8")
    assert "error=FileNotFoundError" in err
    assert "FULANO" not in err and "1234" not in err


def test_bug_is_exit_one_without_the_message(monkeypatch, capsys):
    def broken(path):
        raise ValueError("descricao PIX FULANO 1.234,56")

    monkeypatch.setattr(pipeline, "parse", broken)
    assert index.main([str(generate.SAMPLES_DIR / "itau_v1.pdf")]) == 1
    out, err = capsys.readouterr()
    assert out == ""
    assert "level=error" in err and "error=ValueError" in err
    assert "FULANO" not in err and "1.234,56" not in err


def test_log_refuses_unknown_fields():
    with pytest.raises(ValueError):
        log.line(status="success", description="PIX")
