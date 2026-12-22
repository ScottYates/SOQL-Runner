# SOQL Runner history preview — design

**Goal:** while the history box has the focus, the query editor shows the full text of the row under the bar — on entering the box and on every change of the selection — and the text the editor held comes back when the box is left without picking a query.

This supersedes the history preview rules of `2026-12-17-soql-runner-main-screen-and-fields-design.md`, which kept the preview from writing over text typed in the editor or picked with Enter.

## What the screen does

- Entering the history box — a login picked with Enter, or Esc from the editor — puts the row under the bar in the editor at once.
- Every change of the selection puts the new row there: Up, Down, Home, End, Ctrl+Home, Ctrl+End, typing in the filter, and Ctrl+Delete.
- The editor shows the whole query, wrapped, with the cursor at its start, the way it does today.
- The text the editor held when the box was entered is remembered with its cursor position, and comes back when the box is left without picking: Esc to the login box, or F7 or F8 opening a picker.
- Enter keeps the row that was picked and forgets the remembered text.
- F5 in the history box runs the row on show and keeps it: the remembered text is forgotten, so the editor holds the query that was run.
- With nothing under the bar — no saved query, or a filter that matches nothing — nothing is written and the editor keeps what it holds; leaving the box still brings the remembered text back.
- When the editor was empty, or held a row the preview itself wrote, nothing is remembered, and leaving the box leaves the row on show in the editor, as today.

## How it is built

- `soqlrunner/tui.py` keeps `_preview`, the text the preview last wrote, and gains `_browsing`: the editor text and cursor position to put back, or `None` when there is nothing to put back.
- `_preview_history()` loses the rule that the editor must be empty or already hold a preview. It writes the row under the bar whenever it is called; every caller is a moment the history box has the focus, or is about to.
- `_enter_history()` runs where the focus lands in the history box (`_select_login` with saved queries, `_escape_editor`). It remembers the editor's text and cursor when the text is the user's own — `_preview` is `None` and the editor is not empty — and then previews.
- `_leave_history()` runs where the focus leaves the box without a pick (`_escape_history`, `open_fields`, `open_objects`). It puts the remembered text and cursor back and clears `_preview`, because the text is the user's own again.
- `_select_history()` clears `_browsing` and `_preview` and takes the row, as it does today.
- `run_query()` clears `_browsing` and `_preview` when the history box has the focus, so the row that ran stays in the editor.
- No hook is added to prompt_toolkit: it has no focus-changed callback, and the places that move the focus in and out of the history box are few and known.

## The README

The paragraph that describes the preview is rewritten: the editor shows the row under the bar whenever the history box has the focus, and your own text comes back when you leave the box without picking.

## Tests

- `tests/test_tui.py`, `HistoryPreviewTest`, driven headless: entering the box from the editor with a query of your own shows the row under the bar at once; moving the bar replaces it; Esc puts your text and cursor back; F7 and F8 put it back; Enter keeps the picked row; F5 keeps the row that ran; a filter that matches nothing writes nothing and leaving still restores; an empty editor keeps the row on show when the box is left; Ctrl+Delete follows the row that slides up.
- The two cases that asserted the old rule change meaning: a query typed in the editor, and a query picked with Enter, are shown over while the bar moves in the box, and come back when the box is left.

## What does not change

- The login box, the history filter and its fuzzy match, the keys of the history box, and the history file.
- Ctrl+Delete and what it does to the file.
- The look of the preview: the whole query, wrapped, cursor at its start.
- No new dependencies; every file stays UTF-8 with LF line endings.
