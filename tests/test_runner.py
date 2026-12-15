"""Tests for running the configured script and collecting its output."""

import queue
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


class RestartTest(RunnerTestCase):
    def test_a_failed_start_leaves_the_previous_result_alone(self):
        script = self.write_script("print('ok')\n")

        runner = ScriptRunner()
        runner.start([sys.executable, str(script)], cwd=self.tmp)
        self.drain(runner)
        first_result = runner.result

        with self.assertRaises(OSError):
            # The missing file is the program itself. A missing file passed as
            # an argument would be the interpreter's problem, not a failure
            # to start.
            runner.start([str(self.tmp / "missing.py")], cwd=self.tmp)

        self.assertEqual(runner.result, first_result)
        self.assertTrue(runner.finished)

    def test_a_second_run_keeps_its_own_output(self):
        first = self.write_script("print('RUN1')\n", name="first.py")
        second = self.write_script("print('RUN2')\n", name="second.py")

        for _ in range(5):
            runner = ScriptRunner()
            runner.start([sys.executable, str(first)], cwd=self.tmp)
            deadline = time.monotonic() + 10
            while runner.is_running and time.monotonic() < deadline:
                time.sleep(0.01)
            runner.start([sys.executable, str(second)], cwd=self.tmp)
            lines = self.drain(runner)

            self.assertEqual(lines, ["RUN2"])

    def test_a_new_run_starts_with_no_result(self):
        first = self.write_script("print('RUN1')\n", name="first.py")
        second = self.write_script(
            "import time\ntime.sleep(5)\nprint('RUN2')\n", name="second.py"
        )

        runner = ScriptRunner()
        runner.start([sys.executable, str(first)], cwd=self.tmp)
        self.drain(runner)
        self.assertIsNotNone(runner.result)

        runner.start([sys.executable, str(second)], cwd=self.tmp)

        self.assertIsNone(runner.result)
        runner.stop()


class ChildEnvironmentTest(RunnerTestCase):
    def test_the_child_runs_unbuffered_and_in_utf8(self):
        script = self.write_script(
            "import os, sys\n"
            "sys.stdout.write(os.environ.get('PYTHONUNBUFFERED', '') + '\\n')\n"
            "sys.stdout.write(os.environ.get('PYTHONIOENCODING', '') + '\\n')\n"
        )

        runner = ScriptRunner()
        runner.start([sys.executable, str(script)], cwd=self.tmp)
        lines = self.drain(runner)

        self.assertEqual(lines, ["1", "utf-8"])

    def test_output_arrives_before_the_child_finishes(self):
        script = self.write_script("import time\nprint('early')\ntime.sleep(20)\n")

        runner = ScriptRunner()
        runner.start([sys.executable, str(script)], cwd=self.tmp)
        lines: list[str] = []
        deadline = time.monotonic() + 10
        while not lines and time.monotonic() < deadline:
            lines.extend(runner.read_lines())
            if not lines:
                time.sleep(0.05)
        runner.stop()

        self.assertEqual(lines, ["early"])


class BrokenPipeTest(RunnerTestCase):
    """The pump has to end the run even when the output cannot be read."""

    class BrokenProcess:
        def __init__(self):
            self.args = ("fake",)
            self.stdout = self._lines()

        def _lines(self):
            yield "hello\n"
            raise OSError("the pipe broke")

        def wait(self, timeout=None):
            return 0

        def poll(self):
            return 0

        def kill(self):
            return None

    def test_a_broken_output_stream_still_ends_the_run(self):
        runner = ScriptRunner()
        process = self.BrokenProcess()
        runner._process = process
        lines: queue.Queue = queue.Queue()

        runner._pump(process, lines, time.monotonic())

        collected = []
        while not lines.empty():
            collected.append(lines.get_nowait())
        self.assertIn("hello", collected)
        self.assertTrue(any("could not be read" in line for line in collected))
        self.assertIsNotNone(runner.result)
        self.assertEqual(runner.result.exit_code, 0)
