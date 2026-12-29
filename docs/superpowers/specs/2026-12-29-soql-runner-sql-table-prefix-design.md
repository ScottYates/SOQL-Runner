# The tables SQL Server export can use

**Date:** 2026-12-29
**Status:** approved

## What this adds

The table picker of the SQL Server export shows every table the server has, as it does today, but a table whose name does not start with `sql_table_prefix` is drawn in a darker grey and cannot be chosen. The filter box says which prefix is in force.

## Why

The tool creates its tables with a prefix and only ever drops a table that already has it, but the picker offered every table in the database as though it were a target. A database with hundreds of tables left the tool's own tables lost among them, and a slip of the bar could send rows into a table the tool does not own.

Hiding the other tables outright was the first thought, but the tables still exist and someone has to be able to see that they are there. Showing them greyed, with the reason on screen, says what can be used without pretending the rest is gone.

## The list

- The picker still lists every base table the server has, `+ create a new table` first, then the tables in the order they come in today: the tables that already have the prefix first, the rest in the order the server gave them.
- That order holds however the filter box is typed: a usable table always comes before a greyed one, and inside each group the filter's own ranking stands.
- A table whose **name** does not start with `sql_table_prefix` is drawn in a darker grey. The schema is not part of the match, so `dbo.SFEX_Orders` is usable.
- A greyed row carries no fuzzy-match highlight, so the whole row reads as switched off.
- The match is the one the drop rule already uses, `has_prefix`: it ignores case, and an empty prefix turns the rule off, so nothing is greyed.
- The bar still moves over every row, so the list scrolls the way it does now.

## Selecting

- Enter on a greyed row does nothing but put `only tables starting with <prefix> can be used` in the status line. The picker stays where it is.
- Enter on a usable row goes on to the verify step, as it does today.
- `+ create a new table`, typing the name of a new table, the verify step and the insert and drop rules are unchanged. A typed name is still prefixed, so it can only ever name a table the tool owns.

## Saying what the filter is

- While the table list is up and a prefix is set, the filter box prompt reads ` tables starting with <prefix>: ` instead of ` filter `.
- On the server list, and when the prefix is off, the prompt stays ` filter `.

## Where the code goes

- `soqlrunner/tui.py`:
  - `_match_rows()` and `_match_row()` take an optional `dimmed` flag; a dimmed row is drawn in `class:row.dimmed` and carries no `class:match.<area>` highlight
  - `STYLE` gains `row.dimmed`, a dark grey foreground
  - `_sql_rows()` passes dimmed for a table row whose name lacks the prefix
  - `_sql_choose()` refuses a table row without the prefix and says why in `_sql_message`
  - `self.sql_filter` takes a `_sql_filter_prompt()` that names the prefix while the table list is up
- `soqlrunner/sqlserver.py` is untouched: the list still comes back whole and the interface decides what may be used.
- `tests/test_tui.py` - the new tests.
- `README.md` - one paragraph in the SQL Server section.

## Tests

- **Greyed rows:** a table without the prefix is drawn in `class:row.dimmed` and with no match highlight; a table with the prefix is drawn as before.
- **The match ignores case:** `sfex_orders` is usable when the prefix is `SFEX_`.
- **The rule can be turned off:** with an empty prefix no row is greyed.
- **A greyed row cannot be chosen:** Enter on it leaves the picker on the table list and puts `only tables starting with <prefix> can be used` in the status line.
- **A usable row still works:** Enter on a prefixed table reaches the verify step.
- **The prompt names the prefix:** the filter prompt reads ` tables starting with <prefix>: ` in the table list, and ` filter ` on the server list and when the prefix is off.
- **The order is unchanged:** prefixed tables still come first, the rest in the server's order.
- **The order survives a filter:** with text typed in the filter box, a prefixed table still comes before a greyed one, whatever the filter scored them.
- **The rest still works:** creating a table by name, the verify step and the insert and drop rules behave as before.

## Files

- `soqlrunner/tui.py`
- `tests/test_tui.py`
- `README.md`