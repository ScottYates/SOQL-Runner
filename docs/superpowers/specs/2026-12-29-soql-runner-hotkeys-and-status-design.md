# Every hotkey stands out, and the status bar never cuts

**Date:** 2026-12-29
**Status:** approved

## What this adds

Every key name drawn anywhere in the tool is drawn in `class:hotkey` — bold, bright cyan — the way `R`, `T` and `S` already are on the save line. And no status line loses text: a status line that does not fit one row wraps onto more rows instead of being cut short.

## Why

The save line showed that picking out the keys works: the three letters that choose a save now read as keys to press. Every other line still draws its keys in the same dim grey as the words around them, so `Ctrl+S save`, `F7 fields` and `Y use it` all look like description.

The status lines have the same problem in another shape. A status line is one row tall: its text is cut with an ellipsis to leave room for the tail, and whatever the window cannot show is dropped without a mark. On a narrow terminal the option row of the table view loses `0 matches` and `arrows move the bar` this way, and the main screen's hint line — one row tall while every other view's takes three — loses its tail the moment the hint needs two rows.

## Marking a key

- A key is marked where it is written, with braces: `{Ctrl+S} save`, `{Esc} cancel`, `{arrows} move the bar`.
- One helper, `_hotkey_fragments(text, style="class:hint")`, turns such a string into fragments: what is inside braces becomes `class:hotkey`, everything else keeps the style it was given, and the braces never reach the screen.
- The words on screen do not change. Only the style of the key names does.
- Nothing is guessed. A `{` with no closing `}` is drawn as itself, so a message that happens to contain a brace is left alone.
- Text that is not written with braces is never marked, so dynamic text — errors, notes, `Will run: ...`, `Enter a SOQL query first.` — keeps one style.

## Every key on screen

- **The six hint lines:** `_hint_text` (main), `_output_hint_text` (the save offer, the table hint and the text hint), `_fields_hint_text`, `_cell_hint_text`, `_objects_hint_text` and `_sql_hint_text` in all five of its states.
- **The option row:** the keys in front of each flag, and `arrows` in `arrows move the bar`. The match count, the filter and sort summaries and any note stay unmarked.
- **The save line:** `R`, `T`, `S` **and `Esc`**. `Esc` was left dim when the save line was first picked out; every key on screen now includes it.
- **The status tail:** `Ctrl+C` in `Ctrl+C again to quit` is a hotkey; the rest of the note stays in `status.warn`.
- **The SQL box's own prompt lines:** `Enter` in `then press Enter`, `Esc cancels.`, and the `Y`, `N`, `I` and `D` choices.
- **The configuration-problem screen** shown at start-up: `R` in `R retry` and `O` in `O open config folder`.
- The words, the keys and what each key does are unchanged everywhere.

## The status bar never cuts

- Status rows are drawn by a new control, `StatusLines`, which wraps them the way a hint is wrapped — the parts are the ones the three spaces between them mark out, every line starts with a space, at most `HINT_ROWS` (3) lines — and goes further: a part too long for the row is broken at its spaces across rows instead of being cut. A part that fits a row of its own is kept whole.
- Hint lines keep `HintLines` and keep their own rule, that a part is never broken: a hint's parts are short key-and-meaning pairs.
- A row that needs more than `HINT_ROWS` lines has its last line cut short with an ellipsis. Nothing is dropped before that.
- `_status_row()` no longer cuts its own text to make room for the tail. It appends the tail — `Could not reach the clipboard`, `Ctrl+C again to quit` — and the whole row wraps. `_status_room()` goes with it.
- Every status row may take up to `HINT_ROWS` rows: the main status line, the option row, the cell legend, and the fields, objects and SQL status lines.
- The main screen's hint line grows from one row to up to `HINT_ROWS`, the way the other views' hint lines already behave.

## What it costs

The strip under the boxes can take up to six rows instead of two — three for the status row, three for the hint line. A window takes only the rows its text needs, so the boxes lose rows only while the text is long enough to need them.

## What stays as it is

- Box contents, box title lines and the Find and filter prompts still clip. The ask was the status bar.
- No key changes what it does; no binding is added or removed.
- `README.md` gains one line saying that keys are picked out and status lines wrap; no key table changes.

## Where the code goes

- `soqlrunner/tui.py`:
  - `_hotkey_fragments()` sits beside `_wrap_hint_fragments()`
  - the six hint callables, `_search_line_text()`, `_quit_hint()`, `_sql_prompt_lines()` and the text of `ask_config_action()` carry braces around their keys and are drawn through `_hotkey_fragments()`
  - `_sql_rows()` draws the prompt lines as fragments and cuts them with `_clip_fragments()`
  - `StatusLines` and `_wrap_status_fragments()` sit beside `HintLines` and `_wrap_hint_fragments()`; every status window uses `StatusLines` and the main hint window uses `HintLines`, both with `height=Dimension(min=1, max=HINT_ROWS)` and `dont_extend_height=True`
  - `ask_config_action()` draws its text through a module-level `_config_action_text()`, so the marking can be tested
  - `_status_row()` appends the tail and cuts nothing; `_status_room()` is removed
- `tests/test_tui.py` - the new tests; `StatusTailTest` moves to the new behaviour and `StatusRoomTest` goes, because nothing is cut to make room any more.
- `README.md` - one line.

## Tests

- **Every hint line marks its keys:** for each of the six hint callables, the keys it names are in `class:hotkey` and nothing else on the line is; the text of the line is what it was before.
- **`Esc` is a hotkey:** on the save line and on every hint line that names it.
- **Dynamic text is never marked:** a status message that contains `Enter` or a brace, a note in the option row, and a SQL status message all stay in one style.
- **The option row:** its keys and `arrows` are hotkeys; its counts, summaries and notes are not.
- **The tail:** `Ctrl+C` is a hotkey and the rest of the note stays in `status.warn`.
- **The SQL prompt lines and the configuration screen** mark their keys.
- **A status row too long for one row keeps everything:** every word survives across the rows, and the tail sits at the end of the last row.
- **A status row that needs more than three rows** is cut short with an ellipsis on its last line, and no line is wider than the pane.
- **The main hint line takes the rows it needs,** up to three.
- **The rest still works:** the save offer, the SQL picker, the fields and objects pickers and the cell view behave as before.

## Files

- `soqlrunner/tui.py`
- `tests/test_tui.py`
- `README.md`