"""Banco do Brasil detector. Each layout version keeps its rules in its own file."""
from parser.features import Features
from parser.score import base
from parser.score.bb import v1, v2

CODE = "bb"

# the bank name shows up only in some layouts, as the browser page title or in the ombudsman footer
# it counts only in trusted zones and metadata, never inside a transaction description
BANK_RULES = (
    base.metadata("title", "Banco do Brasil"),
    base.header("banco do brasil"),
    base.footer("ouvidoria bb"),
)

DETECTOR = base.Detector(
    bank=CODE,
    bank_rules=BANK_RULES,
    versions=(
        ("v1", v1.RULES),
        ("v2", v2.RULES),
    ),
)


def detect(features: Features) -> base.DetectorResult:
    return DETECTOR.detect(features)
