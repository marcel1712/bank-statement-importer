import importlib
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]

MODULES = [
    "parser.index",
    "parser.reader",
    "parser.features",
    "parser.patterns",
    "parser.classify",
    "parser.score.base",
    "parser.score.itau",
    "parser.score.itau.v1",
    "parser.score.itau.v2",
    "parser.score.nubank",
    "parser.score.nubank.v1",
]


@pytest.mark.parametrize("name", MODULES)
def test_module_imports(name):
    importlib.import_module(name)


def test_pymupdf_is_available():
    import pymupdf

    assert pymupdf.__version__


def test_cli_help():
    # run it the same way the C# service will, as a module from the repo root
    result = subprocess.run(
        [sys.executable, "-m", "parser.index", "--help"],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0
    assert "pdf_path" in result.stdout
