# SOQL Runner Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A tkinter desktop tool that lists logins from a config file, keeps a per-login SOQL query history in a second config file, runs a Python script defined in the config with the login and query substituted into its parameter template, and shows the captured output in its own window with a search function.

**Architecture:** A thin tkinter layer over four pure-Python modules that hold every rule that can fail silently: `settings.py` reads the config, `scriptdef.py` expands the parameter template into an argument list, `history.py` stores queries per login, `runner.py` starts the child process and streams its output. The GUI lives in `ui.py` (main window), `output.py` (output window plus the search functions it calls) and `dialogs.py` (modal prompts). The search matching rules are module-level functions in `output.py` so they can be tested without creating a window.

**Tech Stack:** Python 3.12, tkinter 8.6 (ships with Python), `configparser`, `subprocess`, `re`, `unittest`. No third-party packages.

**Spec:** `docs/superpowers/specs/2026-12-15-soql-runner-design.md`

## Global Constraints

- Standard library only. No `pip install`, no third-party imports anywhere, including in tests.
- Python 3.12 with tkinter 8.6 is the target. Confirm with `python --version` and `python -c "import tkinter; print(tkinter.TkVersion)"` before starting.
- Every test file lives under `tests/`. Every temporary fixture directory lives under `tests/.tmp/`. Nothing is written to `%TEMP%`.
- `configparser` is always created with `interpolation=None` and `optionxform = str`. A SOQL query containing `%` must load, and a login name must keep its case.
- A `[DEFAULT]` section in the config file is ignored. Its keys are cleared from the parser after reading, because configparser would otherwise leak them into every other section: as phantom logins, and as a script section silently inheriting a `path` it does not define.
- The package is `soqlrunner`. The entry script is `soql_runner.py`. Never give a module the same name as the package.
- The child process runs with the script's own folder as its working directory, and its argument list is passed to `subprocess.Popen` as a list. Never build a shell command string.
- Parameter templates are expanded by replacing the literal text `{login}` and `{soql}` inside each token after tokenising. Never use `str.format` on a query.
- The tokeniser keeps a quoted region in one token wherever the quote appears, whether it opens the token (`--soql "{soql}"`) or sits inside it (`--soql="{soql}"`), and removes the quote characters. Backslashes are never escapes, so a Windows path survives intact.
- Files are written with `encoding="utf-8"`. History files are written with `newline="\n"`.
- Config and history files are READ with `encoding="utf-8-sig"`, which accepts a file with or without a UTF-8 byte order mark. PowerShell 5.1 and several editors write a BOM by default, and a BOM would otherwise make the file look like it has no sections at all.
- One conventional commit per task. Nothing is pushed.
- The GUI is not unit tested beyond a construction smoke test. Its wiring is checked by hand.

---

## File Structure

| File | Responsibility |
| --- | --- |
| `soql_runner.py` | Entry point: parses arguments, loads the config with recovery, opens the window. |
| `soqlrunner/__init__.py` | Empty package marker. |
| `soqlrunner/settings.py` | Reads the config file into `Settings`, `Login` and `ScriptEntry` objects. |
| `soqlrunner/scriptdef.py` | Tokenises and expands a parameter template into an argument list. |
| `soqlrunner/history.py` | Stores and retrieves the saved queries for each login. |
| `soqlrunner/runner.py` | Starts the child process and hands its output over line by line. |
| `soqlrunner/output.py` | The output window, plus the `find_matches` search rules. |
| `soqlrunner/ui.py` | The main window, wiring the widgets to the core. |
| `soqlrunner/dialogs.py` | Modal prompts and opening a folder in the file explorer. |
| `config/soql-runner.ini` | The hand-edited config: logins, script entries, settings. |
| `config/query-history.ini` | The generated history, one section per login. |
| `scripts/example_export.py` | Example target script, prints what it was given. |
| `tests/test_*.py` | One test file per module. |
| `README.md` | How to run it and how to configure it. |

---

### Task 1: Configuration reader

**Files:**
- Create: `soqlrunner/__init__.py`
- Create: `soqlrunner/settings.py`
- Test: `tests/test_settings.py`
- Modify: `.gitignore`

**Interfaces:**
- Consumes: nothing. This is the first task.
- Produces:
  - `settings.ConfigError(path: Path, message: str)`, with `.path` and `.message` attributes.
  - `settings.Login(name: str, description: str)`, a frozen dataclass.
  - `settings.ScriptEntry(name: str, path: str, params: str, description: str, python: str | None, resolved_path: Path)`, a frozen dataclass.
  - `settings.Settings(config_path: Path, history_path: Path, logins: tuple[Login, ...], scripts: tuple[ScriptEntry, ...], history_limit: int)`, a frozen dataclass.
  - `settings.make_parser() -> configparser.ConfigParser`
  - `settings.default_config_path() -> Path`
  - `settings.default_history_path(config_path: Path) -> Path`
  - `settings.resolve_script_path(config_path: Path, raw_path: str) -> Path`
  - `settings.load_settings(config_path: Path, history_path: Path | None = None) -> Settings`

- [ ] **Step 1: Create the package and keep scratch files out of the repo**

Run this in PowerShell from the project root:

```powershell
New-Item -ItemType Directory -Force -Path soqlrunner, tests | Out-Null
```

Create `soqlrunner/__init__.py` as an empty file.

Add `tests/.tmp/` to `.gitignore`.

- [ ] **Step 2: Write the failing test**

Create `tests/test_settings.py`:

```python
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

        self.assertEqual(
            [login.name for login in result.logins],
            ["Scott@Example.com", "ops@example.com"],
        )
        self.assertEqual(result.logins[0].description, "Primary account")
        self.assertEqual(result.logins[1].description, "")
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

        self.assertEqual(result.logins[0].name, "Scott@Example.com")

    def test_a_percent_sign_in_a_value_is_allowed(self):
        config = self.write_config("[logins]\na@b.com = Name LIKE '%x%'\n")

        result = settings.load_settings(config)

        self.assertEqual(result.logins[0].description, "Name LIKE '%x%'")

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

        self.assertEqual(result.logins[0].name, "a@b.com")

    def test_keys_in_a_default_section_are_not_logins(self):
        config = self.write_config(
            "[DEFAULT]\npath = shared.py\n\n[logins]\na@b.com = x\n"
        )

        result = settings.load_settings(config)

        self.assertEqual([login.name for login in result.logins], ["a@b.com"])

    def test_a_login_that_shadows_a_default_key_is_kept(self):
        config = self.write_config(
            "[DEFAULT]\na@b.com = shared\n\n[logins]\na@b.com = mine\n"
        )

        result = settings.load_settings(config)

        self.assertEqual([login.name for login in result.logins], ["a@b.com"])
        self.assertEqual(result.logins[0].description, "mine")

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
```

- [ ] **Step 3: Run the test to verify it fails**

Run: `python -m unittest discover -s tests -t . -v -p "test_settings.py"`

Expected: ERROR, `ModuleNotFoundError: No module named 'soqlrunner'`

- [ ] **Step 4: Write the implementation**

Create `soqlrunner/settings.py`:

