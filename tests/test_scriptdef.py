"""Tests for turning a parameter template into a real argument list."""

import sys
import unittest
from pathlib import Path

from soqlrunner import scriptdef
from soqlrunner.settings import ObjectsEntry, SchemaEntry, ScriptEntry


def make_entry(params: str, python: str | None = None) -> ScriptEntry:
    return ScriptEntry(
        name="export",
        path="scripts/example_export.py",
        params=params,
        description="",
        python=python,
        resolved_path=Path("C:/work/scripts/example_export.py"),
    )


class TokenizeTest(unittest.TestCase):
    def test_splits_on_whitespace(self):
        self.assertEqual(
            scriptdef.tokenize_params("--login {login} --soql {soql}"),
            ["--login", "{login}", "--soql", "{soql}"],
        )

    def test_keeps_a_quoted_region_together(self):
        self.assertEqual(
            scriptdef.tokenize_params('--soql "SELECT Id FROM Account"'),
            ["--soql", "SELECT Id FROM Account"],
        )

    def test_keeps_windows_backslashes(self):
        self.assertEqual(
            scriptdef.tokenize_params(r'--out "C:\temp\out.csv"'),
            ["--out", r"C:\temp\out.csv"],
        )

    def test_an_empty_template_gives_no_tokens(self):
        self.assertEqual(scriptdef.tokenize_params(""), [])


class SubstituteTest(unittest.TestCase):
    def test_replaces_the_tokens_inside_a_token(self):
        self.assertEqual(
            scriptdef.substitute(["--login={login}", "--soql={soql}"], "a@b.com", "SELECT 1"),
            ["--login=a@b.com", "--soql=SELECT 1"],
        )

    def test_a_query_containing_braces_is_not_rescanned(self):
        tokens = scriptdef.tokenize_params('--soql "{soql}"')

        result = scriptdef.substitute(tokens, "a@b.com", "SELECT '{login}' FROM Account")

        self.assertEqual(result, ["--soql", "SELECT '{login}' FROM Account"])

    def test_a_query_with_spaces_stays_one_argument(self):
        tokens = scriptdef.tokenize_params('--soql "{soql}"')

        result = scriptdef.substitute(tokens, "a@b.com", "SELECT Id FROM Account WHERE x = 1")

        self.assertEqual(result, ["--soql", "SELECT Id FROM Account WHERE x = 1"])

    def test_a_query_with_quotes_and_shell_characters_stays_one_argument(self):
        query = "SELECT Id FROM Account WHERE X = \"a b\" AND Y LIKE '%a&b%' AND Z = 'x|y'"

        tokens = scriptdef.tokenize_params('--soql "{soql}"')
        result = scriptdef.substitute(tokens, "a@b.com", query)

        self.assertEqual(result, ["--soql", query])

    def test_a_quote_inside_a_token_stays_one_argument(self):
        tokens = scriptdef.tokenize_params('--soql="{soql}"')

        result = scriptdef.substitute(tokens, "a@b.com", "SELECT Id FROM Account")

        self.assertEqual(result, ["--soql=SELECT Id FROM Account"])

    def test_an_unterminated_quote_is_rejected(self):
        with self.assertRaises(ValueError):
            scriptdef.tokenize_params('--soql "SELECT Id')

    def test_an_apostrophe_in_a_value_is_not_a_quote(self):
        tokens = scriptdef.tokenize_params("--name O'Brien --soql {soql}")

        self.assertEqual(
            tokens, ["--name", "O'Brien", "--soql", "{soql}"]
        )

    def test_an_empty_quoted_region_stays_an_empty_argument(self):
        tokens = scriptdef.tokenize_params('--prefix "" --soql "{soql}"')

        self.assertEqual(tokens, ["--prefix", "", "--soql", "{soql}"])

    def test_a_quoted_value_with_its_own_quote_is_rejected(self):
        with self.assertRaises(ValueError):
            scriptdef.tokenize_params("--name 'O'Brien'")

    def test_a_double_quoted_value_with_its_own_quote_is_rejected(self):
        with self.assertRaises(ValueError):
            scriptdef.tokenize_params('--name "O"Brien"')

    def test_a_login_containing_a_placeholder_is_not_rewritten(self):
        tokens = scriptdef.tokenize_params("--login {login} --soql {soql}")

        result = scriptdef.substitute(tokens, "{soql}", "SELECT 1")

        self.assertEqual(result, ["--login", "{soql}", "--soql", "SELECT 1"])


