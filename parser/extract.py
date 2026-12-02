"""Phase 2, read the statement through the regions of its profile.

Every read here goes through get_text with a clip from the profile.
Text outside those regions, like the customer name or the third party columns, is never read.
"""
from dataclasses import dataclass
from typing import Optional

import pymupdf

from parser import patterns
from parser.profiles.base import Profile


@dataclass(frozen=True)
class Account:
    agency: str
    number: str


def read_region(page: pymupdf.Page, region) -> str:
    return page.get_text("text", clip=region.rect)


def extract_account(doc: pymupdf.Document, profile: Profile) -> Optional[Account]:
    text = read_region(doc[0], profile.account_region)
    match = patterns.find_account(text)
    if match is None:
        # the pipeline decides what a statement without account means, here it is just missing
        return None
    return Account(agency=match.agency, number=match.number)


def extract_period(doc: pymupdf.Document, profile: Profile, transaction_dates=()) -> Optional[tuple]:
    if profile.period_region is not None:
        period = patterns.find_period(read_region(doc[0], profile.period_region))
        if period is not None:
            return period
    # only when the layout prints no period, the first and last transaction give it
    dates = sorted(transaction_dates)
    if dates:
        return dates[0], dates[-1]
    return None
