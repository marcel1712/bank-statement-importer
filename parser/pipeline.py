"""Run the whole parser on one pdf and return the contract result.

Phase 1 identifies bank and version from structure only.
Phase 2 reads only the regions of the profile of that layout.
Every known failure becomes a status. Anything else raises, because it is a bug.
"""
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from parser import balances, classify, extract, normalize, patterns, result, status
from parser.classify import Classification
from parser.features import features_from_pdf
from parser.profiles import get_profile
from parser.reader import open_bytes


@dataclass(frozen=True)
class Outcome:
    result: dict
    # kept for the log, it only has codes and scores
    classification: Optional[Classification] = None


def parse(path) -> Outcome:
    # the cli reads a file from disk, the worker gets the bytes from storage
    return parse_bytes(Path(path).read_bytes())


def parse_bytes(data: bytes) -> Outcome:
    with open_bytes(data) as opened:
        if not opened.ok:
            return Outcome(result.build(opened.status, opened.sha256, opened.pages, opened.message))
        return parse_document(opened.doc, opened.sha256, opened.pages)


def parse_document(doc, sha256: str, pages: int) -> Outcome:
    found = classify.classify(features_from_pdf(doc))

    def unsupported(version: Optional[str], message: str) -> Outcome:
        bank = result.bank_block(found.bank, version, found.score, found.runner_up)
        return Outcome(result.build(status.UNSUPPORTED_VERSION, sha256, pages, message, bank=bank), found)

    if found.status == status.UNKNOWN_BANK:
        # the json gets no bank at all, the scores only go to the log
        return Outcome(result.build(status.UNKNOWN_BANK, sha256, pages), found)
    if found.status == status.UNSUPPORTED_VERSION:
        return unsupported(None, result.MESSAGES[status.UNSUPPORTED_VERSION])

    profile = get_profile(found.bank, found.version)
    if profile is None:
        return unsupported(found.version, result.NO_PROFILE)

    account = extract.extract_account(doc, profile)
    if account is None:
        return unsupported(found.version, result.ACCOUNT_NOT_FOUND)

    rows = extract.extract_rows(doc, profile)
    period = extract.extract_period(doc, profile, transaction_dates(rows, profile))
    if period is None:
        return unsupported(found.version, result.PERIOD_NOT_FOUND)

    transactions = normalize.normalize_transactions(rows, period)
    checked = balances.build_balances(rows, transactions)

    return Outcome(result.build(
        status.SUCCESS, sha256, pages,
        bank=result.bank_block(found.bank, found.version, found.score, found.runner_up),
        account={
            "agency": normalize.normalize_agency(account.agency),
            "number": normalize.normalize_account_number(account.number),
        },
        period={"start": period[0].isoformat(), "end": period[1].isoformat()},
        balances={"opening": checked.opening, "closing": checked.closing, "check": checked.check},
        transactions=[result.transaction_block(t) for t in transactions],
    ), found)


def transaction_dates(rows: list, profile) -> list:
    # only layouts that print the year can give a period from their dates
    if "yyyy" not in profile.date_format:
        return []
    return [patterns.parse_date(row.date) for row in rows if row.kind == extract.TRANSACTION]
