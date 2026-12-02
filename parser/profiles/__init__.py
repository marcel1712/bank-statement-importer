"""Extraction profiles, one per bank and layout version."""
from typing import Optional

from parser.profiles import itau_v1, itau_v2
from parser.profiles.base import Profile

PROFILES = {
    ("itau", "v1"): itau_v1.PROFILE,
    ("itau", "v2"): itau_v2.PROFILE,
}


def get_profile(bank: str, version: str) -> Optional[Profile]:
    # a bank we can identify but not extract yet has no profile, that becomes unsupported_version
    return PROFILES.get((bank, version))
