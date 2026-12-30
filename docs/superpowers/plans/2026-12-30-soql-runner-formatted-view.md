# A formatted view of the output — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** F5 cycles the output through three views - raw, formatted and table - and the formatted view lays out the JSON in the output with its colons lined up.

**Architecture:** `jsonformat.py` holds the rules and knows nothing about a terminal. `outputview.py` keeps a second `OutputBuffer` holding the laid-out text and hands the text view whichever buffer the mode calls for, so the search, the scroll and the match count need no special case. `tui.py` binds F5 to the cycle and names the view in the option row.

**Tech Stack:** Python 3.12, prompt_toolkit 3.0.53, `json` from the standard library, `unittest`.

## Global Constraints

- Spec: `docs/superpowers/specs/2026-12-30-soql-runner-formatted-view-design.md`.
- F5 goes raw, formatted, table, raw. Output that holds no JSON list of records skips the table, says `not a JSON list of records`, and lands on raw.
- Only values that decode as JSON are laid out; everything else in the output is left character for character.
- The search, the scroll and the match count run over the text that is drawn.
- The raw text, the table, the save actions and the cell dialog are untouched.
- No new dependencies. `pyodbc` must never be imported at module level and no test may import it.
- Files are LF, `encoding="utf-8"`; no CR bytes.
- Never append `2>&1` to a `python -m unittest` command.
- Commit each task as the repo author: `git -c user.name='Scott Yates' -c user.email='ScottYates@users.noreply.github.com' commit`.
- This plan pushes in its last step.

---

### Task 1: the rules in jsonformat.py

**Files:**
- Create: `soqlrunner/jsonformat.py` - `formatted_lines()`
- Test: `tests/test_jsonformat.py`

**Interfaces:**
- Consumes: nothing.
- Produces: `formatted_lines(lines: list[str]) -> list[str]`.

- [ ] **Step 1: Write the failing tests**

```python
class FormattedLinesTest(unittest.TestCase):
    def test_the_colons_of_a_block_are_lined_up(self):
        lines = ['{"Id": "006", "Name": "First"}']

        self.assertEqual(
            formatted_lines(lines),
            ["{", '  "Id":   "006",', '  "Name": "First"', "}"],
        )

    def test_output_without_json_is_left_alone(self):
        lines = ["one", "two"]

        self.assertEqual(formatted_lines(lines), lines)

    def test_text_around_the_json_is_left_alone(self):
        lines = ["fetching ...", '{"Id": "1"}', "done"]

        self.assertEqual(
            formatted_lines(lines),
            ["fetching ...", "{", '  "Id": "1"', "}", "done"],
        )
```

- [ ] **Step 2: Run the tests to verify they fail**

```bash
python -m unittest tests.test_jsonformat
```

Expected: the module fails to import, for `formatted_lines` is not there yet.

- [ ] **Step 3: Write the rules**

```python
_JSON_START = re.compile(r"[\[{]")
_MEMBER = re.compile(r'^(?P<indent> *)"(?P<key>(?:[^"\\]|\\.)*)" *:(?P<rest>.*)$')


def _member(line: str) -> tuple[str, str, str] | None:
    found = _MEMBER.match(line)
    if found is None:
        return None
    return found["indent"], found["key"], found["rest"]


def _aligned(lines: list[str]) -> list[str]:
    """The lines of a JSON value with the colons of each indent lined up.

    Every key at one indent is padded to the widest key at that indent, so the
    colons of an object sit in one column even where a nested object sits
    between two of its keys.
    """
    members = [_member(line) for line in lines]
    widths: dict[str, int] = {}
    for member in members:
        if member is not None:
            indent, key, _rest = member
            widths[indent] = max(widths.get(indent, 0), len(key))
    out: list[str] = []
    for line, member in zip(lines, members):
        if member is None:
            out.append(line)
            continue
        indent, key, rest = member
        value = rest.strip()
        padding = " " * (widths[indent] - len(key) + 1)
        out.append(
            f'{indent}"{key}":{padding}{value}' if value else f'{indent}"{key}":'
        )
    return out


def formatted_lines(lines: list[str]) -> list[str]:
    """The output with every JSON value in it laid out and its colons aligned."""
    if not lines:
        return []
    text = "\n".join(lines)
    decoder = json.JSONDecoder()
    out: list[str] = []
    # Where the text that has not been written yet starts, and where the next
    # value is looked for. They part company when a brace turns out not to be
    # JSON, for that text is still to be written.
    position = 0
    search = 0
    while True:
        found = _JSON_START.search(text, search)
        if found is None:
            break
        start = found.start()
        try:
            value, end = decoder.raw_decode(text, start)
        except (ValueError, RecursionError):
            search = start + 1
            continue
        before = text[position:start]
        if before:
            out.extend((before[:-1] if before.endswith("\n") else before).split("\n"))
        out.extend(_aligned(json.dumps(value, indent=2, ensure_ascii=False).split("\n")))
        position = end
        search = end
    rest = text[position:]
    if rest:
        out.extend((rest[1:] if rest.startswith("\n") else rest).split("\n"))
    return out
```

- [ ] **Step 4: Run the tests to verify they pass**

```bash
python -m unittest tests.test_jsonformat
```

Expected: `OK`.

- [ ] **Step 5: Commit**

