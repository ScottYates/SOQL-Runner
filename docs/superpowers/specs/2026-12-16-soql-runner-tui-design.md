# SOQL Runner TUI - Design Spec

Date: 2026-12-16
Status: approved by Scott, written spec reviewed
Project root: `C:/Users/Scott/.minimax/agents/coder/workspace/soql-runner/`

Superseded in part: the boxed areas, the per-area colours and the empty history
behaviour are described in `2026-12-16-soql-runner-tui-polish-design.md`, which
replaces the screen layout in section 7.1, the history box wording and the
Esc-from-editor row of the key table in section 7.2.

## 1. Purpose

Replace the tkinter front end of SOQL Runner with a text user interface built on prompt_toolkit, keeping the core unchanged.

What the user asked for:

1. A text user interface instead of a GUI.
2. The login store holds a list of usernames such as `ABC-DEV-UAT` and `DEF-PROD-UAT`.
3. The login list is fuzzy-filtered by what the user types. Enter on a login moves to the query history for that login, which is fuzzy-filtered the same way. Enter again lands the query in the SOQL editor. Ctrl+Enter in the editor runs it.

The tool still never talks to Salesforce. It hands a login and a query to the user's own script and reports what that script printed.

## 2. Non-goals

- No change to the parts that already work: `[settings]`, `[script:*]`, the history file format, parameter substitution, child process handling.
- No SOQL parser, no Salesforce client, no credential handling.
- No mouse-driven interface. Mouse support stays off so terminal text selection and copy work as usual.
- No theming or colour configuration. Only the default prompt_toolkit style plus three emphasis styles.
- No packaging to a binary.

## 3. Project layout

```
soql-runner/
  soql_runner.py             entry point, python soql_runner.py [--config PATH] [--history PATH]
  requirements.txt           prompt_toolkit
  soqlrunner/
    __init__.py
    settings.py              main config load, path resolution
    scriptdef.py             script entry model + param template expansion
    history.py               per-login query history, separate INI file
    runner.py                subprocess launch, streamed output
    output.py                captured output and the search state over it (pure)
    outputview.py            the output view: scroll position, following, search flags, save to file
    fuzzy.py                 fuzzy matching for the two filter boxes (pure)
    tui.py                   the prompt_toolkit application: main screen, key wiring, config error screen
    console_input.py         Windows key input that can tell Ctrl+Enter from Enter
    desktop.py               open a folder in the file manager
  config/
    soql-runner.ini          hand-edited config
    query-history.ini        generated history, one section per login
  scripts/
    example_export.py        example target script, prints to stdout
  tests/
    test_settings.py
    test_scriptdef.py
    test_history.py
    test_runner.py
    test_output.py
    test_outputview.py
    test_fuzzy.py
    test_tui.py
    test_console_input.py
    test_entry.py
    test_end_to_end.py
  docs/superpowers/specs/     this document
  README.md
```

`soqlrunner/ui.py` and `soqlrunner/dialogs.py` are deleted. `tests/test_ui.py` is replaced by `tests/test_tui.py`. `requirements.txt` holds `prompt_toolkit>=3.0.53,<4`.

`tui.py` only draws and wires keys. Every rule that can be wrong lives in `settings.py`, `history.py`, `scriptdef.py`, `runner.py`, `output.py`, `outputview.py` and `fuzzy.py`, which are pure Python and unit tested. `console_input.py` is the one Windows-specific module and is tested with synthetic key records.

## 4. Configuration changes

### 4.1 `[logins]`

Each key is a login name and the value is ignored. A file written for the old GUI, with a description after the equals sign, still loads.

```ini
[logins]
ABC-DEV-UAT =
ABC-DEV-PROD =
DEF-PROD-UAT =
```

- `Settings.logins` becomes `tuple[str, ...]` in file order. The `Login` dataclass is removed.
- A login name keeps the case it was written with (`optionxform = str`).
- `allow_no_value` stays `False`, so a bare name with no equals sign is still a parse error rather than a login. Allowing it would also turn a mistyped line inside a `[script:*]` section into an option with no value, which weakens the checks that catch a broken script section.

