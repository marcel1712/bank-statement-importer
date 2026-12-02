"""CLI entry point. Run with python -m parser.index path/to/statement.pdf

Prints one json on stdout.
Exit code 0 whenever the json was produced, even with a known error status.
Exit code 1 only for a bug, with a technical line on stderr and nothing from the statement.
"""
import argparse
import json
import sys
import time

from parser import log, pipeline


def build_arg_parser() -> argparse.ArgumentParser:
    arg_parser = argparse.ArgumentParser(
        prog="python -m parser.index",
        description="Read a bank statement PDF and print the contract JSON to stdout.",
    )
    arg_parser.add_argument("pdf_path", help="path to the statement PDF")
    return arg_parser


def to_json(result: dict) -> bytes:
    # keys keep the contract order because the dict was built in that order
    # utf-8 bytes and a final newline make the output the same on every machine
    return (json.dumps(result, ensure_ascii=False, indent=2) + "\n").encode("utf-8")


def main(argv=None) -> int:
    args = build_arg_parser().parse_args(argv)
    start = time.monotonic()
    try:
        outcome = pipeline.parse(args.pdf_path)
        output = to_json(outcome.result)
    except Exception as exc:
        log.write(log.failure(exc, elapsed(start)))
        return 1
    # the json goes out in one write, so a reader never sees half of it
    sys.stdout.buffer.write(output)
    sys.stdout.buffer.flush()
    log.write(log.summary(outcome, elapsed(start)))
    return 0


def elapsed(start: float) -> int:
    return round((time.monotonic() - start) * 1000)


if __name__ == "__main__":
    sys.exit(main())
