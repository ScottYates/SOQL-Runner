"""Tests for the configuration reader."""

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from soqlrunner import settings

PROJECT_ROOT = Path(__file__).resolve().parent.parent
TMP_ROOT = PROJECT_ROOT / "tests" / ".tmp"

CONFIG = """\
[settings]
history_limit = 7

[logins]
Scott@Example.com = Primary account
ops@example.com =

[script:export]
path = scripts/example_export.py
params = --login {login} --soql "{soql}"
description = Export records
"""


class SettingsTestCase(unittest.TestCase):
    def setUp(self):
        TMP_ROOT.mkdir(parents=True, exist_ok=True)
        self._scratch = TemporaryDirectory(dir=TMP_ROOT)
        self.addCleanup(self._scratch.cleanup)
        self.tmp = Path(self._scratch.name)

    def write_config(self, text: str, name: str = "soql-runner.ini") -> Path:
        path = self.tmp / name
        path.write_text(text, encoding="utf-8")
        return path


class LoadSettingsTest(SettingsTestCase):
    def test_reads_logins_scripts_and_the_limit(self):
        config = self.write_config(CONFIG)

        result = settings.load_settings(config)

        self.assertEqual(list(result.logins), ["Scott@Example.com", "ops@example.com"])
        self.assertEqual(len(result.scripts), 1)
        entry = result.scripts[0]
        self.assertEqual(entry.name, "export")
        self.assertEqual(entry.params, '--login {login} --soql "{soql}"')
        self.assertEqual(entry.description, "Export records")
        self.assertIsNone(entry.python)
        self.assertEqual(
            entry.resolved_path,
            (config.parent / "scripts" / "example_export.py").resolve(),
        )
        self.assertEqual(result.history_limit, 7)

    def test_login_key_case_is_preserved(self):
        config = self.write_config("[logins]\nScott@Example.com = x\n")

        result = settings.load_settings(config)

        self.assertEqual(result.logins[0], "Scott@Example.com")

    def test_a_value_after_the_login_name_is_ignored(self):
        config = self.write_config("[logins]\nABC-DEV-UAT = old description\n")

        result = settings.load_settings(config)

        self.assertEqual(result.logins, ("ABC-DEV-UAT",))

    def test_a_percent_sign_in_a_value_is_allowed(self):
        config = self.write_config(
            "[script:export]\npath = export.py\nparams = --where Name LIKE '%x%'\n"
        )

        result = settings.load_settings(config)

        self.assertEqual(result.scripts[0].params, "--where Name LIKE '%x%'")

    def test_missing_config_raises_with_the_path(self):
        missing = self.tmp / "nope.ini"

        with self.assertRaises(settings.ConfigError) as caught:
            settings.load_settings(missing)

        self.assertEqual(caught.exception.path, missing)

    def test_unparseable_config_raises(self):
        config = self.write_config("this is not an ini file\n")

        with self.assertRaises(settings.ConfigError):
            settings.load_settings(config)

    def test_a_script_without_a_path_raises(self):
        config = self.write_config("[script:broken]\nparams = --login {login}\n")

        with self.assertRaises(settings.ConfigError):
            settings.load_settings(config)

    def test_a_params_template_with_an_unbalanced_quote_raises(self):
        config = self.write_config(
            "[script:broken]\npath = export.py\nparams = --soql \"{soql}\n"
        )

        with self.assertRaises(settings.ConfigError):
            settings.load_settings(config)

    def test_an_absolute_script_path_is_kept(self):
        absolute = (self.tmp / "export.py").resolve()
        config = self.write_config(f"[script:export]\npath = {absolute}\n")

        result = settings.load_settings(config)

        self.assertEqual(result.scripts[0].resolved_path, absolute)

    def test_a_negative_history_limit_raises(self):
        config = self.write_config("[settings]\nhistory_limit = -1\n")

        with self.assertRaises(settings.ConfigError):
            settings.load_settings(config)

    def test_the_error_carries_the_path_and_the_message(self):
        config = self.tmp / "missing.ini"

        with self.assertRaises(settings.ConfigError) as caught:
            settings.load_settings(config)

        self.assertEqual(caught.exception.path, config)
        self.assertEqual(caught.exception.message, "file not found")

    def test_a_history_limit_that_is_not_a_number_raises(self):
        config = self.write_config("[settings]\nhistory_limit = lots\n")

        with self.assertRaises(settings.ConfigError):
            settings.load_settings(config)

    def test_the_history_limit_defaults_to_100(self):
        config = self.write_config("[logins]\na@b.com =\n")

        self.assertEqual(settings.load_settings(config).history_limit, 100)

    def test_a_byte_order_mark_does_not_break_the_file(self):
        config = self.tmp / "bom.ini"
        config.write_bytes(b"\xef\xbb\xbf[logins]\na@b.com = x\n")

        result = settings.load_settings(config)

        self.assertEqual(result.logins[0], "a@b.com")

    def test_keys_in_a_default_section_are_not_logins(self):
        config = self.write_config(
            "[DEFAULT]\npath = shared.py\n\n[logins]\na@b.com = x\n"
        )

        result = settings.load_settings(config)

        self.assertEqual(list(result.logins), ["a@b.com"])

    def test_a_login_that_shadows_a_default_key_is_kept(self):
        config = self.write_config(
            "[DEFAULT]\na@b.com = shared\n\n[logins]\na@b.com = mine\n"
        )

        result = settings.load_settings(config)

        self.assertEqual(list(result.logins), ["a@b.com"])

    def test_a_script_path_is_not_inherited_from_a_default_key(self):
        config = self.write_config(
            "[DEFAULT]\npath = shared.py\n\n[script:export]\nparams = --login {login}\n"
        )

        with self.assertRaises(settings.ConfigError):
            settings.load_settings(config)

    def test_the_history_path_defaults_next_to_the_config(self):
        config = self.write_config("[logins]\na@b.com =\n")

        result = settings.load_settings(config)

        self.assertEqual(result.history_path, config.parent / "query-history.ini")

    def test_an_explicit_history_path_is_kept(self):
        config = self.write_config("[logins]\na@b.com =\n")
        history = self.tmp / "elsewhere.ini"

        result = settings.load_settings(config, history)

        self.assertEqual(result.history_path, history)

    def test_a_relative_script_path_resolves_against_the_config_folder(self):
        config = self.write_config(
            "[script:export]\npath = scripts/example_export.py\nparams =\n"
        )

        result = settings.load_settings(config)

        self.assertEqual(
            result.scripts[0].resolved_path,
            (config.parent / "scripts" / "example_export.py").resolve(),
        )


