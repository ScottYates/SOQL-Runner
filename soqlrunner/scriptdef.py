"""Turn a script's parameter template into a real argument list.

The template is tokenised first, so a quoted query stays in one piece, and
the placeholders are replaced inside each token afterwards, so the query is
never re-read as a template.
"""

from __future__ import annotations

import shlex
import subprocess
import sys

from .settings import ScriptEntry

LOGIN_TOKEN = "{login}"
SOQL_TOKEN = "{soql}"


def tokenize_params(text: str) -> list[str]:
    """Split a parameter template into tokens, keeping quoted regions together.

    posix=False keeps backslashes in Windows paths instead of treating them
    as escapes.
    """
    lexer = shlex.shlex(text, posix=False)
    lexer.whitespace_split = True
    lexer.commenters = ""
    tokens = []
    for token in lexer:
        if len(token) >= 2 and token[0] == token[-1] and token[0] in "\"'":
            token = token[1:-1]
        tokens.append(token)
    return tokens


def substitute(tokens: list[str], login: str, soql: str) -> list[str]:
    """Replace the login and query placeholders inside each token."""
    return [
        token.replace(LOGIN_TOKEN, login).replace(SOQL_TOKEN, soql)
        for token in tokens
    ]


def build_argv(entry: ScriptEntry, login: str, soql: str) -> list[str]:
    """The full command line for a run: interpreter, script, then the parameters."""
    interpreter = entry.python or sys.executable
    arguments = substitute(tokenize_params(entry.params), login, soql)
    return [interpreter, str(entry.resolved_path), *arguments]


def describe_command(argv: list[str]) -> str:
    """A readable rendering of a command line for the status line."""
    return subprocess.list2cmdline(list(argv))