### 4.2 Everything else

`[settings]`, `[script:<name>]`, the history file and parameter substitution are unchanged from the GUI spec (`2026-12-15-soql-runner-design.md`, sections 4.1 to 4.4).

## 5. Fuzzy matching (`fuzzy.py`)

```python
@dataclass(frozen=True)
class FuzzyMatch:
    text: str
    score: int
    positions: tuple[int, ...]

def fuzzy_match(needle: str, text: str) -> FuzzyMatch | None: ...
def fuzzy_filter(needle: str, items: Sequence[str]) -> list[FuzzyMatch]: ...
```

Rules:

1. The needle is lowercased and its spaces are removed. `sel acc` therefore matches `SELECT Id, Name FROM Account`.
2. A match requires every needle character to appear in the text, in order, ignoring case. Gaps are allowed, so `adu` matches `ABC-DEV-UAT`.
3. Every alignment of the needle inside the text is scored and the best one is kept, so a match that starts a word beats the same characters found earlier inside a word. When two alignments score the same, the one whose positions come first in the text wins. `positions` are indices into the original text, so the highlight lines up even when lowercasing would change lengths.
4. Score, higher is better:

| Term | Value |
| --- | --- |
| each matched character | +10 |
| a match at the start of a word (index 0, or after one of `- _ . space / @ , (`) | +15 |
| a match that directly follows the previous match | +10 |
| each unmatched character before the first match or between two matches | -1 |
| each character of the text's length | -1 |

5. `fuzzy_filter` drops non-matches and sorts by score, highest first. Equal scores keep the order of `items`, because the sort is stable.
6. An empty needle, or one made only of spaces, matches everything with score 0 and no positions, in the order of `items`.

Matched characters are drawn bold and underlined in the list rows.

## 6. Captured output (`output.py`)

The Tk window goes. The state behind it stays as a pure class with no prompt_toolkit import, so the search rules can be tested without a terminal.

```python
class OutputBuffer:
    def __init__(self) -> None: ...
    def append_lines(self, lines: list[str]) -> None: ...
    def lines(self) -> list[str]: ...              # everything captured
    def set_filter(
        self, needle: str, match_case: bool, use_regex: bool, hide_non_matching: bool
    ) -> str | None: ...                            # the re.error text, or None
    def visible_lines(self) -> list[str]: ...      # all lines, or only matching lines when hiding
    def visible_rows(self) -> list[tuple[int, str]]: ...   # (captured line index, text) per row
    def visible_row(self, line_index: int) -> int | None: ...  # the row a captured line sits on
    def matches(self) -> list[Match]: ...
    def current(self) -> Match | None: ...
    def next_match(self) -> None: ...
    def previous_match(self) -> None: ...
```

- `set_filter` recomputes the matches with `find_matches` and resets the current position. When the pattern cannot be used it returns the `re.error` text, leaves the previous filter in place and changes nothing.
- `visible_lines` returns every captured line, or only the lines holding a match when hide non-matching is on and a needle is set.
- `next_match` and `previous_match` wrap around. With no current match, next goes to the first and previous to the last.
- The buffer holds no view state. Scrolling, following the tail, the search flags and saving to a file belong to `outputview.py`.

`find_matches` and `Match` keep their names and behaviour, so the existing tests for them stay.

## 7. Main screen (`tui.py`)

### 7.1 Layout

Top to bottom:

```
 SOQL Runner                                        script: export (Example script)
 Login    abc|
   > ABC-DEV-UAT
     ABC-DEV-PROD
     DEF-PROD-UAT
 History  (ABC-DEV-UAT, 12 saved)  acc|
     SELECT Id, Name FROM Account WHERE ...
     SELECT Id FROM Contact WHERE AccountId = ...
 SOQL
   SELECT Id, Name FROM Account WHERE
   |
 Will run: python C:\...\example_export.py --login ABC-DEV-UAT --soql "SELECT ..."
 Enter select / down   Esc up   Ctrl+Enter run   F5 run   Ctrl+Q quit
```