```bash
git add soqlrunner/jsonformat.py tests/test_jsonformat.py
git -c user.name='Scott Yates' -c user.email='ScottYates@users.noreply.github.com' commit -m "feat: lay out the JSON in the output with its colons aligned"
```

---

### Task 2: the view in outputview.py

**Files:**
- Modify: `soqlrunner/outputview.py` - `formatted`, the `text` buffer, `toggle_view()`
- Test: `tests/test_outputview.py`

**Interfaces:**
- Consumes: `formatted_lines` from Task 1; `OutputBuffer`.
- Produces: `OutputView.formatted`, `OutputView.text`, `OutputView.toggle_view()` and `OutputView.view_name()`.

- [ ] **Step 1: Write the failing tests**

```python
    def test_the_cycle_goes_raw_formatted_table_raw(self):
        view = OutputView()
        view.append_lines(['[{"Id": "1"}]'])

        view.toggle_view()
        self.assertEqual(view.view_name(), "formatted")
        view.toggle_view()
        self.assertEqual(view.view_name(), "table")
        view.toggle_view()
        self.assertEqual(view.view_name(), "raw")

    def test_the_formatted_view_draws_the_laid_out_text(self):
        view = OutputView()
        view.append_lines(['{"Id": "006", "Name": "First"}'])
        view.toggle_view()

        rows = [row_text(row) for row in view.rows(10, 80)]

        self.assertEqual(rows[1], '  "Id":   "006",')
```

- [ ] **Step 2: Run the tests to verify they fail**

```bash
python -m unittest tests.test_outputview
```

Expected: `AttributeError: 'OutputView' object has no attribute 'toggle_view'`.

- [ ] **Step 3: Write the view**

```python
    @property
    def text(self) -> OutputBuffer:
        """The buffer the text view draws: the laid-out one while formatted."""
        if not self.formatted:
            return self.buffer
        if self._formatted is None:
            self._formatted = OutputBuffer()
            self._formatted.append_lines(formatted_lines(self.buffer.lines()))
            self._formatted.set_filter(
                self.needle, self.match_case, self.use_regex, self.hide_non_matching
            )
        return self._formatted

    def view_name(self) -> str:
        """Which of the three views is on."""
        if self.table:
            return "table"
        return "formatted" if self.formatted else "raw"

    def toggle_view(self) -> None:
        """F5: raw, then formatted, then the table, then raw again."""
        ...
```

Every method that draws or searches the text - `rows()`, `apply_search()`, `match_count()`, `next_match()`, `previous_match()`, `position()` - uses `self.text` instead of `self.buffer`. `append_lines()` empties `_formatted`, so the laid-out text is built again from the whole capture.

- [ ] **Step 4: Run the tests to verify they pass**

```bash
python -m unittest tests.test_outputview
```

Expected: `OK`.

- [ ] **Step 5: Commit**

```bash
git add soqlrunner/outputview.py tests/test_outputview.py
git -c user.name='Scott Yates' -c user.email='ScottYates@users.noreply.github.com' commit -m "feat: add the formatted view to the output"
```

---

### Task 3: the key, the option row, the docs and the push

**Files:**
- Modify: `soqlrunner/tui.py` - the F5 binding and `_search_flags()`
- Modify: `README.md` - the output view section
- Test: `tests/test_tui.py` - the tests that reach the table with one F5

**Interfaces:**
- Consumes: `OutputView.toggle_view()`, `OutputView.view_name()`.

- [ ] **Step 1: Write the failing tests**

A test that F5 reaches the formatted view first and the table second, and one that the option row names the view.

- [ ] **Step 2: Run the tests to verify they fail**

```bash
python -m unittest tests.test_tui.OutputViewKeysTest
```

- [ ] **Step 3: Wire the key and the row**

```python
        @bindings.add("f5", filter=output)
        def _view(event):
            self._output_view.toggle_view()
```

and in `_search_flags()`:

```python
            (f"view: {view.view_name()}", "F5"),
```

Every test that reached the table with one F5 now presses it twice, for the cycle passes through the formatted view first.

- [ ] **Step 4: Run the tests to verify they pass**

```bash
python -m unittest tests.test_tui
```

- [ ] **Step 5: Describe the view in the README**

The F5 row of the output view's key table becomes the cycle, and a paragraph after the table names the three views and says what formatted does.

- [ ] **Step 6: Run the whole suite**

Run in the background, for it takes about ten minutes:

```bash
python -m unittest discover -s tests -t .
```

Expected: `OK` with 9 skips. Do not push until it has finished and passed.

- [ ] **Step 7: Commit and push**

```bash
git add soqlrunner/tui.py tests/test_tui.py README.md docs/superpowers
git -c user.name='Scott Yates' -c user.email='ScottYates@users.noreply.github.com' commit -m "docs: describe the formatted view of the output"
git fetch -q origin
git -c http.https://github.com/.extraheader="AUTHORIZATION: basic $(printf 'x-access-token:%s' "$GITHUB_TOKEN" | base64 -w0)" push -q origin main
git rev-list --left-right --count origin/main...HEAD
```

Expected: `0\t0`.

## Notes from the build

- `toggle_table()` stays as it was, for the tests that want the table alone; the key is bound to the cycle.
- F5 reaches the table with two presses from the raw text, because the cycle goes raw, formatted, table.
- The colons are lined up per indent across the whole value rather than only between neighbouring lines, and the padding goes after the colon with one space before the value.
- A brace that turns out not to be JSON moves only the search on; the text is still written, so nothing is dropped.