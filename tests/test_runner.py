"""Tests for running the configured script and collecting its output."""

import sys
import time
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from soqlrunner.runner import ScriptRunner

PROJECT_ROOT = Path(__file__).resolve().parent.parent
TMP_ROOT = PROJECT_ROOT / "tests" / ".tmp"


class RunnerTestCase(unittest.TestCase):
    def setUp(self):
        TMP_ROOT.mkdir(parents=True, exist_ok=True)
        self._scratch = TemporaryDirectory(dir=TMP_ROOT)
        self.addCleanup(self._scratch.cleanup)
        self.tmp = Path(self._scratch.name)

    def write_script(self, body: str, name: str = "target.py") -> Path:
        path = self.tmp / name
        path.write_text(body, encoding="utf-8")
        return path

    def drain(self, runner: ScriptRunner, timeout: float = 30.0) -> list[str]:
        lines: list[str] = []
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            lines.extend(runner.read_lines())
            if runner.finished:
                break
            time.sleep(0.02)
        return lines


class RunTest(RunnerTestCase):
    def test_captures_stdout(self):
        script = self.write_script("print('hello')\n")

        runner = ScriptRunner()
        runner.start([sys.executable, str(script)], cwd=self.tmp)
        lines = self.drain(runner)

        self.assertEqual(lines, ["hello"])

    def test_captures_stderr(self):
        script = self.write_script("import sys\nsys.stderr.write('problem\\n')\n")

        runner = ScriptRunner()
        runner.start([sys.executable, str(script)], cwd=self.tmp)
        lines = self.drain(runner)

        self.assertEqual(lines, ["problem"])

    def test_reports_the_exit_code(self):
        script = self.write_script("import sys\nsys.exit(3)\n")

        runner = ScriptRunner()
        runner.start([sys.executable, str(script)], cwd=self.tmp)
        self.drain(runner)

        self.assertIsNotNone(runner.result)
        self.assertEqual(runner.result.exit_code, 3)

    def test_a_clean_run_reports_zero(self):
        script = self.write_script("print('ok')\n")

        runner = ScriptRunner()
        runner.start([sys.executable, str(script)], cwd=self.tmp)
        self.drain(runner)

        self.assertEqual(runner.result.exit_code, 0)

    def test_the_result_carries_the_command(self):
        script = self.write_script("print('ok')\n")

        runner = ScriptRunner()
        runner.start([sys.executable, str(script)], cwd=self.tmp)
        self.drain(runner)

        self.assertEqual(runner.result.command, (sys.executable, str(script)))

    def test_the_child_runs_in_the_given_folder(self):
        script = self.write_script(
            "import os\nprint(os.getcwd())\n"
        )

        runner = ScriptRunner()
        runner.start([sys.executable, str(script)], cwd=self.tmp)
        lines = self.drain(runner)

        self.assertEqual(Path(lines[0]).resolve(), self.tmp.resolve())

    def test_arguments_reach_the_script_unchanged(self):
        script = self.write_script(
            "import sys\nprint(sys.argv[1])\nprint(sys.argv[2])\n"
        )

        runner = ScriptRunner()
        runner.start(
            [sys.executable, str(script), "a@b.com", "SELECT Id FROM Account"],
            cwd=self.tmp,
        )
        lines = self.drain(runner)

        self.assertEqual(lines, ["a@b.com", "SELECT Id FROM Account"])


class StopTest(RunnerTestCase):
    def test_stop_ends_the_run(self):
        script = self.write_script("import time\ntime.sleep(30)\n")

        runner = ScriptRunner()
        runner.start([sys.executable, str(script)], cwd=self.tmp)
        time.sleep(0.5)
        runner.stop()
        self.drain(runner)

        self.assertIsNotNone(runner.result)
        self.assertFalse(runner.is_running)