```python
"""Read the SOQL Runner configuration file.

The file is an INI file read with interpolation disabled, so a SOQL query
containing a percent sign is safe, and with option key casing left alone,
so a login name keeps the case it was written with.
"""

from __future__ import annotations

import configparser
from dataclasses import dataclass
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CONFIG_NAME = "soql-runner.ini"
DEFAULT_HISTORY_NAME = "query-history.ini"
DEFAULT_HISTORY_LIMIT = 100


class ConfigError(Exception):
    """The configuration file is missing or cannot be parsed."""

    def __init__(self, path: Path, message: str) -> None:
        super().__init__(f"{path}: {message}")
        self.path = Path(path)
        self.message = message


@dataclass(frozen=True)
class Login:
    """One login name from the config, with an optional description."""

    name: str
    description: str


@dataclass(frozen=True)
class ScriptEntry:
    """One runnable script from the config."""

    name: str
    path: str
    params: str
    description: str
    python: str | None
    resolved_path: Path


@dataclass(frozen=True)
class Settings:
    """Everything the tool needs to start."""

    config_path: Path
    history_path: Path
    logins: tuple[Login, ...]
    scripts: tuple[ScriptEntry, ...]
    history_limit: int


def make_parser() -> configparser.ConfigParser:
    """A parser configured for this tool's files."""
    parser = configparser.ConfigParser(interpolation=None)
    parser.optionxform = str
    return parser


def default_config_path() -> Path:
    """Where the config file lives when nothing is passed on the command line."""
    return PROJECT_ROOT / "config" / DEFAULT_CONFIG_NAME


def default_history_path(config_path: Path) -> Path:
    """The history file sits next to the config file."""
    return Path(config_path).parent / DEFAULT_HISTORY_NAME


def resolve_script_path(config_path: Path, raw_path: str) -> Path:
    """A relative script path is relative to the folder holding the config."""
    candidate = Path(raw_path)
    if candidate.is_absolute():
        return candidate
    return (Path(config_path).parent / candidate).resolve()


def _read_logins(parser: configparser.ConfigParser) -> tuple[Login, ...]:
    if not parser.has_section("logins"):
        return ()
    logins = []
    for name in parser.options("logins"):
        logins.append(Login(name=name, description=parser.get("logins", name, fallback="")))
    return tuple(logins)


def _read_scripts(parser: configparser.ConfigParser, config_path: Path) -> tuple[ScriptEntry, ...]:
    # Imported here because scriptdef imports this module for ScriptEntry.
    from .scriptdef import tokenize_params

    scripts = []
    for section in parser.sections():
        if not section.startswith("script:"):
            continue
        name = section.split(":", 1)[1].strip()
        if not name:
            continue
        raw_path = (parser.get(section, "path", fallback="") or "").strip()
        if not raw_path:
            raise ConfigError(config_path, f"section [{section}] has no 'path'")
        python = (parser.get(section, "python", fallback="") or "").strip()
        params = parser.get(section, "params", fallback="")
        try:
            tokenize_params(params)
        except ValueError as exc:
            # An unbalanced quote would otherwise crash the window at startup.
            raise ConfigError(
                config_path, f"section [{section}] has an unusable params template: {exc}"
            ) from exc
        scripts.append(
            ScriptEntry(
                name=name,
                path=raw_path,
                params=params,
                description=parser.get(section, "description", fallback=""),
                python=python or None,
                resolved_path=resolve_script_path(config_path, raw_path),
            )
        )
    return tuple(scripts)


def _read_history_limit(parser: configparser.ConfigParser, config_path: Path) -> int:
    if not parser.has_section("settings"):
        return DEFAULT_HISTORY_LIMIT
    raw = (parser.get("settings", "history_limit", fallback="") or "").strip()
    if not raw:
        return DEFAULT_HISTORY_LIMIT
    try:
        limit = int(raw)
    except ValueError as exc:
        raise ConfigError(config_path, f"history_limit is not a number: {raw!r}") from exc
    if limit < 0:
        raise ConfigError(config_path, f"history_limit must not be negative: {limit}")
    return limit


def load_settings(config_path: Path, history_path: Path | None = None) -> Settings:
    """Read the config file. Raises ConfigError when it cannot be used."""
    config_path = Path(config_path)
    if not config_path.is_file():
        raise ConfigError(config_path, "file not found")
    parser = make_parser()
    try:
        with config_path.open("r", encoding="utf-8-sig") as handle:
            parser.read_file(handle)
    except configparser.Error as exc:
        raise ConfigError(config_path, str(exc)) from exc
    except (OSError, UnicodeDecodeError) as exc:
        raise ConfigError(config_path, str(exc)) from exc
    # A [DEFAULT] section would otherwise leak its keys into every other
    # section: its options would be listed as logins, and a script section
    # with no path of its own would silently inherit one. The tool ignores it.
    parser.defaults().clear()
    return Settings(
        config_path=config_path,
        history_path=Path(history_path) if history_path else default_history_path(config_path),
        logins=_read_logins(parser),
        scripts=_read_scripts(parser, config_path),
        history_limit=_read_history_limit(parser, config_path),
    )
```

- [ ] **Step 5: Run the test to verify it passes**

Run: `python -m unittest discover -s tests -t . -v -p "test_settings.py"`

Expected: PASS, 19 tests, `OK`

- [ ] **Step 6: Commit**

```powershell
git add soqlrunner/__init__.py soqlrunner/settings.py tests/test_settings.py .gitignore
git commit -m "feat: read the runner configuration file"
```

---

### Task 2: Parameter template expansion

**Files:**
- Create: `soqlrunner/scriptdef.py`
- Test: `tests/test_scriptdef.py`

**Interfaces:**
- Consumes: `settings.ScriptEntry` from Task 1.
- Produces:
  - `scriptdef.LOGIN_TOKEN = "{login}"`, `scriptdef.SOQL_TOKEN = "{soql}"`
  - `scriptdef.tokenize_params(text: str) -> list[str]`
  - `scriptdef.substitute(tokens: list[str], login: str, soql: str) -> list[str]`
  - `scriptdef.build_argv(entry: ScriptEntry, login: str, soql: str) -> list[str]`
  - `scriptdef.describe_command(argv: list[str]) -> str`

- [ ] **Step 1: Write the failing test**

Create `tests/test_scriptdef.py`:

```python
"""Tests for turning a parameter template into a real argument list."""

import sys
import unittest
from pathlib import Path

from soqlrunner import scriptdef
from soqlrunner.settings import ScriptEntry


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
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `python -m unittest discover -s tests -t . -v -p "test_scriptdef.py"`

Expected: ERROR, `ModuleNotFoundError: No module named 'soqlrunner.scriptdef'`

- [ ] **Step 3: Write the implementation**

Create `soqlrunner/scriptdef.py`:

```python
"""Turn a script's parameter template into a real argument list.

The template is tokenised first, so a quoted query stays in one piece, and
the placeholders are replaced inside each token afterwards, so the query is
never re-read as a template.
"""

from __future__ import annotations

import re
import subprocess
import sys

from .settings import ScriptEntry

LOGIN_TOKEN = "{login}"
SOQL_TOKEN = "{soql}"

_PLACEHOLDER = re.compile(r"\{login\}|\{soql\}")


def tokenize_params(text: str) -> list[str]:
    """Split a parameter template into tokens.

    Whitespace separates tokens. A quoted region stays in one token even when
    it holds spaces, and the quote characters are removed, whether the quote
    opens the token or sits inside it after an equals sign. Backslashes are
    never treated as escapes, so a Windows path survives intact.

    A quote only opens a region at the start of a token or straight after an
    equals sign, so an apostrophe in a plain value is just a character. A
    quoted value that contains its own quote character is rejected rather
    than guessed at.

    Raises ValueError when a quote is never closed.
    """
    tokens: list[str] = []
    current: list[str] = []
    started = False
    closed = False
    quote: str | None = None
    for index, char in enumerate(text):
        if quote is not None:
            if char == quote:
                quote = None
                closed = True
            else:
                current.append(char)
            continue
        if char in "\"'":
            previous = text[index - 1] if index else ""
            if not started or previous == "=":
                quote = char
                started = True
                continue
            if closed:
                raise ValueError(
                    "a quoted value in the parameter template contains its own "
                    f"quote character: {text!r}"
                )
            current.append(char)
            started = True
            continue
        if char.isspace():
            if started:
                tokens.append("".join(current))
                current = []
                started = False
                closed = False
            continue
        if closed:
            raise ValueError(
                "a quoted value in the parameter template contains its own "
                f"quote character: {text!r}"
            )
        current.append(char)
        started = True
    if quote is not None:
        raise ValueError(f"unterminated quote in the parameter template: {text!r}")
    if started:
        tokens.append("".join(current))
    return tokens


def substitute(tokens: list[str], login: str, soql: str) -> list[str]:
    """Replace the login and query placeholders inside each token.

    One pass, so a login that happens to contain the text {soql} is not
    rewritten by the query.
    """
    values = {LOGIN_TOKEN: login, SOQL_TOKEN: soql}
    return [
        _PLACEHOLDER.sub(lambda match: values[match.group(0)], token)
        for token in tokens
    ]


def build_argv(entry: ScriptEntry, login: str, soql: str) -> list[str]:
    """The full command line for a run: interpreter, script, then the parameters."""
    interpreter = entry.python or sys.executable
    arguments = substitute(tokenize_params(entry.params), login, soql)
    return [interpreter, str(entry.resolved_path), *arguments]


def describe_command(argv: list[str]) -> str:
    """A readable rendering of a command line for the status line.

    This is the Windows command line quoting, which is what the user sees and
    can copy on this machine.
    """
    return subprocess.list2cmdline(list(argv))
```

- [ ] **Step 4: Run the test to verify it passes**

Run: `python -m unittest discover -s tests -t . -v -p "test_scriptdef.py"`

Expected: PASS, 19 tests, `OK`

- [ ] **Step 5: Run the whole suite**

Run: `python -m unittest discover -s tests -t . -v`

Expected: 38 tests, `OK`

- [ ] **Step 6: Commit**

```powershell
git add soqlrunner/scriptdef.py tests/test_scriptdef.py
git commit -m "feat: expand script parameter templates"
```

---

### Task 3: Per-login query history

**Files:**
- Create: `soqlrunner/history.py`
- Test: `tests/test_history.py`

**Interfaces:**
- Consumes: nothing from earlier tasks. `History` takes a `Path` and a `limit`.
- Produces:
  - `history.HistoryError(path: Path, message: str)`, with `.path` and `.message`.
  - `history.encode_query(query: str) -> str` and `history.decode_query(value: str) -> str`
  - `history.History(path: Path, limit: int = 100)` with `.path`, `.limit`, `.load()`, `.save()`, `.queries(login) -> list[str]`, `.add(login, query)`, `.clear(login)`

- [ ] **Step 1: Write the failing test**

Create `tests/test_history.py`:

```python
"""Tests for the per-login query history."""

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

from soqlrunner import history

PROJECT_ROOT = Path(__file__).resolve().parent.parent
TMP_ROOT = PROJECT_ROOT / "tests" / ".tmp"


class HistoryTestCase(unittest.TestCase):
    def setUp(self):
        TMP_ROOT.mkdir(parents=True, exist_ok=True)
        self._scratch = TemporaryDirectory(dir=TMP_ROOT)
        self.addCleanup(self._scratch.cleanup)
        self.tmp = Path(self._scratch.name)
        self.path = self.tmp / "query-history.ini"


