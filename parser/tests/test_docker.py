"""The docker files, checked as text so the tests do not need docker."""
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


def instructions(name):
    text = (ROOT / name).read_text(encoding="utf-8")
    return [line.strip() for line in text.splitlines() if line.strip() and not line.startswith("#")]


def test_image_copies_only_requirements_and_parser():
    copies = [line for line in instructions("Dockerfile") if line.startswith(("COPY", "ADD"))]
    assert copies == ["COPY requirements.txt .", "COPY parser ./parser"]


def test_image_runs_the_worker_without_privileges():
    lines = instructions("Dockerfile")
    assert lines[0] == "FROM python:3.10-slim"
    assert [line for line in lines if line.startswith("USER")] == ["USER parser"]
    assert lines[-1] == 'CMD ["python", "-m", "parser.worker"]'


@pytest.mark.parametrize("entry", ["*", "pdf/", "**/pdf/", "**/*.pdf", "**/*.txt", ".git", ".venv", "**/__pycache__"])
def test_dockerignore_keeps_statements_and_caches_out(entry):
    assert entry in instructions(".dockerignore")


def test_dockerignore_lets_in_only_what_the_image_needs():
    assert {line for line in instructions(".dockerignore") if line.startswith("!")} == {"!requirements.txt", "!parser"}


def test_compose_reads_the_pdfs_from_s3_without_a_volume():
    compose = (ROOT / "docker-compose.yml").read_text(encoding="utf-8")
    assert "S3_BUCKET:" in compose
    assert "volumes:" not in compose
    assert "condition: service_healthy" in compose
    assert "restart: unless-stopped" in compose
