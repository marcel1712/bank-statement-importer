"""CLI entry point. Run with python -m parser.index path/to/statement.pdf"""
import argparse
import sys


def build_arg_parser() -> argparse.ArgumentParser:
    arg_parser = argparse.ArgumentParser(
        prog="python -m parser.index",
        description="Read a bank statement PDF and print the contract JSON to stdout.",
    )
    arg_parser.add_argument("pdf_path", help="path to the statement PDF")
    return arg_parser


def main(argv=None) -> int:
    build_arg_parser().parse_args(argv)
    # the pipeline comes in T19 and T20, until then we say so and print nothing from the pdf
    print("parser not implemented yet", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