class AddAndListTest(HistoryTestCase):
    def test_queries_are_kept_per_login(self):
        store = history.History(self.path, limit=10)

        store.add("a@b.com", "SELECT 1")
        store.add("c@d.com", "SELECT 2")

        self.assertEqual(store.queries("a@b.com"), ["SELECT 1"])
        self.assertEqual(store.queries("c@d.com"), ["SELECT 2"])
        self.assertEqual(store.queries("nobody"), [])

    def test_the_oldest_query_comes_first(self):
        store = history.History(self.path, limit=10)

        store.add("a@b.com", "first")
        store.add("a@b.com", "second")

        self.assertEqual(store.queries("a@b.com"), ["first", "second"])

    def test_the_limit_drops_the_oldest(self):
        store = history.History(self.path, limit=2)

        for query in ("one", "two", "three"):
            store.add("a@b.com", query)

        self.assertEqual(store.queries("a@b.com"), ["two", "three"])

    def test_a_limit_of_zero_keeps_nothing(self):
        store = history.History(self.path, limit=0)

        store.add("a@b.com", "one")

        self.assertEqual(store.queries("a@b.com"), [])

    def test_clear_removes_only_that_login(self):
        store = history.History(self.path, limit=10)
        store.add("a@b.com", "one")
        store.add("c@d.com", "two")

        store.clear("a@b.com")

        self.assertEqual(store.queries("a@b.com"), [])
        self.assertEqual(store.queries("c@d.com"), ["two"])


class SaveAndLoadTest(HistoryTestCase):
    def test_queries_survive_a_round_trip(self):
        store = history.History(self.path, limit=10)
        store.add("Scott@Example.com", "SELECT Id\nFROM Account")
        store.add("Scott@Example.com", "SELECT Name FROM Contact WHERE x LIKE '%y%'")
        store.add("Scott@Example.com", "SELECT # FROM Thing")

        store.save()
        reloaded = history.History(self.path, limit=10)
        reloaded.load()

        self.assertEqual(
            reloaded.queries("Scott@Example.com"),
            [
                "SELECT Id\nFROM Account",
                "SELECT Name FROM Contact WHERE x LIKE '%y%'",
                "SELECT # FROM Thing",
            ],
        )

    def test_the_login_name_keeps_its_case(self):
        store = history.History(self.path, limit=10)
        store.add("Scott@Example.com", "SELECT 1")

        store.save()
        reloaded = history.History(self.path, limit=10)
        reloaded.load()

        self.assertEqual(reloaded.queries("Scott@Example.com"), ["SELECT 1"])
        self.assertEqual(reloaded.queries("scott@example.com"), [])

    def test_logins_called_default_and_default_login_both_survive(self):
        store = history.History(self.path, limit=10)
        store.add("DEFAULT", "SELECT 1")
        store.add("default-login", "SELECT 2")

        store.save()
        reloaded = history.History(self.path, limit=10)
        reloaded.load()

        self.assertEqual(reloaded.queries("DEFAULT"), ["SELECT 1"])
        self.assertEqual(reloaded.queries("default-login"), ["SELECT 2"])

    def test_two_logins_round_trip_through_one_file(self):
        store = history.History(self.path, limit=10)
        store.add("a@b.com", "SELECT 1")
        store.add("c@d.com", "SELECT 2")

        store.save()
        reloaded = history.History(self.path, limit=10)
        reloaded.load()

        self.assertEqual(reloaded.queries("a@b.com"), ["SELECT 1"])
        self.assertEqual(reloaded.queries("c@d.com"), ["SELECT 2"])

    def test_the_limit_also_applies_when_loading(self):
        store = history.History(self.path, limit=10)
        for query in ("one", "two", "three"):
            store.add("a@b.com", query)
        store.save()

        reloaded = history.History(self.path, limit=2)
        reloaded.load()

        self.assertEqual(reloaded.queries("a@b.com"), ["two", "three"])

    def test_a_limit_of_zero_keeps_nothing_when_loading(self):
        store = history.History(self.path, limit=10)
        store.add("a@b.com", "SELECT 1")
        store.save()

        reloaded = history.History(self.path, limit=0)
        reloaded.load()

        self.assertEqual(reloaded.queries("a@b.com"), [])

    def test_a_missing_file_loads_as_empty(self):
        store = history.History(self.tmp / "nothing.ini", limit=10)

        store.load()

        self.assertEqual(store.queries("a@b.com"), [])

    def test_a_failed_write_leaves_the_saved_file_alone(self):
        store = history.History(self.path, limit=10)
        store.add("a@b.com", "SELECT 1")
        store.save()
        before = self.path.read_text(encoding="utf-8")
        store.add("a@b.com", "SELECT 2")

        with mock.patch.object(history.os, "replace", side_effect=OSError("disk full")):
            with self.assertRaises(OSError):
                store.save()

        self.assertEqual(self.path.read_text(encoding="utf-8"), before)
        self.assertFalse(self.path.with_name(self.path.name + ".tmp").exists())

    def test_an_unreadable_file_raises(self):
        self.path.write_text("this is not an ini file\n", encoding="utf-8")
        store = history.History(self.path, limit=10)

        with self.assertRaises(history.HistoryError):
            store.load()

    def test_a_default_section_does_not_leak_into_other_logins(self):
        self.path.write_text(
            "[DEFAULT]\nq = shared\n\n[a@b.com]\n1 = SELECT 1\n", encoding="utf-8"
        )
        store = history.History(self.path, limit=10)

        store.load()

        self.assertEqual(store.queries("a@b.com"), ["SELECT 1"])


class EscapeTest(unittest.TestCase):
    def test_a_query_is_flattened_onto_one_line(self):
        self.assertEqual(history.encode_query("SELECT Id\nFROM Account"), "SELECT Id\\nFROM Account")

    def test_the_flattened_query_reads_back(self):
        self.assertEqual(history.decode_query("SELECT Id\\nFROM Account"), "SELECT Id\nFROM Account")

    def test_a_backslash_survives(self):
        self.assertEqual(history.decode_query(history.encode_query("a\\b")), "a\\b")

    def test_a_trailing_backslash_survives(self):
        self.assertEqual(history.decode_query(history.encode_query("a\\")), "a\\")
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `python -m unittest discover -s tests -t . -v -p "test_history.py"`

Expected: ERROR, `ModuleNotFoundError: No module named 'soqlrunner.history'`

- [ ] **Step 3: Write the implementation**

Create `soqlrunner/history.py`:

```python
"""Per-login query history, kept in its own INI file.

One section per login with numbered keys in order, so the file stays
readable and can be edited by hand. A query is flattened onto one line so
it cannot break the file structure.
"""

from __future__ import annotations

import configparser
import os
from pathlib import Path

# The history file gives one section per login, so the name DEFAULT is not
# reserved here. Moving the parser's own default section out of the way lets
# a login called DEFAULT, and one called default-login, both round trip.
PARSER_DEFAULT_SECTION = "__soqlrunner_defaults__"

_ESCAPES = {"n": "\n", "r": "\r", "t": "\t", "\\": "\\"}


class HistoryError(Exception):
    """The history file exists but cannot be read."""

    def __init__(self, path: Path, message: str) -> None:
        super().__init__(f"{path}: {message}")
        self.path = Path(path)
        self.message = message


def encode_query(query: str) -> str:
    """Flatten a query onto one line so it can live in an INI value."""
    return (
        query.replace("\\", "\\\\")
        .replace("\n", "\\n")
        .replace("\r", "\\r")
        .replace("\t", "\\t")
    )


def decode_query(value: str) -> str:
    """Undo encode_query."""
    out = []
    index = 0
    while index < len(value):
        char = value[index]
        if char == "\\" and index + 1 < len(value):
            following = value[index + 1]
            out.append(_ESCAPES.get(following, "\\" + following))
            index += 2
        elif char == "\\":
            out.append("\\")
            index += 1
        else:
            out.append(char)
            index += 1
    return "".join(out)


def _sort_key(key: str) -> tuple[int, str]:
    return (int(key), "") if key.isdecimal() else (10 ** 9, key)


class History:
    """The saved queries for every login."""

    def __init__(self, path: Path, limit: int = 100) -> None:
        self.path = Path(path)
        self.limit = limit
        self._data: dict[str, list[str]] = {}

    def load(self) -> None:
        """Read the history file. A missing file simply means no history yet."""
        self._data = {}
        if not self.path.is_file():
            return
        parser = configparser.ConfigParser(
            interpolation=None, default_section=PARSER_DEFAULT_SECTION
        )
        parser.optionxform = str
        try:
            with self.path.open("r", encoding="utf-8-sig") as handle:
                parser.read_file(handle)
        except configparser.Error as exc:
            raise HistoryError(self.path, str(exc)) from exc
        except (OSError, UnicodeDecodeError) as exc:
            raise HistoryError(self.path, str(exc)) from exc
        # A [DEFAULT] section would leak its keys into every login's list.
        parser.defaults().clear()
        for section in parser.sections():
            keys = sorted(parser.options(section), key=_sort_key)
            queries = [decode_query(parser.get(section, key)) for key in keys]
            if len(queries) > self.limit:
                queries = queries[len(queries) - self.limit :]
            self._data[section] = queries

    def save(self) -> None:
        """Write the history file back out."""
        parser = configparser.ConfigParser(
            interpolation=None, default_section=PARSER_DEFAULT_SECTION
        )
        parser.optionxform = str
        for login, queries in self._data.items():
            if not queries:
                continue
            parser.add_section(login)
            for index, query in enumerate(queries, start=1):
                parser.set(login, str(index), encode_query(query))
        self.path.parent.mkdir(parents=True, exist_ok=True)
        # The file is written beside itself and moved into place, so a failure
        # half way through cannot leave a truncated history behind.
        temporary = self.path.with_name(self.path.name + ".tmp")
        try:
            with temporary.open("w", encoding="utf-8", newline="\n") as handle:
                parser.write(handle)
            os.replace(temporary, self.path)
        except OSError:
            temporary.unlink(missing_ok=True)
            raise

    def queries(self, login: str) -> list[str]:
        """The saved queries for one login, oldest first."""
        return list(self._data.get(login, []))

    def add(self, login: str, query: str) -> None:
        """Save a query for a login, dropping the oldest when the limit is reached."""
        if self.limit <= 0:
            return
        entries = self._data.setdefault(login, [])
        entries.append(query)
        if len(entries) > self.limit:
            del entries[: len(entries) - self.limit]

    def clear(self, login: str) -> None:
        """Forget the saved queries for one login."""
        self._data[login] = []
```

