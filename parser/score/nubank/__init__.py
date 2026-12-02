"""Nubank detector. Each layout version keeps its rules in its own file."""
from parser.features import Features
from parser.score import base
from parser.score.nubank import v1

CODE = "nubank"

# these hold for any Nubank layout, the font family and the ombudsman address
# the address only counts in a trusted footer, never inside a transaction description
BANK_RULES = (
    base.font("Graphik"),
    base.footer("ouvidoria@nubank.com.br"),
)

DETECTOR = base.Detector(
    bank=CODE,
    bank_rules=BANK_RULES,
    versions=(
        ("v1", v1.RULES),
    ),
)


def detect(features: Features) -> base.DetectorResult:
    return DETECTOR.detect(features)
