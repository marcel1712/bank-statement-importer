"""One log line per run on stderr, as key=value pairs.

The contract allows only the status, page count, detected bank and time in the log.
Fields come from a closed list, so a description, a value or a name has no way in.
For unknown_bank the code and score of the first two detectors also go here, never to the json.
"""
import sys
import traceback
from pathlib import Path

# correlation_id and import_id are uuids made by the C# api, they say nothing about the statement
ALLOWED = (
    "level", "correlation_id", "import_id", "status", "pages", "bank", "version", "score",
    "top", "runner_up", "error", "where", "elapsed_ms", "retry_in_s",
)


def line(**fields) -> str:
    unknown = set(fields) - set(ALLOWED)
    if unknown:
        # a bug in our code, the log only takes fields it knows are safe
        raise ValueError(f"field not allowed in the log: {sorted(unknown)}")
    return " ".join(f"{key}={fields[key]}" for key in ALLOWED if fields.get(key) is not None)


def write(text: str):
    print(text, file=sys.stderr, flush=True)


def summary(outcome, elapsed_ms: int, **ids) -> str:
    result = outcome.result
    bank = result["bank"] or {}
    fields = {
        "level": "info",
        "status": result["status"],
        "pages": result["file"]["pages"],
        "bank": bank.get("code"),
        "version": bank.get("layoutVersion"),
        "score": bank.get("score"),
        "elapsed_ms": elapsed_ms,
        **ids,
    }
    found = outcome.classification
    if result["status"] == "unknown_bank" and found is not None:
        # helps to tune the detectors without putting a guess in the json
        ranked = found.results
        fields["top"] = f"{ranked[0].bank}:{ranked[0].score:.2f}"
        if len(ranked) > 1:
            fields["runner_up"] = f"{ranked[1].bank}:{ranked[1].score:.2f}"
    return line(**fields)


def failure(exc: BaseException, elapsed_ms: int, **ids) -> str:
    # the exception message can carry the file path or text from the pdf, so only its type goes out
    # where is the last frame of our own code, enough to find the bug
    frames = [f for f in traceback.extract_tb(exc.__traceback__) if "parser" in Path(f.filename).parts]
    where = None
    if frames:
        last = frames[-1]
        where = f"{Path(last.filename).name}:{last.lineno}:{last.name}"
    return line(level="error", error=type(exc).__name__, where=where, elapsed_ms=elapsed_ms, **ids)


def reconnecting(exc: BaseException, wait_s: int) -> str:
    # only the type of the error, the message of a connection error can carry the broker address and user
    return line(level="warning", error=type(exc).__name__, retry_in_s=wait_s)