- [ ] **Step 4: Run the test to verify it passes**

Run: `python -m unittest discover -s tests -t . -v -p "test_history.py"`

Expected: PASS, 19 tests, `OK`

- [ ] **Step 5: Run the whole suite**

Run: `python -m unittest discover -s tests -t . -v`

Expected: 57 tests, `OK`

- [ ] **Step 6: Commit**

```powershell
git add soqlrunner/history.py tests/test_history.py
git commit -m "feat: keep per-login query history"
```

---

### Task 4: Run the script and stream its output

**Files:**
- Create: `soqlrunner/runner.py`
- Test: `tests/test_runner.py`

**Interfaces:**
- Consumes: nothing from earlier tasks. The caller builds the argument list.
- Produces:
  - `runner.RunResult(exit_code: int, duration_seconds: float, command: tuple[str, ...])`, a frozen dataclass.
  - `runner.ScriptRunner()` with `.finished -> bool`, `.result -> RunResult | None`, `.is_running -> bool`, `.start(argv: list[str], cwd: Path) -> None`, `.read_lines() -> list[str]`, `.stop() -> None`

- [ ] **Step 1: Write the failing test**

Create `tests/test_runner.py`:

```python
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
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `python -m unittest discover -s tests -t . -v -p "test_runner.py"`

Expected: ERROR, `ModuleNotFoundError: No module named 'soqlrunner.runner'`

- [ ] **Step 3: Write the implementation**

Create `soqlrunner/runner.py`:

```python
"""Start the configured script and stream its output back.

The child runs in the background; its output is handed over line by line
through a queue so the UI can pick it up on its own schedule.
"""

from __future__ import annotations

import os
import queue
import subprocess
import threading
import time
from dataclasses import dataclass
from pathlib import Path

_EOF = object()


@dataclass(frozen=True)
class RunResult:
    """How the run ended."""

    exit_code: int
    duration_seconds: float
    command: tuple[str, ...]


class ScriptRunner:
    """Runs one script at a time."""

    def __init__(self) -> None:
        self._process: subprocess.Popen | None = None
        self._lines: queue.Queue = queue.Queue()
        self._result: RunResult | None = None
        self._finished = False
        self._lock = threading.Lock()

    @property
    def finished(self) -> bool:
        """True once every line of output has been handed over."""
        return self._finished

    @property
    def result(self) -> RunResult | None:
        """The outcome of the run, available once it has finished."""
        return self._result

    @property
    def is_running(self) -> bool:
        return self._process is not None and self._process.poll() is None

    def start(self, argv: list[str], cwd: Path) -> None:
        """Start the child process.

        Raises RuntimeError if one is already running, and lets the operating
        system's own error through if the process cannot be started at all.
        The previous run's result is left alone in that case, so a failed
        start cannot lose it.

        A run has to be drained to finished before another one is started,
        otherwise the output of the first run is thrown away.
        """
        if self.is_running:
            raise RuntimeError("a run is already in progress")
        environment = dict(os.environ)
        # A Python child block buffers stdout when it is a pipe, so its output
        # would only appear once the script finished. These two settings make
        # the output arrive as it is produced, and make the child's encoding
        # agree with what this module decodes.
        environment["PYTHONUNBUFFERED"] = "1"
        environment["PYTHONIOENCODING"] = "utf-8"
        started_at = time.monotonic()
        process = subprocess.Popen(
            argv,
            cwd=str(cwd),
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            stdin=subprocess.DEVNULL,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
            env=environment,
        )
        # The state is only replaced once the child is really running, so a
        # failed start leaves the previous run's result alone. The swap and
        # the pump's publishing of a result take the same lock, so a
        # superseded run's pump can never publish over the new one.
        lines: queue.Queue = queue.Queue()
        with self._lock:
            self._lines = lines
            self._process = process
            self._result = None
            self._finished = False
        # The thread is given the process, the queue and the start time of
        # this run, so a later run cannot take them over mid-flight.
        threading.Thread(
            target=self._pump,
            args=(process, lines, started_at),
            daemon=True,
        ).start()

    def _pump(
        self,
        process: subprocess.Popen,
        lines: queue.Queue,
        started_at: float,
    ) -> None:
        stdout = process.stdout
        code = -1
        try:
            if stdout is not None:
                try:
                    for line in stdout:
                        lines.put(line.rstrip("\r\n"))
                finally:
                    # The pipe is closed here so the file handle is not left
                    # open for the garbage collector to complain about.
                    stdout.close()
            code = process.wait()
        except Exception as exc:
            # Whatever went wrong, the run still has to end, so the caller
            # gets a result and the end of the output.
            lines.put(f"[the output could not be read: {exc}]")
            code = process.poll()
            if code is None:
                process.kill()
                code = process.wait()
        result = RunResult(
            exit_code=code,
            duration_seconds=time.monotonic() - started_at,
            command=tuple(process.args),
        )
        with self._lock:
            if self._process is process:
                self._result = result
        lines.put(_EOF)

    def read_lines(self) -> list[str]:
        """The lines produced since the last call, in order."""
        out: list[str] = []
        with self._lock:
            pending = self._lines
        while True:
            try:
                item = pending.get_nowait()
            except queue.Empty:
                break
            if item is _EOF:
                with self._lock:
                    if pending is self._lines:
                        self._finished = True
                break
            out.append(item)
        return out

    def stop(self) -> None:
        """End the running child process."""
        process = self._process
        if process is None or process.poll() is not None:
            return
        process.terminate()
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
```

- [ ] **Step 4: Run the test to verify it passes**

Run: `python -m unittest discover -s tests -t . -v -p "test_runner.py"`

Expected: PASS, 14 tests, `OK`

- [ ] **Step 5: Run the whole suite**

Run: `python -m unittest discover -s tests -t . -v`

Expected: 71 tests, `OK`

- [ ] **Step 6: Commit**

```powershell
git add soqlrunner/runner.py tests/test_runner.py
git commit -m "feat: run the script and stream its output"
```

---

### Task 5: Output window and the search rules

**Files:**
- Create: `soqlrunner/output.py`
- Test: `tests/test_output.py`

**Interfaces:**
- Consumes: `runner.RunResult` from Task 4, passed to `OutputWindow.set_result`.
- Produces:
  - `output.Match(line_index: int, start: int, end: int)`, a frozen dataclass.
  - `output.find_matches(lines: list[str], needle: str, match_case: bool = False, use_regex: bool = False) -> list[Match]`, raising `re.error` for an invalid pattern.
  - `output.OutputWindow(master: tk.Misc, title: str = "Output")` with `.window`, `.set_stop_callback(callback)`, `.enable_stop()`, `.disable_stop()`, `.append(line: str)`, `.append_lines(lines: list[str])`, `.set_lines(lines: list[str])`, `.apply_filter()`, `.next_match()`, `.previous_match()`, `.copy_all()`, `.save_to_file()`, `.set_result(result: RunResult)`

- [ ] **Step 1: Write the failing test**

Create `tests/test_output.py`:

```python
"""Tests for the search rules behind the output window."""

import re
import unittest

from soqlrunner import output


class FindMatchesTest(unittest.TestCase):
    def test_finds_a_substring(self):
        lines = ["alpha beta", "gamma", "beta gamma"]

        matches = output.find_matches(lines, "beta")

        self.assertEqual(
            [(m.line_index, m.start, m.end) for m in matches],
            [(0, 6, 10), (2, 0, 4)],
        )

    def test_is_case_insensitive_by_default(self):
        matches = output.find_matches(["Beta"], "beta")

        self.assertEqual(len(matches), 1)

    def test_match_case_is_honoured(self):
        matches = output.find_matches(["Beta"], "beta", match_case=True)

        self.assertEqual(matches, [])

    def test_regex_mode_finds_each_hit(self):
        matches = output.find_matches(["id=42", "id=7"], r"id=\d+", use_regex=True)

        self.assertEqual([(m.line_index, m.start) for m in matches], [(0, 0), (1, 0)])

    def test_regex_mode_is_case_insensitive_by_default(self):
        matches = output.find_matches(["ID=42"], "id=\\d+", use_regex=True)

        self.assertEqual(len(matches), 1)

    def test_an_invalid_pattern_raises(self):
        with self.assertRaises(re.error):
            output.find_matches(["x"], "[", use_regex=True)

    def test_an_empty_needle_finds_nothing(self):
        self.assertEqual(output.find_matches(["x"], ""), [])

    def test_matches_do_not_overlap(self):
        matches = output.find_matches(["aaa"], "aa")

        self.assertEqual(len(matches), 1)

    def test_a_needle_longer_than_the_line_finds_nothing(self):
        self.assertEqual(output.find_matches(["ab"], "abcdef"), [])

    def test_finds_two_hits_on_one_line(self):
        matches = output.find_matches(["aXbXc"], "X", match_case=True)

        self.assertEqual(
            [(m.line_index, m.start, m.end) for m in matches],
            [(0, 1, 2), (0, 3, 4)],
        )

    def test_regex_mode_honours_match_case(self):
        matches = output.find_matches(
            ["ID=42", "id=7"], r"id=\d+", match_case=True, use_regex=True
        )

        self.assertEqual([(m.line_index, m.start) for m in matches], [(1, 0)])

    def test_offsets_stay_on_the_original_line_when_lowercasing_grows_it(self):
        # Lowercasing this character makes the line one character longer, so
        # offsets taken from the lowercased text would point one past the hit.
        matches = output.find_matches(["\u0130x"], "x")

        self.assertEqual([(m.start, m.end) for m in matches], [(1, 2)])
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `python -m unittest discover -s tests -t . -v -p "test_output.py"`

