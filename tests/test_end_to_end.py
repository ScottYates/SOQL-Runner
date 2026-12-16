"""The whole chain: config file, argument list, child process, captured output."""

import time
import unittest
from pathlib import Path

from soqlrunner import settings
from soqlrunner.runner import ScriptRunner
from soqlrunner.schema import parse_schema
from soqlrunner.scriptdef import build_argv, build_schema_argv

PROJECT_ROOT = Path(__file__).resolve().parent.parent
CONFIG_PATH = PROJECT_ROOT / "config" / "soql-runner-example.ini"


class EndToEndTest(unittest.TestCase):
    def test_the_sample_config_runs_the_example_script(self):
        config = settings.load_settings(CONFIG_PATH)
        entry = config.scripts[0]

        argv = build_argv(entry, "scott@example.com", "SELECT Id FROM Account LIMIT 10")
        runner = ScriptRunner()
        runner.start(argv, cwd=entry.resolved_path.parent)

        lines = []
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline:
            lines.extend(runner.read_lines())
            if runner.finished:
                break
            time.sleep(0.02)

        if not runner.finished:
            # A loop that ran out of time must not be read as a pass.
            runner.stop()
            self.fail("the example script did not finish within 30 seconds")

        output = "\n".join(lines)
        self.assertIn("scott@example.com", output)
        self.assertIn("SELECT Id FROM Account LIMIT 10", output)
        self.assertEqual(runner.result.exit_code, 0)

    def test_the_sample_script_path_points_at_a_real_file(self):
        config = settings.load_settings(CONFIG_PATH)

        for entry in config.scripts:
            self.assertTrue(entry.resolved_path.is_file(), entry.resolved_path)


class SchemaEndToEndTest(unittest.TestCase):
    def test_the_sample_config_runs_the_example_schema_tool(self):
        config = settings.load_settings(CONFIG_PATH)
        entry = config.schema

        argv = build_schema_argv(entry, "scott@example.com", "Account")
        runner = ScriptRunner()
        runner.start(argv, cwd=entry.resolved_path.parent)

        lines = []
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline:
            lines.extend(runner.read_lines())
            if runner.finished:
                break
            time.sleep(0.02)

        if not runner.finished:
            # A loop that ran out of time must not be read as a pass.
            runner.stop()
            self.fail("the example schema tool did not finish within 30 seconds")

        self.assertEqual(runner.result.exit_code, 0)
        self.assertIn("Account", "\n".join(lines))
        fields = parse_schema(lines)
        self.assertEqual([field.api_name for field in fields][:2], ["Id", "Name"])
        self.assertEqual(fields[0].label, "Record ID")

    def test_the_sample_schema_path_points_at_a_real_file(self):
        config = settings.load_settings(CONFIG_PATH)

        self.assertTrue(config.schema.resolved_path.is_file(), config.schema.resolved_path)