class OutputDirTest(SettingsTestCase):
    def test_the_output_folder_defaults_to_the_config_folder(self):
        config = self.write_config("[logins]\nA =\n")

        result = settings.load_settings(config)

        self.assertIsNone(result.output_dir)
        self.assertEqual(result.output_folder, config.parent)

    def test_a_blank_output_dir_means_the_config_folder(self):
        config = self.write_config("[settings]\noutput_dir =\n")

        result = settings.load_settings(config)

        self.assertIsNone(result.output_dir)
        self.assertEqual(result.output_folder, config.parent)

    def test_a_relative_output_dir_resolves_against_the_config_folder(self):
        config = self.write_config("[settings]\noutput_dir = out\n")

        result = settings.load_settings(config)

        self.assertEqual(result.output_folder, (config.parent / "out").resolve())

    def test_an_absolute_output_dir_is_used_as_it_stands(self):
        target = self.tmp / "elsewhere"
        config = self.write_config(f"[settings]\noutput_dir = {target}\n")

        result = settings.load_settings(config)

        self.assertEqual(result.output_folder, target)


class SchemaSectionTest(SettingsTestCase):
    def test_the_section_is_read(self):
        config = self.write_config(
            "[schema]\npath = scripts/schema.py\n"
            "params = --login {login} --table {table}\n"
        )

        entry = settings.load_settings(config).schema

        self.assertEqual(entry.path, "scripts/schema.py")
        self.assertEqual(entry.params, "--login {login} --table {table}")
        self.assertIsNone(entry.python)
        self.assertEqual(
            entry.resolved_path, (config.parent / "scripts" / "schema.py").resolve()
        )

    def test_a_relative_path_resolves_against_the_config_folder(self):
        config = self.write_config("[schema]\npath = ../tools/schema.py\n")

        entry = settings.load_settings(config).schema

        self.assertEqual(
            entry.resolved_path, (config.parent / ".." / "tools" / "schema.py").resolve()
        )

    def test_an_absolute_path_is_kept(self):
        absolute = (self.tmp / "schema.py").resolve()
        config = self.write_config(f"[schema]\npath = {absolute}\n")

        self.assertEqual(settings.load_settings(config).schema.resolved_path, absolute)

    def test_a_configured_interpreter_is_kept(self):
        config = self.write_config(
            "[schema]\npath = schema.py\npython = C:/Python/python.exe\n"
        )

        self.assertEqual(
            settings.load_settings(config).schema.python, "C:/Python/python.exe"
        )

    def test_no_section_means_no_schema_tool(self):
        config = self.write_config("[logins]\nA =\n")

        self.assertIsNone(settings.load_settings(config).schema)

    def test_a_section_without_a_path_raises(self):
        config = self.write_config("[schema]\nparams = --login {login}\n")

        with self.assertRaises(settings.ConfigError):
            settings.load_settings(config)

    def test_an_unusable_params_template_raises(self):
        config = self.write_config(
            '[schema]\npath = schema.py\nparams = --table "{table}\n'
        )

        with self.assertRaises(settings.ConfigError):
            settings.load_settings(config)

    def test_a_path_is_not_inherited_from_a_default_key(self):
        config = self.write_config(
            "[DEFAULT]\npath = shared.py\n\n[schema]\nparams = --table {table}\n"
        )

        with self.assertRaises(settings.ConfigError):
            settings.load_settings(config)

    def test_a_schema_section_is_not_a_script(self):
        config = self.write_config("[schema]\npath = schema.py\n")

        self.assertEqual(settings.load_settings(config).scripts, ())


