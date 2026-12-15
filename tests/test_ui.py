"""A construction smoke test for the main window.

The window itself is checked by hand; this only proves it builds and that
the command it would run carries the login and the query.
"""

import tkinter as tk
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from soqlrunner.history import History
from soqlrunner.settings import Login, ScriptEntry, Settings
from soqlrunner.ui import MainWindow

PROJECT_ROOT = Path(__file__).resolve().parent.parent
TMP_ROOT = PROJECT_ROOT / "tests" / ".tmp"


def make_root():
    try:
        return tk.Tk()
    except tk.TclError:
        return None


class MainWindowTest(unittest.TestCase):
    def setUp(self):
        TMP_ROOT.mkdir(parents=True, exist_ok=True)
        self._scratch = TemporaryDirectory(dir=TMP_ROOT)
        self.addCleanup(self._scratch.cleanup)
        self.root = make_root()
        if self.root is None:
            self.skipTest("no display available")
        self.root.withdraw()
        self.addCleanup(self.root.destroy)
        self.settings = Settings(
            config_path=self.tmp / "soql-runner.ini",
            history_path=self.tmp / "query-history.ini",
            logins=(Login(name="Scott@Example.com", description="Primary"),),
            scripts=(
                ScriptEntry(
                    name="export",
                    path="scripts/example_export.py",
                    params='--login {login} --soql "{soql}"',
                    description="Export records",
                    python=None,
                    resolved_path=self.tmp / "scripts" / "example_export.py",
                ),
            ),
            history_limit=100,
        )
        self.history = History(self.settings.history_path, limit=100)

    @property
    def tmp(self) -> Path:
        return Path(self._scratch.name)

    def test_the_first_login_is_selected(self):
        window = MainWindow(self.root, self.settings, self.history)

        self.assertEqual(window.selected_login().name, "Scott@Example.com")

    def test_the_status_line_carries_the_login_and_the_query(self):
        window = MainWindow(self.root, self.settings, self.history)

        window.set_query("SELECT Id FROM Account")

        status = window._status_var.get()

        self.assertIn("Scott@Example.com", status)
        self.assertIn("SELECT Id FROM Account", status)
