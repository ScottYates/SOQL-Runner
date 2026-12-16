# Position Border Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Show where the pane is in the output box's top border: the range of lines or rows on screen, the total, a percent, a position word and, in the table, the sideways offset.

**Architecture:** `soqlrunner/outputview.py` gains a `Position` dataclass and `OutputView.position()`, computed from the current scroll state and the last known pane height. `soqlrunner/tui.py` gives `BoxedArea` an optional right-hand label and formats the position for the output box only.

**Tech Stack:** Python 3.12, prompt_toolkit 3.0.53, `unittest`.

## Global Constraints

- Spec: `docs/superpowers/specs/2026-12-16-soql-runner-position-border-design.md`.
- Config changes go in `config/soql-runner-example.ini` only. `config/soql-runner.ini` is never created or edited. This round needs no config change.
- Tests live under `tests/`; temporary fixtures under `tests/.tmp/`, which is git-ignored.
- Files are written `encoding="utf-8"` and keep the repository's CRLF line endings.
- The three boxes of the main screen draw exactly as they do now.
- No new dependency.
- One conventional commit per task. Nothing is pushed until the last task.

---

### Task 1: the position in the output border

**Files:**
- Modify: `soqlrunner/outputview.py`
- Modify: `soqlrunner/tui.py`
- Modify: `README.md`
- Test: `tests/test_outputview.py`, `tests/test_tui.py`

**Interfaces:**
- Consumes: `OutputView` as it is today.
- Produces: `outputview.Position` (first, last, total, percent, where, left)
  and `OutputView.position() -> Position`; `BoxedArea(..., right=callable)`;
  `Tui._output_position() -> str`.

- [ ] **Step 1: Write the failing tests**

Add a `PositionTest` class to `tests/test_outputview.py`: the range, total,
percent and word at the top, in the middle, at the bottom and while following;
the total counting shown rows under F4 hide; the table counting data rows only;
the sideways offset only in the table; an empty output.

Add to `tests/test_tui.py`: the border text for a long output, the label at
the right end, a narrow border dropping it, and the login box unchanged.

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python -m unittest tests.test_outputview tests.test_tui -v`

Expected: FAIL, with `AttributeError: 'OutputView' object has no attribute 'position'`.

- [ ] **Step 3: Add the position**

In `soqlrunner/outputview.py`:

```python
@dataclass(frozen=True)
class Position:
    """Where the pane is: the rows on screen and how far down they sit."""

    first: int
    last: int
    total: int
    percent: int
    where: str
    left: int
```

and

```python
    def position(self) -> Position:
        """Where the pane is right now, without waiting for the next draw."""
        scrolling = self._scroll_rows()
        total = len(scrolling)
        room = self._room()
        most = max(0, total - room)
        top = most if self.follow else min(max(self.top, 0), most)
        first = top + 1 if total else 0
        last = min(top + room, total)
        percent = round(100 * last / total) if total else 0
        if self.follow:
            where = "following"
        elif top == 0:
            where = "top"
        elif top >= most:
            where = "bottom"
        else:
            where = ""
        return Position(first, last, total, percent, where, self.left if self.table else 0)
```

- [ ] **Step 4: Put it in the border**

In `soqlrunner/tui.py`:

- `BoxedArea.__init__` takes `right=None` and keeps it;
- `top_line` asks the label for the room it has (`spare - 2`), pads it with a
  space each side, and leaves it out when fewer than 9 columns are left;
- the output box is built with `right=self._output_position`;
- `_output_position(room)` returns `lines 7-35 of 102  34%  bottom`, with `rows`
  in the table, `col +N` when scrolled sideways and `0 lines` when empty. The
  parts are joined by two spaces, and when they do not fit the word is dropped
  first, then the offset, then the percent; the range is always kept.

- [ ] **Step 5: Document it**

In `README.md`, in the output view section, add a sentence on the border text.

- [ ] **Step 6: Run the tests**

Run: `python -m unittest discover -s tests -t .`

Expected: OK.

- [ ] **Step 7: Commit**

```powershell
git add soqlrunner/outputview.py soqlrunner/tui.py tests/test_outputview.py tests/test_tui.py README.md
git commit -m "feat: show the position in the output border"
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

Report the suite count, the exact border text in each mode, and that the real
console rendering is still unverified by machine.
