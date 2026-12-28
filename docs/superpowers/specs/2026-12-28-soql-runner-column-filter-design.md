# Filtering by the column the bar is on

**Date:** 2026-12-28
**Status:** approved
**Builds on:** `2026-12-22-soql-runner-sort-everywhere-design.md` and `2026-12-22-soql-runner-hint-wrapping-design.md`

## What this adds

1. In every table view the filter only looks at the column the bar is on, instead of every column.
2. The column name sits next to the filter box.
3. Moving the bar to another column re-applies the same filter text to that column at once.
4. F7 switches a view back to searching every column, and back again.

## Scope

In: the output table (the Find box), the objects picker (F8) and the fields picker (F7).

Out: the login, history and SQL Server lists, which have no columns; the output view's text mode, which has no columns either; the true/false filters (F10) and F12, which are unchanged; saved per-column filters, which this does not add.

## The rule

- The filter matches **the column the bar is on**, and nothing else.
- Moving the bar to another column **re-applies the same filter text to the new column** straight away. The bar does not jump: it stays on the record it was on when that record is still shown, and otherwise keeps its place among the rows shown.
- An **empty filter scopes nothing**: the bar moves freely and every row stays.
- A search never changes the bar's column. The column is the scope, so the search follows it rather than the other way round.

## All columns again (F7)

- **F7** toggles a view between *the bar's column* and *all columns*. The bar's column is the default, and the default is what a view opens with.
- Each view keeps **its own switch while it stays open**; nothing is written to disk. **Every view opens column-limited**: an F7 switch does not carry into the next time that view opens, and F5 counts as opening it again. A run of a query builds a fresh output view, so the output table opens column-limited as well.
- With all columns on, moving the bar does not change what the filter matches, and a match may sit in any column. The bar and the fields cursor still move; the scope simply stops following them.
- F7 does nothing in the output view's text mode, where there are no columns.
- The prompt says so: ` Find in all columns: ` in the output table, ` filter all columns ` in the pickers.

## The output table

- `TableGrid.set_search` takes the scope as a fifth argument, `all_columns`, and remembers it. In column scope it scans only the bar's column; in all-columns scope it scans every cell, as it does today.
- In column scope **every match sits in the bar's column**, so F3 and Shift+F3 step down and up that column and never move the bar sideways.
- Typing in the Find box puts the bar on the first match of the scope, as it does today. When nothing matches, the bar stays where it is, clamped to the rows shown.
- **F4 hide** keeps the rows whose cell matches in the scope: the bar's column in column scope, anywhere in the row in all-columns scope.
- Moving the column with an active filter re-runs the search for the new column. The current match becomes the first match at or after the bar's row, wrapping to the first match when there is none below, so F3 carries on from where the bar is.
- `inherit` takes the scope and the bar's column from the grid it is built from, so a rebuild keeps both. The column is clamped to what the new grid holds.
- **Saving and exporting follow the table on screen.** The CSV and `export_table` use the bar's column and the scope of the table that is on. With the table off there is no column for the bar to be on, so they search every column, as they do today.
- The search line gains `[x] all columns` while the table is on, beside the case, regex, hide and table flags.
- The table hint gains `F7 all columns`.

## The objects picker

- The filter matches the bar's column of the objects table — API Name, Label, Custom, Queryable, Createable, Updateable, Deletable — instead of the API name alone. Matching stays fuzzy and best first, and equal scores keep the order the objects came in.
- The bar's column is held for the session, so it survives the rebuild every filter change causes, F5, and reopening the picker.
- Moving the column re-runs the filter for the new column and keeps the bar on the object it was on when that object is still listed.
- Enter takes the object under the bar from the grid, as it has since the sort work.
- The prompt names the column; the hint gains `F7 all columns`.

## The fields picker

- The picker gains a **column cursor** over three columns: API Name, Type, Label. Left and Right move it; they are unbound today. Home and End keep jumping rows.
- The filter matches the column the cursor is on, fuzzy and best first, or all three with F7.
- The picker holds the fields it lists, in the order it lists them, instead of matches keyed by API name. Everything that read a match's text reads the field's `api_name`, so ticking, Ctrl+A and Enter keep working on the field under the bar.
- The prompt names the column; the hint gains `Left/Right column` and `F7 all columns`.
- The row itself is not marked: the prompt is what says which column the cursor is on.

## The prompts

- Output table: ` Find in <Column>: `, or ` Find in all columns: `, and ` Find: ` in text mode or when the table holds no columns.
- Pickers: ` filter <Column> `, or ` filter all columns `.
- The three prompts become callables, which `BeforeInput` reads again on every draw, so the name follows the bar without rebuilding anything.
- The login, history and SQL Server filter boxes keep their ` filter ` prompt.

## Ranking by index

`fuzzy.py` gains `fuzzy_ranks(needle, rows)`. Each row holds the values of one item to match — one value in column scope, every value in all-columns scope — and the result is the **indexes** of the items that match, best first, equal scores in input order. An item scores its best value.

Indexes rather than texts, because a value alone cannot name its row: two objects can share a label, and the flag columns repeat `True` and `False`.

`fuzzy_filter` stays as it is for the login, history and SQL Server lists.

## Tests

- **fuzzy:** ranks come back as indexes; best first; equal scores in input order; an item scores its best value; an empty needle keeps every item in order.
- **Grid:** a search matches only the bar's column; every match sits in that column; moving the column re-scopes and keeps the record; the current match after a move; hide keeps the rows of the bar's column; all-columns scope behaves as today; the scope and the column survive `inherit`; a search never changes the bar's column.
- **Output view:** the scope is passed to the grid; toggling it re-applies the search; the prompt in column, all-columns and text mode; the search-line flag; the hint names F7.
- **Objects picker:** filtering by Label and by a flag column; the column survives typing and a refresh; moving the column re-filters and keeps the object; Enter picks the object under the bar; the prompt and the hint.
- **Fields picker:** Left and Right move the cursor; filtering by Type and by Label; all columns; the prompt and the hint; Space, Ctrl+A and Enter still act on the field under the bar.
- The existing search tests that assert any-column behaviour are rewritten to the column rule.

## Files

- `soqlrunner/fuzzy.py` — `fuzzy_ranks`.
- `soqlrunner/tablegrid.py` — the scope in `set_search`, re-scoping on a column move, `inherit`.
- `soqlrunner/outputview.py` — the scope flag and its toggle.
- `soqlrunner/tui.py` — F7 in the three views, the fields column cursor, the pickers' listed items, the prompts, hints and the search line.
- `tests/test_fuzzy.py`, `tests/test_tablegrid.py`, `tests/test_outputview.py`, `tests/test_tui.py`.
- `README.md` — the column filter and F7 in the key tables.