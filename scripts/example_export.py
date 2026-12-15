"""Example target script for the SOQL Runner.

It prints the parameters it was given, so you can see exactly what the
runner passed. Point the configuration at your own script to replace it.
"""

from __future__ import annotations

import argparse
import sys


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Example SOQL runner target.")
    parser.add_argument("--login", required=True, help="the login that was selected")
    parser.add_argument("--soql", required=True, help="the SOQL query that was entered")
    args = parser.parse_args(argv)

    print(f"login: {args.login}")
    print(f"soql: {args.soql}")
    print(f"argv: {sys.argv[1:]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
