"""Build the result dictionary of docs/contrato-parser.md.

Keys are written in the order of the contract and every key is always there.
When the status is not success, bank, account, period, balances and transactions can be null.
"""
from typing import Optional

from parser import status

SCHEMA_VERSION = "1.0"
PARSER_VERSION = "0.1.0"

# fixed technical messages, nothing from the statement ever goes in them
MESSAGES = {
    status.UNKNOWN_BANK: "bank could not be identified with a clear margin",
    status.UNSUPPORTED_VERSION: "bank is known but this layout version is not supported",
}

ACCOUNT_NOT_FOUND = "account line not found in the profile region"
PERIOD_NOT_FOUND = "statement period not found"
NO_PROFILE = "no extraction profile for this bank and layout version"


def score(value: float) -> float:
    # two decimals so the json never changes because of float noise
    return round(value, 2)


def bank_block(code: str, version: Optional[str], value: float, runner_up) -> dict:
    return {
        "code": code,
        "layoutVersion": version,
        "score": score(value),
        "runnerUp": {"code": runner_up.bank, "score": score(runner_up.score)} if runner_up else None,
    }


def build(
    code: str,
    sha256: str,
    pages: int,
    message: Optional[str] = None,
    bank: Optional[dict] = None,
    account: Optional[dict] = None,
    period: Optional[dict] = None,
    balances: Optional[dict] = None,
    transactions: Optional[list] = None,
) -> dict:
    error = None
    if code != status.SUCCESS:
        error = {"code": code, "message": message or MESSAGES.get(code, code)}
    return {
        "schemaVersion": SCHEMA_VERSION,
        "parserVersion": PARSER_VERSION,
        "status": code,
        "error": error,
        "file": {"sha256": sha256, "pages": pages},
        "bank": bank,
        "account": account,
        "period": period,
        "balances": balances,
        "transactions": transactions,
    }


def transaction_block(t) -> dict:
    return {
        "index": t.index,
        "page": t.page,
        "date": t.date,
        "description": t.description,
        "normalizedDescription": t.normalized_description,
        "amount": t.amount,
        "type": t.type,
        "occurrence": t.occurrence,
    }
