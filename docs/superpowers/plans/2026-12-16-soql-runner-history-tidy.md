# History Tidying and Dedupe Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Tidy every query before it goes into the history (no carriage returns, no trailing spaces on a line, no runs of blank lines, nothing blank at either end) and never keep two copies of the same query for a login.

**Architecture:** `soqlrunner/history.py` gains `tidy_query()` and a private `_tidy_and_dedupe()`. `History.add` tidies and skips a query the login already has; `History.load` tidies and dedupes what the file holds before applying the limit. The script arguments are untouched.

**Tech Stack:** Python 3.12, `unittest`.

## Global Constraints

- Spec: `docs/superpowers/specs/2026-12-16-soql-runner-history-tidy-design.md`.
- Config changes go in `config/soql-runner-example.ini` only. `config/soql-runner.ini` is never created or edited. This round needs no config change.
- Tests live under `tests/`; temporary fixtures under `tests/.tmp/`, which is git-ignored.
- Files are written `encoding="utf-8"` and keep the repository's CRLF line endings.
- The history file format does not change.
- No new dependency.
- One conventional commit per task. Nothing is pushed until the last task.

---

### Task 1: tidy and dedupe the history

**Files:**
- Modify: `soqlrunner/history.py`
- Modify: `README.md`
- Test: `tests/test_history.py`, `tests/test_tui.py`

**Interfaces:**
- Consumes: `History` as it is today.
- Produces: `tidy_query(text: str) -> str`; `History.add` and `History.load`
  tidy and dedupe.

- [ ] **Step 1: Write the failing tests**

Add to `tests/test_history.py` a `TidyQueryTest` class (carriage returns,
trailing spaces, blank-line runs, both ends, indentation, whitespace only), a
`DedupeTest` class (a duplicate is skipped, noise-only differences count as
duplicates, an empty query is not saved, the limit still drops the oldest) and
load tests (existing entries are tidied and deduped with the newest copy kept;
the limit applies after the dedupe).

Add to `tests/test_tui.py` a test that runs the same query twice and finds one
entry in the history file.

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python -m unittest tests.test_history tests.test_tui -v`

Expected: FAIL, with `AttributeError: module 'soqlrunner.history' has no attribute 'tidy_query'`.

- [ ] **Step 3: Add the tidying**

In `soqlrunner/history.py`:

```python
def tidy_query(query: str) -> str:
    """The query without its noise.

    Carriage returns go, every line loses its trailing spaces, runs of blank
    lines become one blank line, and nothing blank is left at either end.
    Leading spaces stay, so indentation survives.
    """
    lines = [
        line.rstrip()
        for line in query.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    ]
    kept: list[str] = []
    for line in lines:
        if not line and kept and not kept[-1]:
            continue
        kept.append(line)
    while kept and not kept[0]:
        del kept[0]
    while kept and not kept[-1]:
        del kept[-1]
    return "\n".join(kept)


def _tidy_and_dedupe(queries: list[str]) -> list[str]:
    """The queries tidied, oldest first, with only the newest copy of each."""
    seen: set[str] = set()
    kept: list[str] = []
    for query in reversed(queries):
        tidy = tidy_query(query)
        if not tidy or tidy in seen:
            continue
        seen.add(tidy)
        kept.append(tidy)
    kept.reverse()
    return kept
```

- [ ] **Step 4: Use it in add and load**

```python
    def add(self, login: str, query: str) -> None:
        """Save a query for a login, unless it is already there."""
        if self.limit <= 0:
            return
        tidy = tidy_query(query)
        if not tidy:
            return
        entries = self._data.setdefault(login, [])
        if tidy in entries:
            return
        entries.append(tidy)
        if len(entries) > self.limit:
            del entries[: len(entries) - self.limit]
```

and in `load`, replace the limit block with:

```python
            queries = _tidy_and_dedupe(queries)
            if len(queries) > self.limit:
                queries = queries[len(queries) - self.limit :]
```

- [ ] **Step 5: Document it**

In `README.md`, in "The history file", add a paragraph on the tidying and the
dedupe.

- [ ] **Step 6: Run the tests**

Run: `python -m unittest discover -s tests -t .`

Expected: OK.

- [ ] **Step 7: Commit**

```powershell
git add soqlrunner/history.py tests/test_history.py tests/test_tui.py README.md
git commit -m "feat: tidy and dedupe the queries saved in the history"
```

---

### Task 2: final checks

**Files:**
- Modify: none expected.

- [ ] **Step 1: Run the tkinter scan**

Run: `python -c "import pathlib, re, sys; bad = [str(p) for p in pathlib.Path('.').rglob('*.py') if '.tmp' not in p.parts and re.search(r'^\s*(import tkinter|from tkinter)', p.read_text(encoding='utf-8'), re.M)]; print(bad); sys.exit(1 if bad else 0)"`

Expected: prints `[]` and exits 0.

- [ ] **Step 2: Run the whole suite**

Run: `python -m unittest discover -s tests -t .`

Expected: OK.

- [ ] **Step 3: Check the tree**

Run: `git status -sb`

Expected: nothing modified.

- [ ] **Step 4: Report to the caller**

Report the suite count, what the tidying removes, how duplicates are handled,
and that the file is rewritten on the next save.
