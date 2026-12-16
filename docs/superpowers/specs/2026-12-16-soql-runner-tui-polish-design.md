# SOQL Runner TUI polish: boxes, colour and an empty history

Date: 2026-12-16. Status: approved by Scott.

## Why

Three requests, in his words:

1. "use color better to diferentiate areas."
2. "use lines and boxes around areas."
3. "allow for there being no histor for a soql query, and just put you in the editor."

## Scope

Changes `soqlrunner/tui.py`, `tests/test_tui.py` and `README.md`.

This spec supersedes parts of `2026-12-16-soql-runner-tui-design.md`: the screen
layout in section 7.1, the history box wording, and the Esc-from-editor row of
the key table in section 7.2.

Nothing else changes: the keys, the filter behaviour, the run logic, the output
view keys, the configuration file and the history file all stay as they are.

## Layout

The main screen keeps its title line, its three areas and its two chrome lines.
Each area becomes a box with a top line carrying the area name, two side rails
and a bottom line.

```
 SOQL Runner    script: export: Example script
┌ Login ───────────────────────────────────────┐
│ filter  abc|                                 │
│ > ABC-DEV-UAT                                │
│   ABC-DEV-PROD                               │
│   DEF-PROD-UAT                               │
└──────────────────────────────────────────────┘
┌ History (ABC-DEV-UAT, 12 saved) ─────────────┐
│ filter  acc|                                 │
│   SELECT Id, Name FROM Account WHERE ...     │
└──────────────────────────────────────────────┘
┌ SOQL ────────────────────────────────────────┐
│ SELECT Id, Name FROM Account WHERE           │
│                                              │
└──────────────────────────────────────────────┘
 Will run: python ...   |   exit 0 in 1.2s
 Enter select / down   Esc up   Ctrl+Enter run   F5 run   Ctrl+Q quit
```

Rules:

- The name in the top line replaces the old label line in front of each area, so
  a box costs two rows and gives one back. The net cost is three rows.
- The filter input inside the login and history boxes carries a dim ` filter `
  prompt instead of the old area label.
- The status line and the key hint line stay unboxed below the three areas.
- The output view boxes the output pane, titled
  `Output - <login>    <result>`. The Find line, the flags line and the hint line
  stay below it, unboxed.
- The configuration problem screen puts its text in a box titled
  `SOQL Runner - configuration problem`.
- Border characters are the thin box drawing set: `┌ ┐ └ ┘ ─ │`. The top line is
  `┌─ <name> ───┐` cut to the pane width; the bottom line is `└────┘`.
- Heights do not change in spirit: the login list still shows at most 8 rows and
  the history list at most 10, each shrinking to 1 row before anything else
  gives way, and the editor keeps at least 3 rows.

## Colour

Every colour is a named ANSI colour, so the terminal theme decides the shade and
the interface reads on a light background as well as a dark one. No hex values.

| Class | Colour | Used for |
| --- | --- | --- |
| `border.login` | cyan | the login box |
| `border.history` | magenta | the history box |
| `border.editor` | green | the SOQL box |
| `border.output` | yellow | the output box |
| `border.error` | yellow | the configuration problem box |
| `match.login` | cyan, bold | matched characters in the login list |
| `match.history` | magenta, bold | matched characters in the history list |
| `row.selected` | reverse | the highlighted row, across its full width |
| `title` | bold | the title line |
| `label` | dim | the ` filter ` prompt and the area names when unfocused |
| `hint` | dim | the key hint lines |
| `status.warn` | yellow | a warning or refusal on the status line |

Focus is shown by weight, not by a different hue: the focused area's border and
its name are bold, every other area's are plain. The name of an unfocused area is
dim.

The highlighted row is reverse video across the whole row, not only on the two
character marker as before. A matched character inside the highlighted row keeps
its area colour and bold weight on top of the reverse video.

The status line is plain for the command and the last result, and yellow when it
carries a message, which is what every `_message` value is: a warning or a
refusal.

## A login with no saved queries

- Enter on a login that has no saved queries moves focus straight to the editor.
- The history box stays on screen. Its name reads
  `History (<login>, no queries yet)` and its single row reads `(no queries yet)`.
- Before a login is chosen the name reads `History (pick a login)` and the single
  row reads `(pick a login)`.
- With queries saved but nothing matching the filter, the row still reads
  `(no match)`.
- Esc from the editor goes to the login box when the chosen login has no saved
  queries, and to the history filter when it has some.
- The guards stay: Enter in the history filter with no matches says
  `no query matches`, and Enter in the history filter before a login is chosen
  says `pick a login first`.

Choosing a login still leaves the editor text alone.

## Testing

- The rendered main screen contains the box characters and the three area names,
  captured through a plain text output so no terminal is touched.
- Each area's border carries its own class, and the focused area's border class
  is the bold variant in the style table.
- The highlighted row is reverse video across the full width.
- Enter on a login with no saved queries focuses the editor, and Esc from the
  editor then returns to the login box.
- The history rows read `(pick a login)`, `(no queries yet)` and `(no match)` in
  their three situations.
- The whole suite stays green.

## Not in scope

- No colour switch and no `--no-color` flag.
- No mouse support.
- No change to the output view keys.
- The earlier spec's wording that the filter needle is "lowercased" is left
  alone; the code folds per character and that was already ruled on.
