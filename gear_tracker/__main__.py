"""CLI entrypoint for `python -m gear_tracker`."""

import argparse
import sys
from typing import Optional, Sequence

from gear_tracker.demo import run_demo
from gear_tracker.http_demo import run_http_demo


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m gear_tracker",
        description="Synthetic music gear listing tracker (offline and localhost-only HTTP demos).",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    demo_parser = subparsers.add_parser(
        "demo",
        help="Run deterministic two-snapshot offline demo with synthetic HTML fixtures.",
    )
    demo_parser.add_argument(
        "--db",
        default=":memory:",
        help="Optional SQLite path (defaults to :memory: so no stray files are written).",
    )

    subparsers.add_parser(
        "http-demo",
        help="Run ephemeral 127.0.0.1 localhost HTTP demo over existing synthetic HTML fixtures.",
    )
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.command == "demo":
        print(run_demo(db_path=args.db))
        return 0

    if args.command == "http-demo":
        print(run_http_demo())
        return 0

    parser.error(f"Unknown command: {args.command}")
    return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