class BuildArgvTest(unittest.TestCase):
    def test_uses_the_running_interpreter_and_the_script(self):
        entry = make_entry("--login {login}")

        argv = scriptdef.build_argv(entry, "a@b.com", "SELECT 1")

        self.assertEqual(argv[0], sys.executable)
        self.assertEqual(argv[1], str(entry.resolved_path))
        self.assertEqual(argv[2:], ["--login", "a@b.com"])

    def test_honours_a_configured_interpreter(self):
        entry = make_entry("--login {login}", python="C:/Python/python.exe")

        argv = scriptdef.build_argv(entry, "a@b.com", "SELECT 1")

        self.assertEqual(argv[0], "C:/Python/python.exe")

    def test_a_template_without_the_query_token_passes_no_query(self):
        entry = make_entry("--login {login}")

        argv = scriptdef.build_argv(entry, "a@b.com", "SELECT 1")

        self.assertEqual(argv[2:], ["--login", "a@b.com"])


class DescribeCommandTest(unittest.TestCase):
    def test_quotes_an_argument_with_spaces(self):
        self.assertEqual(scriptdef.describe_command(["a b", "c"]), '"a b" c')


def make_schema_entry(params: str, python: str | None = None) -> SchemaEntry:
    return SchemaEntry(
        path="scripts/schema.py",
        params=params,
        python=python,
        resolved_path=Path("C:/work/scripts/schema.py"),
    )


class BuildSchemaArgvTest(unittest.TestCase):
    def test_uses_the_running_interpreter_and_the_tool(self):
        entry = make_schema_entry("--login {login} --table {table}")

        argv = scriptdef.build_schema_argv(entry, "a@b.com", "Account")

        self.assertEqual(argv[0], sys.executable)
        self.assertEqual(argv[1], str(entry.resolved_path))
        self.assertEqual(argv[2:], ["--login", "a@b.com", "--table", "Account"])

    def test_honours_a_configured_interpreter(self):
        entry = make_schema_entry("--table {table}", python="C:/Python/python.exe")

        argv = scriptdef.build_schema_argv(entry, "a@b.com", "Account")

        self.assertEqual(argv[0], "C:/Python/python.exe")

    def test_a_quoted_value_stays_one_argument(self):
        entry = make_schema_entry('--table "{table}"')

        argv = scriptdef.build_schema_argv(entry, "a@b.com", "Custom_Object__c")

        self.assertEqual(argv[2:], ["--table", "Custom_Object__c"])

    def test_a_table_name_holding_a_placeholder_is_not_rewritten(self):
        entry = make_schema_entry("--login {login} --table {table}")

        argv = scriptdef.build_schema_argv(entry, "a@b.com", "{login}")

        self.assertEqual(argv[2:], ["--login", "a@b.com", "--table", "{login}"])

    def test_a_template_without_the_table_token_passes_no_table(self):
        entry = make_schema_entry("--login {login}")

        argv = scriptdef.build_schema_argv(entry, "a@b.com", "Account")

        self.assertEqual(argv[2:], ["--login", "a@b.com"])

    def test_the_query_token_is_not_a_schema_placeholder(self):
        entry = make_schema_entry("--table {table} --soql {soql}")

        argv = scriptdef.build_schema_argv(entry, "a@b.com", "Account")

        self.assertEqual(argv[2:], ["--table", "Account", "--soql", "{soql}"])


class BuildObjectsArgvTest(unittest.TestCase):
    def make_entry(self, params: str, python: str | None = None) -> ObjectsEntry:
        return ObjectsEntry(
            path="scripts/example_objects.py",
            params=params,
            python=python,
            resolved_path=Path("C:/work/scripts/example_objects.py"),
        )

    def test_the_login_is_passed(self):
        argv = scriptdef.build_objects_argv(
            self.make_entry("--login {login}"), "a@b.com"
        )

        self.assertEqual(argv[0], sys.executable)
        self.assertEqual(
            argv[1:], ["C:/work/scripts/example_objects.py", "--login", "a@b.com"]
        )

    def test_the_interpreter_can_be_overridden(self):
        argv = scriptdef.build_objects_argv(
            self.make_entry("--login {login}", python="C:/Python312/python.exe"),
            "a@b.com",
        )

        self.assertEqual(argv[0], "C:/Python312/python.exe")
