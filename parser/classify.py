"""Run every bank detector and pick the winner, or say we do not know.

Saying unknown_bank is much better than naming the wrong bank,
so the winner needs a minimum score and a clear lead over the runner up.
"""
from dataclasses import dataclass
from typing import Optional

from parser import status
from parser.features import Features
from parser.score import base, bb, itau, nubank

# the order here only breaks ties, and a tie always ends as unknown_bank anyway
DETECTORS = (
    itau.DETECTOR,
    nubank.DETECTOR,
    bb.DETECTOR,
)

MIN_SCORE = base.MIN_SCORE

# how far ahead of the runner up the winner has to be
MIN_MARGIN = 0.25


@dataclass(frozen=True)
class Classification:
    # None when bank and version are known, otherwise unknown_bank or unsupported_version
    status: Optional[str]
    bank: Optional[str]
    version: Optional[str]
    score: float
    runner_up: Optional[base.DetectorResult]
    # every detector result, best first, useful for the stderr log of unknown_bank
    results: tuple

    @property
    def identified(self) -> bool:
        return self.status is None


def classify(features: Features, detectors=DETECTORS) -> Classification:
    ranked = sorted(
        (detector.detect(features) for detector in detectors),
        key=lambda r: -r.score,
    )
    # sorted is stable, so equal scores keep the order of DETECTORS
    best = ranked[0]
    runner_up = ranked[1] if len(ranked) > 1 else None
    runner_up_score = runner_up.score if runner_up else 0.0

    if best.score < MIN_SCORE or best.score - runner_up_score < MIN_MARGIN:
        return Classification(status.UNKNOWN_BANK, None, None, best.score, runner_up, tuple(ranked))

    if best.version is None:
        # we know the bank, but none of its layouts we know fits this file
        return Classification(status.UNSUPPORTED_VERSION, best.bank, None, best.score, runner_up, tuple(ranked))

    return Classification(None, best.bank, best.version, best.score, runner_up, tuple(ranked))