Expected: ERROR, `ModuleNotFoundError: No module named 'soqlrunner.output'`

- [ ] **Step 3: Write the implementation**

Create `soqlrunner/output.py`:

```python
"""The output window, and the search that runs over what it captured.

The matching rules are module level functions so they can be tested
without opening a window.
"""

from __future__ import annotations

import re
import tkinter as tk
from dataclasses import dataclass
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from tkinter.scrolledtext import ScrolledText
from typing import TYPE_CHECKING

from .scriptdef import describe_command

if TYPE_CHECKING:
    from .runner import RunResult

MATCH_TAG = "match"
CURRENT_TAG = "current"


@dataclass(frozen=True)
class Match:
    """One hit: the line it sits on and the span of text that matched."""

    line_index: int
    start: int
    end: int


def find_matches(
    lines: list[str],
    needle: str,
    match_case: bool = False,
    use_regex: bool = False,
) -> list[Match]:
    """Every match of needle in lines, in order.

    Raises re.error when the needle is not a valid regular expression.
    """
    if not needle:
        return []
    flags = 0 if match_case else re.IGNORECASE
    # A literal needle is escaped, so the two modes differ only in that. The
    # offsets come from the original line: lowercasing a line first would
    # move them for the few characters whose lowercase form is longer.
    pattern = re.compile(needle if use_regex else re.escape(needle), flags)
    matches = []
    for index, line in enumerate(lines):
        for found in pattern.finditer(line):
            matches.append(Match(index, found.start(), found.end()))
    return matches


class OutputWindow:
    """Shows what the script printed, with a search over it."""

    def __init__(self, master: tk.Misc, title: str = "Output") -> None:
        self._lines: list[str] = []
        self._matches: list[Match] = []
        self._match_lines: list[int] = []
        self._position = -1
        self._needle = ""
        self._match_case = False
        self._use_regex = False
        self._hide_non_matching = False
        self._on_stop = None

        self._search_var = tk.StringVar()
        self._match_case_var = tk.BooleanVar(value=False)
        self._regex_var = tk.BooleanVar(value=False)
        self._hide_var = tk.BooleanVar(value=False)
        self._count_var = tk.StringVar(value="0 matches")
        self._error_var = tk.StringVar(value="")
        self._status_var = tk.StringVar(value="")

        self.window = tk.Toplevel(master)
        self.window.title(title)
        self.window.geometry("960x640")

        top = ttk.Frame(self.window, padding=(8, 8))
        top.pack(fill="x")
        ttk.Label(top, text="Find:").pack(side="left")
        entry = ttk.Entry(top, textvariable=self._search_var, width=40)
        entry.pack(side="left", padx=(6, 0))
        entry.bind("<Return>", lambda _event: self.apply_filter())
        self._search_var.trace_add("write", lambda *_: self.apply_filter())
        ttk.Checkbutton(
            top, text="Match case", variable=self._match_case_var, command=self.apply_filter
        ).pack(side="left", padx=(8, 0))
        ttk.Checkbutton(
            top, text="Regex", variable=self._regex_var, command=self.apply_filter
        ).pack(side="left")
        ttk.Checkbutton(
            top, text="Hide non-matching", variable=self._hide_var, command=self.apply_filter
        ).pack(side="left")
        ttk.Button(top, text="Previous", command=self.previous_match).pack(side="left", padx=(12, 0))
        ttk.Button(top, text="Next", command=self.next_match).pack(side="left", padx=(4, 0))
        ttk.Label(top, textvariable=self._count_var).pack(side="left", padx=(8, 0))

        # The message about an invalid pattern sits directly under the search
        # box, where the user is typing.
        ttk.Label(self.window, textvariable=self._error_var, foreground="#b00020").pack(
            anchor="w", padx=(8, 0)
        )

        body = ttk.Frame(self.window, padding=(8, 0, 8, 0))
        body.pack(fill="both", expand=True)
        # Read only from the start: the pane shows what the script printed,
        # and a stray keystroke must not be able to change it.
        self._text = ScrolledText(
            body, wrap="none", font=("Consolas", 10), state="disabled"
        )
        self._text.pack(fill="both", expand=True)
        self._text.tag_configure(MATCH_TAG, background="#ffe680", foreground="black")
        self._text.tag_configure(CURRENT_TAG, background="#ff9f43", foreground="black")

        bottom = ttk.Frame(self.window, padding=(8, 8))
        bottom.pack(fill="x")
        ttk.Button(bottom, text="Copy all", command=self.copy_all).pack(side="left")
        ttk.Button(bottom, text="Save to file", command=self.save_to_file).pack(side="left", padx=(6, 0))
        self._stop_button = ttk.Button(bottom, text="Stop", command=self._stop)
        self._stop_button.pack(side="left", padx=(6, 0))
        # The command line is long, so the label wraps instead of pushing the
        # window wider.
        ttk.Label(bottom, textvariable=self._status_var, wraplength=480).pack(side="right")

    def set_stop_callback(self, callback) -> None:
        """The callback the Stop button calls."""
        self._on_stop = callback

    def enable_stop(self) -> None:
        self._stop_button.configure(state="normal")

    def disable_stop(self) -> None:
        """Nothing is running, so there is nothing to stop."""
        self._stop_button.configure(state="disabled")

    def _stop(self) -> None:
        if self._on_stop is not None:
            self._on_stop()

    def append(self, line: str) -> None:
        """Add one line of output."""
        self.append_lines([line])

    def append_lines(self, lines: list[str]) -> None:
        """Add several lines of output."""
        self._lines.extend(lines)
        # The view follows the new lines only when it was already at the
        # bottom, so scrolling back to read something is not undone by the
        # next batch.
        at_bottom = self._text.yview()[1] >= 0.999
        if self._needle:
            # The whole output is rebuilt once per batch, not once per line,
            # so a search typed during a long run does not get slower per line.
            self._render()
        else:
            self._text.configure(state="normal")
            self._text.insert("end", "".join(line + "\n" for line in lines))
            self._text.configure(state="disabled")
        if at_bottom:
            self._text.see("end")

    def set_lines(self, lines: list[str]) -> None:
        """Replace everything that was captured."""
        self._lines = list(lines)
        self._position = -1
        self._render()

    def apply_filter(self) -> None:
        """Re-run the search over the captured output."""
        needle = self._search_var.get()
        match_case = self._match_case_var.get()
        use_regex = self._regex_var.get()
        hide_non_matching = self._hide_var.get()
        try:
            find_matches(self._lines, needle, match_case, use_regex)
        except re.error as exc:
            # The pattern cannot be used, so the previous filter stays in
            # effect and nothing is rebuilt.
            self._error_var.set(str(exc))
            return
        self._error_var.set("")
        self._needle = needle
        self._match_case = match_case
        self._use_regex = use_regex
        self._hide_non_matching = hide_non_matching
        self._position = -1
        self._render()

    def _render(self) -> None:
        """Rebuild the visible text from the captured lines and the applied filter."""
        self._matches = find_matches(
            self._lines, self._needle, self._match_case, self._use_regex
        )
        self._match_lines = sorted({match.line_index for match in self._matches})
        if self._needle and self._hide_non_matching:
            visible = [self._lines[index] for index in self._match_lines]
        else:
            visible = list(self._lines)
        self._write_lines(visible)
        self._highlight()
        self._count_var.set(f"{len(self._matches)} matches")

    def _write_lines(self, lines: list[str]) -> None:
        self._text.configure(state="normal")
        self._text.delete("1.0", "end")
        if lines:
            self._text.insert("1.0", "\n".join(lines) + "\n")
        self._text.configure(state="disabled")

    def _visible_row(self, line_index: int) -> int | None:
        """The row a line sits on in the visible text, one based."""
        if self._needle and self._hide_non_matching:
            try:
                return self._match_lines.index(line_index) + 1
            except ValueError:
                return None
        return line_index + 1

    def _highlight(self) -> None:
        self._text.configure(state="normal")
        self._text.tag_remove(MATCH_TAG, "1.0", "end")
        self._text.tag_remove(CURRENT_TAG, "1.0", "end")
        for match in self._matches:
            row = self._visible_row(match.line_index)
            if row is None:
                continue
            self._text.tag_add(MATCH_TAG, f"{row}.{match.start}", f"{row}.{match.end}")
        self._text.configure(state="disabled")

    def next_match(self) -> None:
        self._goto(1)

    def previous_match(self) -> None:
        self._goto(-1)

    def _goto(self, step: int) -> None:
        if not self._matches:
            return
        if self._position < 0:
            # Nothing is selected yet, so the first Next goes to the first
            # match and the first Previous goes to the last one.
            self._position = 0 if step > 0 else len(self._matches) - 1
        else:
            self._position = (self._position + step) % len(self._matches)
        self._select_match(self._matches[self._position])

    def _select_match(self, match: Match) -> None:
        row = self._visible_row(match.line_index)
        if row is None:
            return
        self._text.configure(state="normal")
        self._text.tag_remove(CURRENT_TAG, "1.0", "end")
        self._text.tag_add(CURRENT_TAG, f"{row}.{match.start}", f"{row}.{match.end}")
        self._text.see(f"{row}.{match.start}")
        self._text.configure(state="disabled")

    def copy_all(self) -> None:
        """Put the whole captured output on the clipboard."""
        self.window.clipboard_clear()
        self.window.clipboard_append("\n".join(self._lines))

    def save_to_file(self) -> None:
        """Write the whole captured output to a file."""
        path = filedialog.asksaveasfilename(
            parent=self.window, title="Save output", defaultextension=".txt"
        )
        if not path:
            return
        try:
            Path(path).write_text("\n".join(self._lines) + "\n", encoding="utf-8")
        except OSError as exc:
            # A full disk or a read-only folder must not look like a save
            # that worked.
            messagebox.showerror(
                "SOQL Runner",
                f"The output could not be saved:\n\n{exc}",
                parent=self.window,
            )

    def set_result(self, result: RunResult) -> None:
        """Show how the run ended: the exit code, the elapsed time and the command."""
        self._stop_button.configure(state="disabled")
        # The command is flattened to one line, so a multi-line query cannot
        # make this label ask for a tall strip of window.
        command = " ".join(describe_command(result.command).split())
        self._status_var.set(
            f"exit {result.exit_code} in {result.duration_seconds:.1f}s: {command}"
        )
```

