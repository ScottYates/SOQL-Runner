"""Tests for the entry point, without starting the interface."""

import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

import soql_runner

PROJECT_ROOT = Path(__file__).resolve().parent.parent
TMP_ROOT = PROJECT_ROOT / "tests" / ".tmp"


class LoadConfigTest(unittest.TestCase):
    def setUp(self):
        TMP_ROOT.mkdir(parents=True, exist_ok=True)
        self._scratch = TemporaryDirectory(dir=TMP_ROOT)
        self.addCleanup(self._scratch.cleanup)
        self.tmp = Path(self._scratch.name)

    def write_config(self, text: str, name: str = "soql-runner.ini") -> Path:
        path = self.tmp / name
        path.write_text(text, encoding="utf-8")
        return path

    def test_returns_the_settings_when_the_file_is_readable(self):
        config = self.write_config("[logins]\na@b.com =\n")

        result, action = soql_runner.load_config(
            config, self.tmp / "query-history.ini", lambda path, message: "exit"
        )

        self.assertIsNotNone(result)
        self.assertEqual(action, "")

    def test_a_broken_config_is_reported_and_the_tool_exits(self):
        seen = []

        def report(path, message):
            seen.append((path, message))
            return "exit"

        result, action = soql_runner.load_config(
            self.tmp / "missing.ini", self.tmp / "query-history.ini", report
        )

        self.assertIsNone(result)
        self.assertEqual(action, "exit")
        self.assertEqual(len(seen), 1)
        self.assertEqual(seen[0][0], self.tmp / "missing.ini")

    def test_a_retry_loads_the_config_again(self):
        config = self.tmp / "late.ini"
        calls = []

        def report(path, message):
            calls.append(path)
            if len(calls) == 1:
                config.write_text("[logins]\na@b.com =\n", encoding="utf-8")
                return "retry"
            return "exit"

        result, action = soql_runner.load_config(
            config, self.tmp / "query-history.ini", report
        )

        self.assertIsNotNone(result)
        self.assertEqual(len(calls), 1)

    def test_any_answer_other_than_retry_ends_the_tool(self):
        calls = []

        def report(path, message):
            calls.append(path)
            return "open"

        result, action = soql_runner.load_config(
            self.tmp / "missing.ini", self.tmp / "query-history.ini", report
        )

        self.assertIsNone(result)
        self.assertEqual(action, "exit")
        self.assertEqual(len(calls), 1)


class ArgumentTest(unittest.TestCase):
    def test_the_config_and_history_paths_can_be_given(self):
        args = soql_runner.build_parser().parse_args(
            ["--config", "C:/work/one.ini", "--history", "C:/work/two.ini"]
        )

        self.assertEqual(args.config, Path("C:/work/one.ini"))
        self.assertEqual(args.history, Path("C:/work/two.ini"))

    def test_the_paths_default_to_none(self):
        args = soql_runner.build_parser().parse_args([])

        self.assertIsNone(args.config)
        self.assertIsNone(args.history)


class HelpTest(unittest.TestCase):
    def test_help_prints_the_usage_without_the_interface(self):
        # The interface does not exist yet, so this also holds the argument
        # parsing ahead of the import of the interface.
        result = subprocess.run(
            [sys.executable, "-B", str(PROJECT_ROOT / "soql_runner.py"), "--help"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=30,
        )

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("usage:", result.stdout)


class NoTkinterTest(unittest.TestCase):
    def test_the_entry_point_does_not_import_tkinter(self):
        source = (PROJECT_ROOT / "soql_runner.py").read_text(encoding="utf-8")

        self.assertNotIn("tkinter", source)
