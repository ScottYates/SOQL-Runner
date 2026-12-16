"""Run the SOQL Runner.

Usage:
    python soql_runner.py
    python soql_runner.py --config C:/work/soql-runner.ini
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from soqlrunner import settings as settings_module
from soqlrunner.history import History, HistoryError
from soqlrunner.settings import Settings


def build_parser() -> argparse.ArgumentParser:
    """The command line."""
    parser = argparse.ArgumentParser(
        prog="soql_runner.py",
        description="Run a configured Python script with a login and a SOQL query.",
    )
    parser.add_argument(
        "--config", type=Path, default=None, help="path to the configuration file"
    )
    parser.add_argument(
        "--history", type=Path, default=None, help="path to the query history file"
    )
    return parser


def load_config(config_path: Path, history_path: Path, report) -> tuple[Settings | None, str]:
    """Load the config, asking what to do when it cannot be read.

    The report callback is given the path and the message and returns "retry"
    to read the file again, or anything else to give up.
    """
    while True:
        try:
            return settings_module.load_settings(config_path, history_path), ""
        except settings_module.ConfigError as exc:
            if report(exc.path, exc.message) == "retry":
                continue
            return None, "exit"


def main(argv: list[str] | None = None) -> int:
    """Start the tool. Returns the process exit code."""
    args = build_parser().parse_args(argv)

    # The interface is imported here, not at the top of the module, so that
    # importing this module does not pull in prompt_toolkit or touch a
    # terminal. It sits after the argument parsing so that --help prints the
    # usage and exits without the interface. It also means this module imports
    # before the interface exists, which is the case between this task and
    # Task 6.
    from soqlrunner.tui import Tui, ask_config_action

    config_path = args.config or settings_module.default_config_path()
    history_path = args.history or settings_module.default_history_path(config_path)

    config, _action = load_config(config_path, history_path, ask_config_action)
    if config is None:
        return 1

    store = History(history_path, config.history_limit)
    warning = ""
    try:
        store.load()
    except HistoryError as exc:
        warning = f"The history file could not be read, so history starts empty: {exc}"

    Tui(config, store, startup_message=warning).run()
    return 0


if __name__ == "__main__":
    sys.exit(main())