- [ ] **Step 4: Run the test to verify it passes**

Run: `python -m unittest discover -s tests -t . -v -p "test_output.py"`

Expected: PASS, 12 tests, `OK`

- [ ] **Step 5: Run the whole suite**

Run: `python -m unittest discover -s tests -t . -v`

Expected: 83 tests, `OK`

- [ ] **Step 6: Commit**

```powershell
git add soqlrunner/output.py tests/test_output.py
git commit -m "feat: output window with search"
```

---

### Task 6: The main window and the dialogs

**Files:**
- Create: `soqlrunner/ui.py`
- Create: `soqlrunner/dialogs.py`
- Test: `tests/test_ui.py`

**Interfaces:**
- Consumes: `settings.Settings`, `settings.Login`, `settings.ScriptEntry` (Task 1), `history.History` (Task 3), `runner.ScriptRunner` and `runner.RunResult` (Task 4), `scriptdef.build_argv` and `scriptdef.describe_command` (Task 2), `output.OutputWindow` (Task 5).
- Produces:
  - `ui.MainWindow(master: tk.Misc, settings: Settings, history: History)` with `.selected_login() -> Login | None`, `.selected_script() -> ScriptEntry | None`, `.query_text() -> str`, `.on_run() -> None`, `.stop_run() -> None`
  - `dialogs.warn(parent: tk.Misc, message: str) -> None`
  - `dialogs.open_folder(path: Path) -> None`
  - `dialogs.config_error_dialog(parent: tk.Misc, path: Path, message: str) -> str` returning `"retry"`, `"open"` or `"exit"`

- [ ] **Step 1: Write the failing test**

Create `tests/test_ui.py`:

```python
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
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `python -m unittest discover -s tests -t . -v -p "test_ui.py"`

Expected: ERROR, `ModuleNotFoundError: No module named 'soqlrunner.ui'`

- [ ] **Step 3: Write the dialogs**

Create `soqlrunner/dialogs.py`:

```python
"""Modal prompts and opening a folder in the file explorer."""

from __future__ import annotations

import os
import subprocess
import sys
import tkinter as tk
from pathlib import Path
from tkinter import messagebox, ttk


def warn(parent: tk.Misc, message: str) -> None:
    """Tell the user about something that stopped the current action."""
    messagebox.showwarning("SOQL Runner", message, parent=parent)


def open_folder(path: Path) -> None:
    """Open a folder in the file explorer."""
    folder = str(Path(path))
    try:
        if sys.platform.startswith("win"):
            os.startfile(folder)  # noqa: S606
        elif sys.platform == "darwin":
            subprocess.Popen(["open", folder])
        else:
            subprocess.Popen(["xdg-open", folder])
    except (OSError, AttributeError):
        pass


def config_error_dialog(parent: tk.Misc, path: Path, message: str) -> str:
    """Ask what to do about a config file that cannot be read.

    Returns "retry", "open" or "exit".
    """
    window = tk.Toplevel(parent)
    window.title("SOQL Runner - configuration problem")
    window.transient(parent)
    choice = tk.StringVar(value="exit")

    frame = ttk.Frame(window, padding=16)
    frame.pack(fill="both", expand=True)
    ttk.Label(
        frame,
        text=f"The configuration file could not be read:\n\n{path}\n\n{message}",
        wraplength=520,
        justify="left",
    ).pack(anchor="w")

    row = ttk.Frame(frame)
    row.pack(fill="x", pady=(16, 0))

    def choose(value: str) -> None:
        choice.set(value)
        window.destroy()

    ttk.Button(row, text="Retry", command=lambda: choose("retry")).pack(side="right")
    ttk.Button(row, text="Open config folder", command=lambda: choose("open")).pack(
        side="right", padx=6
    )
    ttk.Button(row, text="Exit", command=lambda: choose("exit")).pack(side="right")

    window.grab_set()
    parent.wait_window(window)
    return choice.get()
```

- [ ] **Step 4: Write the main window**

Create `soqlrunner/ui.py`:

```python
"""The main window: logins and history on the left, the query on the right."""

from __future__ import annotations

import tkinter as tk
from tkinter import messagebox, ttk
from tkinter.scrolledtext import ScrolledText

from . import dialogs
from .history import History
from .output import OutputWindow
from .runner import ScriptRunner
from .scriptdef import build_argv, describe_command
from .settings import Login, ScriptEntry, Settings


def _one_line(text: str, width: int = 58) -> str:
    """A single short line for the history list."""
    flat = " ".join(text.split())
    if len(flat) <= width:
        return flat
    return flat[: width - 3] + "..."


