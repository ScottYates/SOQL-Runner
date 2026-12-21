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

class SqlServerSettingsTest(SettingsTestCase):
    CONFIG = """\
[sqlserver:Reporting]
server = SQL01\\SQLEXPRESS
database = Reporting
user = scott
password = secret

[sqlserver:Warehouse]
server = SQL02
database = Warehouse
encrypt = no
trust_server_certificate = off
"""

    def test_every_section_becomes_a_server(self):
        config = self.write_config(self.CONFIG)

        result = settings.load_settings(config)

        self.assertEqual([entry.name for entry in result.servers], ["Reporting", "Warehouse"])

    def test_a_full_section_is_read(self):
        config = self.write_config(self.CONFIG)

        entry = settings.load_settings(config).servers[0]

        self.assertEqual(entry.server, "SQL01\\SQLEXPRESS")
        self.assertEqual(entry.database, "Reporting")
        self.assertEqual(entry.user, "scott")
        self.assertEqual(entry.password, "secret")
        self.assertEqual(entry.driver, settings.DEFAULT_SQL_DRIVER)
        self.assertTrue(entry.encrypt)
        self.assertTrue(entry.trust_server_certificate)

    def test_a_section_with_no_user_is_windows_authentication(self):
        config = self.write_config(self.CONFIG)

        entry = settings.load_settings(config).servers[1]

        self.assertIsNone(entry.user)
        self.assertIsNone(entry.password)
        self.assertFalse(entry.encrypt)
        self.assertFalse(entry.trust_server_certificate)

    def test_a_config_with_no_server_section_has_none(self):
        config = self.write_config(CONFIG)

        self.assertEqual(settings.load_settings(config).servers, ())

    def test_a_section_without_a_server_is_an_error(self):
        config = self.write_config("[sqlserver:Broken]\ndatabase = Reporting\n")

        with self.assertRaises(settings.ConfigError):
            settings.load_settings(config)

    def test_a_section_without_a_database_is_an_error(self):
        config = self.write_config("[sqlserver:Broken]\nserver = SQL01\n")

        with self.assertRaises(settings.ConfigError):
            settings.load_settings(config)

    def test_a_flag_that_is_not_yes_or_no_is_an_error(self):
        config = self.write_config(
            "[sqlserver:Broken]\nserver = SQL01\ndatabase = D\nencrypt = maybe\n"
        )

        with self.assertRaises(settings.ConfigError):
            settings.load_settings(config)

    def test_the_table_prefix_defaults_to_sfex(self):
        config = self.write_config(CONFIG)

        self.assertEqual(settings.load_settings(config).sql_table_prefix, "SFEX_")

    def test_the_table_prefix_can_be_set(self):
        config = self.write_config("[settings]\nsql_table_prefix = STG_\n")

        self.assertEqual(settings.load_settings(config).sql_table_prefix, "STG_")

    def test_an_empty_table_prefix_turns_the_rule_off(self):
        config = self.write_config("[settings]\nsql_table_prefix =\n")

        self.assertEqual(settings.load_settings(config).sql_table_prefix, "")

    def test_a_section_written_in_capitals_is_read(self):
        config = self.write_config(
            "[SQLSERVER:UAT]\n"
            "SERVER   = usilg01-dwd203\n"
            "DATABASE = WRBDI\n"
            "USER     = \n"
            "PASSWORD =\n"
        )

        result = settings.load_settings(config)

        self.assertEqual([entry.name for entry in result.servers], ["UAT"])
        entry = result.servers[0]
        self.assertEqual(entry.server, "usilg01-dwd203")
        self.assertEqual(entry.database, "WRBDI")
        self.assertIsNone(entry.user)
        self.assertIsNone(entry.password)

    def test_the_keys_of_a_server_section_ignore_case(self):
        config = self.write_config(
            "[sqlserver:Mixed]\nServer = SQL01\nDataBase = D\nEncrypt = No\n"
            "Trust_Server_Certificate = Off\n"
        )

        entry = settings.load_settings(config).servers[0]

        self.assertEqual(entry.name, "Mixed")
        self.assertEqual(entry.server, "SQL01")
        self.assertEqual(entry.database, "D")
        self.assertFalse(entry.encrypt)
        self.assertFalse(entry.trust_server_certificate)

    def test_a_capitals_section_without_a_server_is_still_an_error(self):
        config = self.write_config("[SQLSERVER:UAT]\nDATABASE = WRBDI\n")

        with self.assertRaises(settings.ConfigError) as caught:
            settings.load_settings(config)

        self.assertIn("has no 'server'", str(caught.exception))

    def test_a_driver_key_that_is_left_out_is_not_configured(self):
        config = self.write_config(self.CONFIG)

        entry = settings.load_settings(config).servers[0]

        self.assertEqual(entry.driver, settings.DEFAULT_SQL_DRIVER)
        self.assertFalse(entry.driver_configured)

    def test_a_driver_key_that_is_written_is_configured(self):
        config = self.write_config(
            "[sqlserver:D]\nserver = S\ndatabase = D\n"
            "driver = ODBC Driver 17 for SQL Server\n"
        )

        entry = settings.load_settings(config).servers[0]

        self.assertEqual(entry.driver, "ODBC Driver 17 for SQL Server")
        self.assertTrue(entry.driver_configured)

    def test_the_batch_size_defaults_to_a_thousand(self):
        config = self.write_config(CONFIG)

        self.assertEqual(settings.DEFAULT_SQL_BATCH_SIZE, 1000)
        self.assertEqual(settings.load_settings(config).sql_batch_size, 1000)

    def test_the_batch_size_can_be_set(self):
        config = self.write_config("[settings]\nsql_batch_size = 5000\n")

        self.assertEqual(settings.load_settings(config).sql_batch_size, 5000)

    def test_a_batch_size_written_in_capitals_is_read(self):
        config = self.write_config("[settings]\nSQL_BATCH_SIZE = 250\n")

        self.assertEqual(settings.load_settings(config).sql_batch_size, 250)

    def test_a_batch_size_that_is_not_a_number_is_an_error(self):
        config = self.write_config("[settings]\nsql_batch_size = many\n")

        with self.assertRaises(settings.ConfigError) as caught:
            settings.load_settings(config)

        self.assertIn("sql_batch_size is not a number", str(caught.exception))

    def test_a_batch_size_below_one_is_an_error(self):
        config = self.write_config("[settings]\nsql_batch_size = 0\n")

        with self.assertRaises(settings.ConfigError) as caught:
            settings.load_settings(config)

        self.assertIn("sql_batch_size must be at least 1", str(caught.exception))

    def test_the_text_step_defaults_to_fifty(self):
        config = self.write_config(CONFIG)

        self.assertEqual(settings.DEFAULT_SQL_TEXT_STEP, 50)
        self.assertEqual(settings.load_settings(config).sql_text_step, 50)

    def test_the_text_step_can_be_set(self):
        config = self.write_config("[settings]\nsql_text_step = 10\n")

        self.assertEqual(settings.load_settings(config).sql_text_step, 10)

    def test_a_text_step_written_in_capitals_is_read(self):
        config = self.write_config("[settings]\nSQL_TEXT_STEP = 25\n")

        self.assertEqual(settings.load_settings(config).sql_text_step, 25)

    def test_a_text_step_that_is_not_a_number_is_an_error(self):
        config = self.write_config("[settings]\nsql_text_step = round\n")

        with self.assertRaises(settings.ConfigError) as caught:
            settings.load_settings(config)

        self.assertIn("sql_text_step is not a number", str(caught.exception))

    def test_a_text_step_below_one_is_an_error(self):
        config = self.write_config("[settings]\nsql_text_step = 0\n")

        with self.assertRaises(settings.ConfigError) as caught:
            settings.load_settings(config)

        self.assertIn("sql_text_step must be at least 1", str(caught.exception))