class ObjectsSectionTest(SettingsTestCase):
    def test_the_objects_section_is_read(self):
        config = self.write_config(
            "[objects]\npath = scripts/example_objects.py\nparams = --login {login}\n"
        )

        result = settings.load_settings(config)

        self.assertIsNotNone(result.objects)
        self.assertEqual(result.objects.path, "scripts/example_objects.py")
        self.assertEqual(result.objects.params, "--login {login}")
        self.assertIsNone(result.objects.python)
        self.assertEqual(
            result.objects.resolved_path,
            (config.parent / "scripts" / "example_objects.py").resolve(),
        )

    def test_no_objects_section_gives_none(self):
        config = self.write_config(CONFIG)

        self.assertIsNone(settings.load_settings(config).objects)

    def test_an_objects_section_with_no_path_is_an_error(self):
        config = self.write_config("[objects]\nparams = --login {login}\n")

        with self.assertRaises(settings.ConfigError) as caught:
            settings.load_settings(config)

        self.assertIn("has no 'path'", str(caught.exception))

    def test_an_unusable_params_template_is_an_error(self):
        config = self.write_config('[objects]\npath = o.py\nparams = --login "{login}\n')

        with self.assertRaises(settings.ConfigError):
            settings.load_settings(config)

    def test_the_interpreter_can_be_overridden(self):
        config = self.write_config(
            "[objects]\npath = o.py\nparams = --login {login}\n"
            "python = C:/Python312/python.exe\n"
        )

        result = settings.load_settings(config)

        self.assertEqual(result.objects.python, "C:/Python312/python.exe")
