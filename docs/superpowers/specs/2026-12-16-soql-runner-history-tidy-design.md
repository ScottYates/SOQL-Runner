# SOQL Runner history tidying and dedupe

Date: 2026-12-16. Status: approved by Scott.

## Why

One request, in his words:

"trim end spaces and extranouse line feeds, and carraige returns from the soql
queries when saving them to history. make sure to dedupe so that we don't have
multiples of the same thing"

## Decisions taken with Scott

- Carriage returns are removed and runs of blank lines collapse to one blank
  line. Blank lines at the start and the end are removed.
- Trailing spaces are trimmed on every line. Leading spaces are kept, so
  indentation survives.
- A query already in that login's history is skipped: nothing is added and the
  order does not change.
- The entries already in the history file are tidied and deduped when the file
  is loaded, keeping the newest copy of each query.

## What changes

### Tidying

A new `tidy_query(text)` in `soqlrunner/history.py`:

1. Carriage returns are removed: CRLF and a lone carriage return both become a
   line feed, so no words are joined.
2. Trailing spaces and tabs are removed from every line.
3. Runs of blank lines collapse to one blank line.
4. Blank lines at the start and the end are removed.

It is applied to every query before it is saved and to every entry when the
file is loaded.

### Dedupe

- `History.add` tidies the query, then skips it when that login already has the
  same tidied text. An empty query is not saved.
- A query that differs only in noise counts as the same query.
- `History.load` tidies what is already in the file and keeps only the newest
  copy of each query, then applies the limit, so duplicates no longer take up a
  slot.
- The file itself is rewritten the next time a query is saved.

### What does not change

- The script still runs with the query as typed, stripped at both ends as now.
  Only the history entry is tidied.
- The file format is the same. The comparison is per login and exact.

## Testing

- Tidying: carriage returns, trailing spaces on a line, runs of blank lines,
  blank lines at both ends, indentation kept, whitespace-only input.
- Adding: the query is tidied; a duplicate is skipped; noise-only differences
  count as duplicates; an empty query is not saved; the limit still drops the
  oldest.
- Loading: existing entries are tidied and deduped with the newest copy kept;
  the limit applies after the dedupe.
- The interface: running the same query twice leaves one entry in the file.
- The whole suite stays green.

## Not in scope

- No case-insensitive or fuzzy comparison: two queries that differ in wording
  are two queries.
- No change to the history file format or to the limit's meaning.
- The editor text is not rewritten when a query is run.
