"""Run the SOQL Runner.

Usage:
    python soql_runner.py
    python soql_runner.py --config C:/work/soql-runner.ini
"""

from __future__ import annotations

import argparse
import sys
import tkinter as tk
from pathlib import Path

from soqlrunner import dialogs
from soqlrunner import settings as settings_module
from soqlrunner.history import History, HistoryError
from soqlrunner.settings import Settings
from soqlrunner.ui import MainWindow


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

    The report callback is given the path and the message and returns
    "retry", "open" or "exit".
    """
    while True:
        try:
            return settings_module.load_settings(config_path, history_path), ""
        except settings_module.ConfigError as exc:
            action = report(exc.path, exc.message)
            if action == "retry":
                continue
            if action == "open":
                dialogs.open_folder(exc.path.parent)
                continue
            return None, "exit"


def main(argv: list[str] | None = None) -> int:
    """Start the tool. Returns the process exit code."""
    args = build_parser().parse_args(argv)
    config_path = args.config or settings_module.default_config_path()
    history_path = args.history or settings_module.default_history_path(config_path)

    root = tk.Tk()
    root.withdraw()

    def report(path: Path, message: str) -> str:
        return dialogs.config_error_dialog(root, path, message)

    config, action = load_config(config_path, history_path, report)
    if config is None:
        root.destroy()
        return 1

    store = History(history_path, config.history_limit)
    try:
        store.load()
    except HistoryError as exc:
        dialogs.warn(
            root, f"The history file could not be read, so history starts empty:\n\n{exc}"
        )

    root.deiconify()
    MainWindow(root, config, store)
    root.mainloop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
