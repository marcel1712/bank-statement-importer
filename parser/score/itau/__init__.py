"""Itaú detector. Each layout version keeps its rules in its own file."""
from parser.features import Features
from parser.score import base
from parser.score.itau import v1, v2

CODE = "itau"

# the bank name never shows up as text in the real Itaú layouts, the logo is an image
# so every rule belongs to a version and there are no bank wide rules yet
DETECTOR = base.Detector(
    bank=CODE,
    versions=(
        ("v1", v1.RULES),
        ("v2", v2.RULES),
    ),
)


def detect(features: Features) -> base.DetectorResult:
    return DETECTOR.detect(features)
