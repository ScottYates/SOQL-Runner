# SOQL Runner objects picker

Date: 2026-12-17. Status: approved by Scott.

## Why

His words: "add a hotkey to get a list of the objects (tables) available. add
the script the same way as the other two. the output should look like this:",
followed by a table with the columns API Name, Label, Custom, Queryable,
Createable, Updateable and Deletable.

## Decisions taken with Scott

- F8 opens the picker from the three boxes, the way F7 opens the field picker.
- The picker is a list with a bar, like the field picker: Up and Down, Home and
  End, PageUp and PageDown, a filter line, and Esc to cancel.
- Enter swaps the table in the query: the name after FROM is replaced, and a
  query with a SELECT and no FROM gets § FROM <name>§ at its end.
- The tool is named in its own §[objects]§ section, read the way §[schema]§ is,
  and is passed the selected login.
- The example script is a stand-in that prints a fixed list in the format he
  showed, the way the other two example scripts do.

## What changes

### The tool and its configuration

- §scripts/example_objects.py§ prints a header, a rule of dashes, then one row
  per object: the API name, the label, and True or False for custom, queryable,
  createable, updateable and deletable.
- §[objects]§ in the configuration holds §path§, §params§ and §python§, read
  exactly as §[schema]§ is. A section with no §path§ is a configuration error;
  leaving the section out is not, and F8 then says no objects tool is
  configured.
- §params§ may use §{login}§. There is no table to pass.
- §soqlrunner/scriptdef.py§ gains §build_objects_argv(entry, login)§.

### Reading the output

- §soqlrunner/objects.py§ gains §Object§ and §parse_objects(lines)§.
- The output is searched for a table rather than assumed to be one: a header
  line holding the words API Name, Label, Custom, Queryable, Createable,
  Updateable and Deletable in any case, then a line of dashes. Anything the
  tool prints before or after the table is ignored.
- A row is the API name, then the label, then the five flags. The label sits
  between the name and the flags and may hold spaces, so a row is read from
  both ends: the first word is the name, the last five words are the flags, and
  everything between them is the label with its own spacing kept.
- The rows end at the first line that is not a row.

### The picker

- F8 in the three boxes opens it. With no login selected it says "Select a
  login first." With no §[objects]§ section it says "No objects tool is
  configured."
- The tool runs in the background and the picker opens at once, showing
  §loading the objects of <login> ...§ until the tool ends. The result is kept
  for the login, so F8 again on the same login opens at once. A failed request
  is not kept, so F8 tries again.
- The box is titled §Objects§ with the count. A failure shows the reason and
  then the tool's own output, which Up and Down scroll.
- A row shows the API name, the label and the five flags, clipped to the pane.
- The filter line narrows the list by fuzzy match on the API name.
- The status line shows how many objects there are, then any message.
- The hint line reads "Enter use table   Esc cancel   Up/Down move   PgUp/PgDn
  page   Home/End jump   Ctrl+Q quit".
- Quitting stops the tool.

### Enter

- The name after FROM is replaced by the chosen one, and the cursor sits after
  it.
- A query with a SELECT and no FROM gets § FROM <name>§ at its end.
- A FROM with nothing after it yet gets the name right after it, so a query
  typed as far as §SELECT id, name from§ takes the table.
- An empty editor gets §SELECT Id FROM <name>§, so a new query can be started
  from the list.
- Anything else, a query with no SELECT at all or a FROM that already holds
  something a table name cannot replace such as a subquery, is left alone and
  stays open. The picker says "The query has no SELECT to put a table in." for
  the first, and "The query's FROM already holds something a table name cannot
  replace." for the second.
- Esc leaves the query alone.

## Testing

New cases in §tests/test_settings.py§ and §tests/test_scriptdef.py§:

- The §[objects]§ section is read, and a missing one gives None.
- A section with no path, and one with an unusable params template, are
  configuration errors.
- §build_objects_argv§ passes the login and honours the interpreter override.

New cases in §tests/test_objects.py§:

- The sample rows are read, with the flags as booleans.
- A label holding spaces, and one holding several spaces, stays whole.
- The rows end at a blank line; text before and after the table is ignored.
- The header is found in another case, and a header with no rule is skipped.
- A row whose flag is not True or False, whose name is not an API name, or
  that has too few parts, ends the rows.
- Output with no table, and no output at all, give nothing.

New cases in §tests/test_soql.py§:

- §set_table§ replaces the table and leaves the rest of the query alone.
- It works whatever the case of the keywords.
- A query with a SELECT and no FROM gets the FROM at its end.
- A FROM with nothing after it gets the name right after it.
- A query with no SELECT, and a FROM that already holds something else, give
  None, and §table_problem§ says which.

New cases in §tests/test_tui.py§:

- F8 with no login, with no §[objects]§ section and with a missing tool file
  says so and stays on the three boxes.
- F8 starts the tool with the login, opens the picker at once and shows the
  loading line while the tool runs.
- The list appears when the tool ends, with the flags drawn.
- A second F8 on the same login starts no second tool.
- A failed request shows the reason and the tool's output, and is tried again.
- The filter narrows the list, and the bar moves, pages and jumps as it does
  in the field picker.
- Esc cancels and leaves the query alone.
- Enter swaps the table, appends a FROM, names the table after a bare FROM,
  fills an empty editor, and says so when the query has no SELECT or the FROM
  holds something else.
- Quitting stops the tool.

The whole suite stays green.

## Not in scope

- No change to the field picker, the output view, the table or the cell box.
- No new keys other than F8.
- The filter matches the API name only, not the label.
- The picker does not fetch the schema of the object it puts in the query.
