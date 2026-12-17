"""Turn a script's parameter template into a real argument list.

The template is tokenised first, so a quoted query stays in one piece, and
the placeholders are replaced inside each token afterwards, so the query is
never re-read as a template.
"""

from __future__ import annotations

import re
import subprocess
import sys

from .settings import ObjectsEntry, SchemaEntry, ScriptEntry

LOGIN_TOKEN = "{login}"
SOQL_TOKEN = "{soql}"
TABLE_TOKEN = "{table}"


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


def _substitute(tokens: list[str], values: dict[str, str]) -> list[str]:
    """Replace the named placeholders inside each token.

    One pass, so a value that happens to contain the text of another
    placeholder is not rewritten by it.
    """
    pattern = re.compile("|".join(re.escape(token) for token in values))
    return [
        pattern.sub(lambda match: values[match.group(0)], token) for token in tokens
    ]


def substitute(tokens: list[str], login: str, soql: str) -> list[str]:
    """Replace the login and query placeholders inside each token."""
    return _substitute(tokens, {LOGIN_TOKEN: login, SOQL_TOKEN: soql})


def build_argv(entry: ScriptEntry, login: str, soql: str) -> list[str]:
    """The full command line for a run: interpreter, script, then the parameters."""
    interpreter = entry.python or sys.executable
    arguments = substitute(tokenize_params(entry.params), login, soql)
    return [interpreter, str(entry.resolved_path), *arguments]


def build_schema_argv(entry: SchemaEntry, login: str, table: str) -> list[str]:
    """The command line for a schema run: interpreter, tool, then the parameters."""
    interpreter = entry.python or sys.executable
    arguments = _substitute(
        tokenize_params(entry.params), {LOGIN_TOKEN: login, TABLE_TOKEN: table}
    )
    return [interpreter, str(entry.resolved_path), *arguments]


def build_objects_argv(entry: ObjectsEntry, login: str) -> list[str]:
    """The command line for an objects run: interpreter, tool, then the parameters."""
    interpreter = entry.python or sys.executable
    arguments = _substitute(tokenize_params(entry.params), {LOGIN_TOKEN: login})
    return [interpreter, str(entry.resolved_path), *arguments]


def describe_command(argv: list[str]) -> str:
    """A readable rendering of a command line for the status line.

    This is the Windows command line quoting, which is what the user sees and
    can copy on this machine.
    """
    return subprocess.list2cmdline(list(argv))