1. Title line: `SOQL Runner`. When more than one script is configured, the active script is shown on the right and F2 appears in the hint line. The first script is active at start.
2. Login box: the label and filter input, then the filtered list, at most 8 rows.
3. History box: the label and filter input, then the filtered list, at most 10 rows. The label reads `History (pick a login)` until a login is chosen, then `History (<login>, N saved)`.
4. SOQL editor: multi-line, takes the remaining height, wraps long lines.
5. Status line: the command that would run, plus the result of the last run, as in the GUI.
6. Key hint line.

Each list is drawn by a small control that renders the slice of rows around the highlighted row, using the height its window gives it. The highlighted row is marked with `> ` and drawn in reverse video. If the filter matches nothing, the list shows `(no match)`.

Focus is one of three places: the login filter, the history filter, or the editor. Focus starts in the login filter. Choosing a login does not change the editor text.

On a short terminal the two lists shrink first, down to one row each; the editor keeps at least three rows.

### 7.2 Keys on the main screen

| Key | Where | Action |
| --- | --- | --- |
| typing | login or history filter | refilters as each character arrives and puts the highlight on the first row |
| Up / Down | login or history filter | moves the highlight, clamped at both ends; the cursor stays in the filter |
| Enter | login filter | picks the highlighted login, loads its queries newest first, clears the history filter, moves focus to the history filter |
| Enter | history filter | puts the highlighted query in the editor and moves focus to the editor |
| Enter | editor | inserts a new line (the editor's own behaviour) |
| Ctrl+Enter | editor | runs |
| F5 | anywhere | runs |
| F2 | anywhere | next script, only when more than one is configured |
| Esc | history filter | focus moves up to the login filter |
| Esc | editor | focus moves up to the history filter |
| Esc | login filter | clears the login filter text |
| Ctrl+Q, Ctrl+C | anywhere | quits, stopping a running script first |

Enter with nothing matching does nothing and puts `no login matches` or `no query matches` on the status line. Enter in the history filter before a login is chosen says `pick a login first`.

Application-level bindings are consulted before the default editing bindings of the focused control, so Enter in a filter box selects a row instead of accepting the line. Nothing is bound to Enter at application level while the editor has focus, so the editor's own new line behaviour stands.

### 7.3 Run

Checks, in this order, each one reporting on the status line and running nothing:

1. the config defines at least one login;
2. a login is selected;
3. the config defines at least one script;
4. the query is not blank;
5. no run is already in progress, which means the child is still running or its output has not been drained yet.

Then:

1. `build_argv(script, login, query)`. A `ValueError` from a hand-edited params template is reported on the status line.
2. The script problem check (file missing, or not a `.py` file) writes its line into a new output view and starts no child.
3. `runner.start(argv, cwd=script.resolved_path.parent)`. An `OSError` or `RuntimeError` writes `[error] the script could not be started: ...` into the output view.
4. Only after the child has started: the query is added to the login's history and the history file is written, skipped when `history_limit` is 0. A save failure is reported on the status line and the run continues.
5. The screen switches to the output view and a background task starts draining the runner. That task keeps running when the view is left, so a run that was stopped still reports its end.

The status line shows `Running: <command>` while a run is in progress, and the result of the last run once it has finished.

## 8. Output view

Full screen, opened by a run. A new run starts a new buffer, so the previous run's output is replaced. The state and the rendering of this view live in `soqlrunner/outputview.py`; `tui.py` wires the keys to it.

```
 Output - ABC-DEV-UAT                                   running
   Connecting to ABC-DEV-UAT
   200 rows
   ...
 Find: account|   [ ] case  [ ] regex  [ ] hide   3 matches
 Enter next   Shift+Tab previous   F2 case   F3 regex   F4 hide   Ctrl+S save   Ctrl+X stop   Esc back
```

- The pane shows the captured lines. It follows the tail as lines arrive, until the user scrolls up; scrolling back to the bottom resumes following.
- The search line uses the existing `find_matches` rules: substring by default, case-insensitive unless match case is on, regular expression when regex is on. Matches are highlighted, the current match is drawn in reverse video, and the count is shown.
- Hide non-matching shows only lines with a match. Search always runs over the whole captured output in memory, not over what is visible.
- An invalid regular expression is reported on the search line and the previous filter stays in effect.

The search line has focus when the view opens, so typing searches at once. Up and Down scroll one line; PageUp and PageDown scroll one pane.

| Key | Action |
| --- | --- |
| typing in the search line | live search |
| Enter | next match |
| Shift+Tab | previous match |
| F2 | toggle match case |
| F3 | toggle regex |
| F4 | toggle hide non-matching |
| Ctrl+S | save the whole captured output to a file |
| Ctrl+X | stop the running script, stay in the view |
| Esc | back to the main screen, stopping a running script |
| Up / Down / PageUp / PageDown | scroll |

When the run ends the title line shows the result, `exit <code> in <seconds>s`; the command that ran stays on the main screen's status line, because a query inside it would not fit on one row. A non-zero exit adds `[exit code N]` as the last line. A run the user stopped ends with `[stopped by the user]` and the status line says `Stopped`, because the exit code of a killed child says nothing about the script.

### 8.1 Save to file

Ctrl+S writes every captured line, not only the visible ones, to the folder holding the config file:

- name `soql-output-<YYYYmmdd-HHMMSS>.txt`; if that file exists, `-1`, `-2` and so on are appended until the name is free;
- written with `encoding="utf-8"` and `newline="\n"`;
- on success the search line shows `saved <path>`; on `OSError` it shows the error and nothing is claimed to be saved.

Copy all is dropped. With mouse support off, selecting text in the terminal and copying it with the terminal's own shortcut works, and that covers the case Copy all served.

## 9. Windows key input (`console_input.py`)

prompt_toolkit's `Win32Input` turns on the console's VT100 input mode when it can (`input/win32.py:80` and `:888`). That reader yields only the character, so Ctrl+Enter arrives as a plain Enter. The key-record reader keeps the modifier flags, and its base class already turns Ctrl+Enter into Escape followed by ControlJ (`input/win32.py:499`).

- `create_key_input()` returns `ConsoleKeyInput()` on Windows when stdin is a console, and prompt_toolkit's own `create_input()` otherwise.
- `ConsoleKeyInput(Win32Input)` sets `_use_virtual_terminal_input = False`, closes the reader the base class created and replaces `console_input_reader` with `CtrlEnterReader()`. Its `raw_mode()` returns `KeyRecordRawMode()`, a subclass of prompt_toolkit's `raw_mode` that clears `ENABLE_VIRTUAL_TERMINAL_INPUT` for the duration of raw mode and puts the console's original mode back when raw mode ends. prompt_toolkit's own `raw_mode` only ever sets that flag and never clears it (`input/win32.py:847`), so a console that already had it on would turn key presses into VT sequences, which carry no modifier flags, and Ctrl+Enter would arrive as a plain Enter.
- `CtrlEnterReader(ConsoleInputReader)` overrides `_event_to_key_presses`. When `ev.KeyDown`, `ev.VirtualKeyCode == 0x0D` and `ev.ControlKeyState` has `LEFT_CTRL_PRESSED` or `RIGHT_CTRL_PRESSED` set, it returns `[KeyPress(Keys.Escape, ""), KeyPress(Keys.ControlJ, "")]`. Every other record goes to the base class. The override covers the case where the console reports the key as a carriage return, which the base class does not convert.
- The run binding is the two-key sequence `"escape", "c-j"`, filtered to the editor. `Application.timeoutlen` is set to 0.05 seconds so a lone Esc, which is a prefix of that sequence, is acted on almost at once. The two keys of Ctrl+Enter arrive in one batch, so the sequence always matches.

The real key press cannot be exercised by an automated run. The unit test feeds synthetic `KEY_EVENT_RECORD`s to `_event_to_key_presses`; pressing the key in a real terminal is the hand check. The raw mode is covered by patching the console mode calls, so that test needs no console either.

## 10. Config error screen

`soqlrunner.tui.ask_config_action(path, message) -> str` shows a full-screen message with the path, the message, and `R retry   O open config folder   any other key exit`.

- The screen owns the side effect: on O it calls `desktop.open_folder(path.parent)`. When the folder does not exist, or cannot be opened, the screen says so and stays up.
- It returns `"retry"` after an R press, and after an O press that opened the folder, so the config is read again and the screen reappears until the file is fixed. Any other key returns `"exit"`.
- `soql_runner.load_config(config_path, history_path, report)` keeps its loop and no longer imports anything from the desktop. It re-reads on `"retry"` and returns `(None, "exit")` for any other answer.
- `desktop.open_folder(path)` opens the folder with `os.startfile`.

## 11. Error handling

| Condition | Behaviour |
| --- | --- |
| Config file missing | Error screen with the exact path and `file not found`. R, O, or any other key. |
| Config file unparseable | Error screen with the path and the parser's text. Same three outcomes. |
| O pressed, folder missing or unopenable | The error screen says which and stays. |
| Config file starts with a UTF-8 byte order mark | Read as `utf-8-sig`, so it loads with or without a BOM. |
| History file unreadable | Status line warning at start, history starts empty, the run continues. |
| History file cannot be saved | Status line message, the run continues. |
| Script file missing, or not a `.py` file | First line of the output view. No child is started. |
| Child cannot be started | `[error] the script could not be started: ...` in the output view. |
| Script exits non-zero | `[exit code N]` as the last output line, plus the title line. |
| Child writes to stderr | Streamed into the output view beside stdout, in arrival order. |
| Query blank, no login, no script, run already in progress | Status line message, no run. |
| Invalid regex in the search line | Message on the search line, the previous filter stays in effect. |
| Save to file fails | The search line shows the error, nothing is claimed to be saved. |
| Ctrl+Q or Ctrl+C during a run | The child is stopped, and the application waits for the stop to finish before the process exits, so no child is left behind. |

No condition closes the tool unexpectedly. A child process that hangs can always be stopped with Ctrl+X, or by leaving the output view.

## 12. Testing

`unittest`, all files under `tests/`. Scratch files go under `tests/.tmp/`, never `%TEMP%`.

- `test_fuzzy.py`
  - A subsequence matches, a missing character does not.
  - Matching ignores case; positions index the original text.
  - Spaces in the needle are skipped.
  - An empty needle, or one of only spaces, returns everything in order.
  - Ranking: a word-start match beats a mid-word one, a consecutive run beats a scattered one, an earlier match beats a later one, a shorter text beats a longer one, and equal scores keep the input order.
- `test_settings.py`
  - `logins` is a tuple of names in file order, with case preserved.
  - A value after the equals sign is ignored, so an old config with descriptions still loads.
- `test_output.py`
  - The existing `find_matches` tests stay.
  - The new `OutputBuffer`: appending lines, applying a needle with the three flags, next and previous match wrapping, hide non-matching, and an invalid regex leaving the previous filter in place.
- `test_outputview.py`
  - The pane shows the tail while it is following, stops following when scrolled up, and follows again at the bottom.
  - A match is drawn in the match style and the current match in the reverse style.
  - Hide non-matching leaves only the matching lines.
  - An invalid pattern is reported and the previous filter stays.
  - Save to file writes every captured line, adds a suffix when the name is taken, and reports an error when the file cannot be written.
- `test_tui.py`
  - Drives a real prompt_toolkit `Application` headless with `create_pipe_input()` and `DummyOutput()`, and a fake runner passed in. The keys are written to the pipe in stages with a short pause between them, because a background task started by a key handler only runs when the application gets time to act; the harness then ends the application and awaits it, so `run_async()` returns and the state can be asserted.
  - Initial focus is the login filter. Typing filters the list and puts the highlight on the best match.
  - Up and Down move the highlight and stop at the ends.
  - Enter on a login loads that login's queries newest first and focuses the history filter.
  - Enter on a history row puts the query text in the editor and focuses the editor.
  - Enter in the editor adds a line; the `escape`, `c-j` sequence and F5 each call the runner once with the expected argv and working directory.
  - Esc walks focus up one box, and at the top clears the filter.
  - Ctrl+Q exits with the running child stopped.
  - The output view shows streamed lines, the search highlights matches and counts them, next and previous move the current match, hide non-matching hides lines, and Ctrl+S writes the file next to the config.
  - Esc in the output view stops a running child.
  - The config error screen returns retry for R and for an O press that opened the folder, exit for any other key, and says so when the folder does not exist.
- `test_console_input.py`
  - Synthetic `KEY_EVENT_RECORD`s: Ctrl+Enter with either Ctrl key held, reported as a line feed or as a carriage return, becomes Escape plus ControlJ. Plain Enter with no Ctrl held, and another key with Ctrl held, are left to the base class. The reader is built without its constructor, so no console is opened. Skipped unless `sys.platform == "win32"`.
  - The raw mode, with the console mode calls patched: a console that already has `ENABLE_VIRTUAL_TERMINAL_INPUT` set has that flag cleared while raw mode runs, keeps echo, line and processed input cleared, and gets its original mode back when raw mode ends. No console is opened. Skipped unless `sys.platform == "win32"`.
- `test_entry.py`
  - `load_config` re-reads on `"retry"` and returns `(None, "exit")` for any other answer. No tkinter import remains.
- `test_runner.py`, `test_history.py`, `test_scriptdef.py`, `test_end_to_end.py`
  - Unchanged, apart from anything that named the removed window classes.

## 13. Decisions and rationale

| Decision | Why |
| --- | --- |
| prompt_toolkit | Scott's choice. It is the only mature Python TUI toolkit that can be driven headless in tests, and it reads Windows key records, which is what makes Ctrl+Enter detectable. |
| Fuzzy subsequence with a score | Scott asked for a fuzzy match. The score puts the obvious choice first, so Enter usually does what the user meant. |
| Three boxes on one screen, Enter down, Esc up | Scott's choice. |
| Full-screen output view with a search line | Scott's choice. It keeps the three boxes readable while a long run streams. |
| Force the console key-record reader on Windows | The default VT100 input mode drops modifier flags, so Ctrl+Enter cannot be told from Enter. |
| F5 as a second run key | Scott's choice. It is the key the GUI already used, and it works in any terminal. |
| History newest first | Scott's choice. The query just run is the one most likely to be wanted again. |
| Save to file kept, Copy all dropped | Scott's choice, and terminal selection covers copying. |
| Logins are plain names, values ignored | Scott asked for a list of usernames. Old configs keep working. |
| The error screen owns "open folder" | It keeps `load_config` a pure loop and lets the screen report a folder that does not exist. |
| Stop runs off the interface thread | `runner.stop()` waits up to 5 seconds for the child, which would freeze the screen. |

## 14. Acceptance criteria

1. `python soql_runner.py` starts a full-screen TUI with the login filter focused, and no tkinter window appears.
2. Typing in the login filter narrows the list by fuzzy match, with the best match highlighted first and the matched letters marked.
3. Enter on a login fills the history box with that login's queries, newest first, and moves focus to the history filter.
4. Typing in the history filter narrows it, and Enter puts the query in the editor and moves focus to the editor.
5. Ctrl+Enter in the editor runs the configured script with the login and the query as separate arguments. F5 does the same.
6. The output view shows the child's stdout and stderr as they arrive, and the search highlights matches with the right count.
7. Esc walks back up, and Ctrl+Q quits and leaves the terminal as it was.
8. The query that ran is in the login's history list and in the history file on disk.
9. The whole suite passes on Python 3.12 with prompt_toolkit 3.0.53.
