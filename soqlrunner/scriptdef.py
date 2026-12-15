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
    opens the token or sits inside it. Backslashes are never treated as
    escapes, so a Windows path survives intact.

    Raises ValueError when a quote is never closed.
    """
    tokens: list[str] = []
    current: list[str] = []
    quote: str | None = None
    for char in text:
        if quote is not None:
            if char == quote:
                quote = None
            else:
                current.append(char)
            continue
        if char in "\"'":
            quote = char
            continue
        if char.isspace():
            if current:
                tokens.append("".join(current))
                current = []
            continue
        current.append(char)
    if quote is not None:
        raise ValueError(f"unterminated quote in the parameter template: {text!r}")
    if current:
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