class MainWindow:
    """Wires the widgets to the core."""

    def __init__(self, master: tk.Misc, settings: Settings, history: History) -> None:
        self.settings = settings
        self.history = history
        self._runner = ScriptRunner()
        self._output: OutputWindow | None = None
        self._stopping = False
        self._last_result = ""
        self._poll_id: str | None = None

        self.master = master
        master.title("SOQL Runner")
        master.geometry("1100x700")
        master.protocol("WM_DELETE_WINDOW", self._on_close)

        self._script_var = tk.StringVar(value="")
        self._status_var = tk.StringVar(value="")
        self._warning_var = tk.StringVar(value="")

        panes = ttk.PanedWindow(master, orient="horizontal")
        panes.pack(fill="both", expand=True, padx=8, pady=8)
        left = ttk.Frame(panes, padding=4)
        right = ttk.Frame(panes, padding=4)
        panes.add(left, weight=1)
        panes.add(right, weight=2)

        ttk.Label(left, text="Logins").pack(anchor="w")
        login_box = ttk.Frame(left)
        login_box.pack(fill="x")
        self._login_list = tk.Listbox(login_box, height=8, exportselection=False)
        self._login_list.pack(side="left", fill="both", expand=True)
        login_scroll = ttk.Scrollbar(login_box, orient="vertical", command=self._login_list.yview)
        login_scroll.pack(side="right", fill="y")
        self._login_list.configure(yscrollcommand=login_scroll.set)
        self._login_list.bind("<<ListboxSelect>>", self._on_login_selected)
        ttk.Label(
            left, textvariable=self._warning_var, foreground="#b00020", wraplength=320
        ).pack(anchor="w")

        ttk.Label(left, text="History").pack(anchor="w", pady=(10, 0))
        history_box = ttk.Frame(left)
        history_box.pack(fill="both", expand=True)
        self._history_list = tk.Listbox(history_box, height=10, exportselection=False)
        self._history_list.pack(side="left", fill="both", expand=True)
        history_scroll = ttk.Scrollbar(history_box, orient="vertical", command=self._history_list.yview)
        history_scroll.pack(side="right", fill="y")
        self._history_list.configure(yscrollcommand=history_scroll.set)
        self._history_list.bind("<Double-Button-1>", self._on_history_picked)
        ttk.Button(left, text="Clear history", command=self._on_clear_history).pack(
            anchor="e", pady=(6, 0)
        )

        script_row = ttk.Frame(right)
        script_row.pack(fill="x")
        if len(self.settings.scripts) > 1:
            ttk.Label(script_row, text="Script:").pack(side="left")
            self._script_box = ttk.Combobox(
                script_row, textvariable=self._script_var, state="readonly", width=32
            )
            self._script_box.bind("<<ComboboxSelected>>", lambda _event: self._refresh_status())
            self._script_box.pack(side="left", padx=(6, 0))
            self._script_box["values"] = [self._script_label(s) for s in self.settings.scripts]
            self._script_var.set(self._script_box["values"][0])

        ttk.Label(right, text="SOQL").pack(anchor="w", pady=(10, 0))
        self._editor = ScrolledText(right, wrap="none", font=("Consolas", 11), height=14)
        self._editor.pack(fill="both", expand=True)
        self._editor.bind("<<Modified>>", self._on_editor_modified)

        buttons = ttk.Frame(right)
        buttons.pack(fill="x", pady=(8, 0))
        ttk.Button(buttons, text="Run", command=self.on_run).pack(side="left")
        ttk.Button(buttons, text="Clear editor", command=self._on_clear_editor).pack(
            side="left", padx=(6, 0)
        )
        master.bind("<F5>", lambda _event: self.on_run())

        # The command line can be long, so the label wraps inside the pane
        # instead of asking for a wider window.
        ttk.Label(right, textvariable=self._status_var, wraplength=700).pack(
            anchor="w", pady=(8, 0)
        )

        for login in self.settings.logins:
            self._login_list.insert("end", self._login_label(login))
        if self.settings.logins:
            self._login_list.selection_set(0)
            self._on_login_selected()
        missing = []
        if not self.settings.logins:
            missing.append("no logins are configured")
        if not self.settings.scripts:
            missing.append("no scripts are configured")
        if missing:
            self._warning_var.set(
                f"Warning: {' and '.join(missing)} in {self.settings.config_path}."
            )
        self._refresh_status()

    @staticmethod
    def _login_label(login: Login) -> str:
        if login.description:
            return f"{login.name} - {login.description}"
        return login.name

    @staticmethod
    def _script_label(script: ScriptEntry) -> str:
        if script.description:
            return f"{script.name}: {script.description}"
        return script.name

    def selected_login(self) -> Login | None:
        """The login the user picked, if any."""
        selection = self._login_list.curselection()
        if not selection:
            return None
        index = selection[0]
        if index >= len(self.settings.logins):
            return None
        return self.settings.logins[index]

    def selected_script(self) -> ScriptEntry | None:
        """The script the user picked, if any."""
        if not self.settings.scripts:
            return None
        if len(self.settings.scripts) == 1:
            return self.settings.scripts[0]
        label = self._script_var.get()
        for script in self.settings.scripts:
            if self._script_label(script) == label:
                return script
        return self.settings.scripts[0]

    def query_text(self) -> str:
        """The query in the editor."""
        return self._editor.get("1.0", "end-1c")

    def _on_login_selected(self, _event=None) -> None:
        self._refresh_history(self.selected_login())
        self._refresh_status()

    def _refresh_history(self, login: Login | None) -> None:
        self._history_list.delete(0, "end")
        if login is None:
            return
        for query in self.history.queries(login.name):
            self._history_list.insert("end", _one_line(query))

    def _on_history_picked(self, _event=None) -> None:
        selection = self._history_list.curselection()
        login = self.selected_login()
        if not selection or login is None:
            return
        queries = self.history.queries(login.name)
        index = selection[0]
        if index >= len(queries):
            return
        self.set_query(queries[index])

    def set_query(self, text: str) -> None:
        """Put a query in the editor."""
        self._editor.delete("1.0", "end")
        self._editor.insert("1.0", text)
        self._editor.edit_modified(False)
        self._refresh_status()

    def _on_editor_modified(self, _event=None) -> None:
        if self._editor.edit_modified():
            self._editor.edit_modified(False)
            self._refresh_status()

    def _on_clear_editor(self) -> None:
        self.set_query("")

    def _on_clear_history(self) -> None:
        login = self.selected_login()
        if login is None:
            return
        if not messagebox.askyesno(
            "SOQL Runner", f"Delete the saved queries for {login.name}?", parent=self.master
        ):
            return
        self.history.clear(login.name)
        try:
            self.history.save()
        except OSError as exc:
            dialogs.warn(self.master, f"Could not save the history file:\n{exc}")
        self._refresh_history(login)

    def _refresh_status(self) -> None:
        """The command line for the next run, plus the result of the last one."""
        if self._runner.is_running:
            # Editing the query during a run must not replace what is running
            # with what would run next.
            return
        login = self.selected_login()
        script = self.selected_script()
        if login is None or script is None:
            self._status_var.set(self._last_result)
            return
        try:
            argv = build_argv(script, login.name, self.query_text())
        except ValueError as exc:
            # A hand-edited params template can still be wrong here, so the
            # window says so instead of closing.
            self._status_var.set(f"[error] {exc}")
            return
        # Flattened to one line, so a multi-line query does not make the label
        # ask for a tall strip of window.
        text = "Will run: " + " ".join(describe_command(argv).split())
        if self._last_result:
            text += "   |   " + self._last_result
        self._status_var.set(text)

    def on_run(self) -> None:
        """Run the configured script with the login and the query."""
        if not self.settings.logins:
            dialogs.warn(self.master, "The configuration file defines no logins.")
            return
        login = self.selected_login()
        if login is None:
            dialogs.warn(self.master, "Select a login first.")
            return
        if not self.settings.scripts:
            dialogs.warn(self.master, "The configuration file defines no scripts.")
            return
        script = self.selected_script()
        if script is None:
            dialogs.warn(self.master, "Select a script first.")
            return
        query = self.query_text().strip()
        if not query:
            dialogs.warn(self.master, "Enter a SOQL query first.")
            return
        if self._runner.is_running:
            dialogs.warn(self.master, "A run is already in progress.")
            return

        try:
            argv = build_argv(script, login.name, query)
        except ValueError as exc:
            dialogs.warn(self.master, f"The parameter template cannot be used:\n\n{exc}")
            return

        # A previous run's poll is still scheduled, and it would drain this
        # run as well and report its end twice. It is cancelled before the new
        # output window exists, so it cannot write into it.
        if self._poll_id is not None:
            self.master.after_cancel(self._poll_id)
            self._poll_id = None

        # A second run replaces the first run's output window.
        if self._output is not None:
            self._output.window.destroy()
        self._stopping = False
        self._last_result = ""
        self._output = OutputWindow(self.master, f"Output - {login.name}")
        self._output.set_stop_callback(self.stop_run)
        self._output.window.protocol("WM_DELETE_WINDOW", self._on_output_closed)
        self._output.enable_stop()

        problem = self._script_problem(script)
        if problem is not None:
            self._output.append_lines([problem])
            self._output.disable_stop()
            self._last_result = problem
            self._refresh_status()
            return

        try:
            self._runner.start(argv, cwd=script.resolved_path.parent)
        except (OSError, RuntimeError) as exc:
            # The child could not be started at all, for example because the
            # configured interpreter does not exist. Say so where the output
            # would have been, and take the Stop button away.
            problem = f"[error] the script could not be started: {exc}"
            self._output.append_lines([problem])
            self._output.disable_stop()
            self._last_result = problem
            self._refresh_status()
            return

        # The query is saved only once the run has really started, so a run
        # that never began does not leave the query in the history.
        if self.history.limit > 0:
            self.history.add(login.name, query)
            try:
                self.history.save()
            except OSError as exc:
                dialogs.warn(self.master, f"Could not save the history file:\n{exc}")
            self._refresh_history(login)

        # Flattened to one line, so a multi-line query does not make the label
        # ask for a tall strip of window.
        self._status_var.set("Running: " + " ".join(describe_command(argv).split()))
        self._poll()

    @staticmethod
    def _script_problem(script: ScriptEntry) -> str | None:
        """A message when the script cannot be run, or None when it can."""
        if not script.resolved_path.is_file():
            return f"[error] file not found: {script.resolved_path}"
        if script.resolved_path.suffix.lower() != ".py":
            return f"[warning] not a python script: {script.resolved_path}"
        return None

    def _poll(self) -> None:
        lines = self._runner.read_lines()
        if lines and self._output is not None:
            self._output.append_lines(lines)
        if self._runner.finished:
            self._poll_id = None
            result = self._runner.result
            if result is not None:
                if self._stopping:
                    # The user ended the run, so its exit code says nothing
                    # about the script. Say what happened instead of it.
                    if self._output is not None:
                        self._output.append_lines(["[stopped by the user]"])
                        self._output.disable_stop()
                    self._last_result = "Stopped"
                else:
                    if self._output is not None:
                        if result.exit_code != 0:
                            self._output.append_lines([f"[exit code {result.exit_code}]"])
                        self._output.set_result(result)
                    self._last_result = (
                        f"Finished: exit {result.exit_code} in {result.duration_seconds:.1f}s"
                    )
                self._refresh_status()
            return
        self._poll_id = self.master.after(60, self._poll)

    def stop_run(self) -> None:
        """End the running script."""
        if not self._runner.is_running:
            # The run already ended, so there is nothing to stop and its
            # result must not be reported as stopped.
            return
        self._stopping = True
        self._runner.stop()

    def _on_output_closed(self) -> None:
        """Closing the output window ends a run that is still going."""
        if self._runner.is_running:
            self.stop_run()
        if self._output is not None:
            self._output.window.destroy()
        self._output = None

    def _on_close(self) -> None:
        """Closing the main window ends a run that is still going."""
        if self._runner.is_running:
            self.stop_run()
        self.master.destroy()
