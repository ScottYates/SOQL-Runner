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