```

- [ ] **Step 5: Run the test to verify it passes**

Run: `python -m unittest discover -s tests -t . -v -p "test_ui.py"`

Expected: PASS, 2 tests, `OK`. If it reports a skip with "no display available", that is a failure to fix, not a pass: run it on the desktop session.

- [ ] **Step 6: Run the whole suite**

Run: `python -m unittest discover -s tests -t . -v`

Expected: 85 tests, `OK`

- [ ] **Step 7: Commit**

```powershell
git add soqlrunner/ui.py soqlrunner/dialogs.py tests/test_ui.py
git commit -m "feat: main window and dialogs"
```

---

### Task 7: The entry point

**Files:**
- Create: `soql_runner.py`
- Test: `tests/test_entry.py`

**Interfaces:**
- Consumes: `settings.load_settings`, `settings.default_config_path`, `settings.default_history_path` (Task 1), `history.History`, `history.HistoryError` (Task 3), `dialogs.config_error_dialog`, `dialogs.warn`, `dialogs.open_folder` (Task 6), `ui.MainWindow` (Task 6).
- Produces:
  - `soql_runner.build_parser() -> argparse.ArgumentParser`
  - `soql_runner.load_config(config_path: Path, history_path: Path, report) -> tuple[Settings | None, str]`
  - `soql_runner.main(argv: list[str] | None = None) -> int`

- [ ] **Step 1: Write the failing test**

Create `tests/test_entry.py`:

```python
"""Tests for the entry point, without opening a window."""

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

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

    def test_an_open_opens_the_folder_and_tries_again(self):
        config = self.tmp / "missing.ini"
        calls = []

        def report(path, message):
            calls.append(path)
            if len(calls) == 1:
                return "open"
            return "exit"

        with mock.patch.object(soql_runner.dialogs, "open_folder") as open_folder:
            result, action = soql_runner.load_config(
                config, self.tmp / "query-history.ini", report
            )

        self.assertIsNone(result)
        self.assertEqual(action, "exit")
        self.assertEqual(len(calls), 2)
        open_folder.assert_called_once_with(config.parent)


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
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `python -m unittest discover -s tests -t . -v -p "test_entry.py"`

Expected: ERROR, `ModuleNotFoundError: No module named 'soql_runner'`

- [ ] **Step 3: Write the implementation**

Create `soql_runner.py`:

```python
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
```

- [ ] **Step 4: Run the test to verify it passes**

Run: `python -m unittest discover -s tests -t . -v -p "test_entry.py"`

Expected: PASS, 6 tests, `OK`

- [ ] **Step 5: Run the whole suite**

Run: `python -m unittest discover -s tests -t . -v`

Expected: 91 tests, `OK`

- [ ] **Step 6: Commit**

```powershell
git add soql_runner.py tests/test_entry.py
git commit -m "feat: entry point"
```

---

### Task 8: Example script, sample config, README and the end to end check

**Files:**
- Create: `scripts/example_export.py`
- Create: `config/soql-runner.ini`
- Create: `tests/test_end_to_end.py`
- Create: `README.md`

**Interfaces:**
- Consumes: everything from Tasks 1 to 7. `settings.load_settings` (Task 1), `scriptdef.build_argv` (Task 2), `runner.ScriptRunner` (Task 4).
- Produces: `scripts/example_export.py`, runnable as `python example_export.py --login LOGIN --soql "QUERY"`. `config/soql-runner.ini`, the sample configuration. `README.md`, the instructions.

- [ ] **Step 1: Write the example target script**

Create `scripts/example_export.py`:

```python
"""Example target script for the SOQL Runner.

It prints the parameters it was given, so you can see exactly what the
runner passed. Point the configuration at your own script to replace it.
"""

from __future__ import annotations

import argparse
import sys


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Example SOQL runner target.")
    parser.add_argument("--login", required=True, help="the login that was selected")
    parser.add_argument("--soql", required=True, help="the SOQL query that was entered")
    args = parser.parse_args(argv)

    print(f"login: {args.login}")
    print(f"soql: {args.soql}")
    print(f"argv: {sys.argv[1:]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
```

- [ ] **Step 2: Write the sample configuration**

Create `config/soql-runner.ini`:

```ini
; Sample configuration for the SOQL Runner.
;
; A script path is relative to the folder this file sits in, so the example
; below reaches the scripts folder next door.

[settings]
history_limit = 100

[logins]
scott@example.com = Scott Yates (primary)

[script:export]
path        = ../scripts/example_export.py
params      = --login {login} --soql "{soql}"
description = Example script
```

- [ ] **Step 3: Write the end to end test**

Create `tests/test_end_to_end.py`:

```python
"""The whole chain: config file, argument list, child process, captured output."""

import time
import unittest
from pathlib import Path

from soqlrunner import settings
from soqlrunner.runner import ScriptRunner
from soqlrunner.scriptdef import build_argv

PROJECT_ROOT = Path(__file__).resolve().parent.parent
CONFIG_PATH = PROJECT_ROOT / "config" / "soql-runner.ini"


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
```

- [ ] **Step 4: Run the test to verify it passes**

Run: `python -m unittest discover -s tests -t . -v -p "test_end_to_end.py"`

Expected: PASS, 2 tests, `OK`

- [ ] **Step 5: Write the README**

Create `README.md`:

````markdown
# SOQL Runner

A small desktop tool for running a Python script with a login and a SOQL
query chosen from a list, and for searching what the script printed.

It does not talk to Salesforce itself. It hands the login and the query to
your own script and shows you the output.

## Running it

```powershell
python soql_runner.py
```

Python 3.12 with tkinter. No packages to install.

Options:

```powershell
python soql_runner.py --config C:/work/soql-runner.ini
python soql_runner.py --history C:/work/query-history.ini
```

## The configuration file

By default `config/soql-runner.ini`, next to this file.

```ini
[settings]
history_limit = 100

[logins]
scott@example.com = Scott Yates (primary)

[script:export]
path        = ../scripts/example_export.py
params      = --login {login} --soql "{soql}"
description = Example script
```

- `[logins]` holds one login name per key. The value is an optional
  description shown next to the name.
- `[script:<name>]` holds one runnable script per section.
  - `path` is the script, relative to the folder holding the config file.
  - `params` is the command line template. `{login}` and `{soql}` are
    replaced with the selected login and the query. Each placeholder becomes
    one argument whatever it contains, so the query needs no quoting; quotes
    around a placeholder are allowed and are removed.
  - `description` is optional and shown in the script list.
  - `python` is optional and overrides the interpreter.
- With one script the list is hidden. With more, pick one from the drop
  down.
- A login named `DEFAULT` is an ordinary login in the history file. The
  parser's own default section is moved out of the way so the name is free.

## The history file

By default `config/query-history.ini`, next to the config file. It is
written by the tool and can be edited by hand.

```ini
[scott@example.com]
1 = SELECT Id FROM Account LIMIT 10
2 = SELECT Name FROM Contact
```

One section per login, numbered in order, oldest first. A query is stored
on one line with `\n` for a line break.

## Using it

1. Pick a login on the left. Its saved queries appear underneath.
2. Double click a saved query to put it back in the editor.
3. Type a query and press Run, or press F5.
4. The output window shows what the script printed, live. Search it with
   the box at the top. Match case and Regex are there when you need them,
   and Hide non-matching leaves only the matching lines.
5. Stop ends a script that is taking too long.

## Your own script

Point `path` at your script and set `params` to whatever arguments it
takes. The script is run with the Python that runs this tool, in its own
folder, and its output is captured as it is produced. Both stdout and
stderr are shown. The child is started unbuffered and in UTF-8, so a plain
`print` in your script shows up in the output window straight away and
non-ASCII characters survive.

If the output window says nothing and the script has finished, the script
is writing to a stream the tool cannot see. Print to stdout or stderr,
nothing else.

## Tests

```powershell
python -m unittest discover -s tests -t . -v
```

Everything lives in the project folder. Nothing is written to `%TEMP%`.
````

- [ ] **Step 6: Run the whole suite**

Run: `python -m unittest discover -s tests -t . -v`

Expected: 93 tests, `OK`

- [ ] **Step 7: Start the tool and check it by hand**

Run: `python soql_runner.py`

Check by hand, in this order:
1. The window opens with `scott@example.com` in the login list.
2. Picking the login shows an empty history list.
3. Typing `SELECT Id FROM Account` puts the resolved command on the status
   line, with the login and the query in it.
4. Run opens the output window and it fills with the login, the query and
   the argument list.
5. Searching for `soql` highlights the query line and the argument list, and
   the match count says 2.
6. Run again: the history list for that login now holds the query, and
   `config/query-history.ini` on disk holds it too.
7. Close the window. It exits cleanly.

- [ ] **Step 8: Commit**

```powershell
git add scripts/example_export.py config/soql-runner.ini tests/test_end_to_end.py README.md
git commit -m "docs: example script, sample config and README"
```

---

## Self review against the spec

| Spec requirement | Task |
| --- | --- |
| Login list from the config file | Task 1 reads them, Task 6 shows them |
| SOQL window for queries | Task 6, the editor on the right |
| History in a different config file, keyed by login | Task 3 |
| Run a Python script defined in the config | Task 4, with Task 2 building the arguments |
| Login and query substituted into the params | Task 2 |
| Capture the output | Task 4 |
| Output in its own window | Task 5 |
| Search function | Task 5, `find_matches` and the window |
| Config file, history file, parser rules | Task 1 |
| Error handling table | Task 6 dialogs, Task 7 recovery loop, Task 4 exit code |
| Script missing, or not a Python file | Task 6, `_script_problem`, reported in the output window |
| A non-zero exit shows an error line | Task 6, `_poll` |
| Testing plan | Tasks 1 to 8, one test file each |
| Acceptance criteria | Task 8 step 7 checks them by hand |
