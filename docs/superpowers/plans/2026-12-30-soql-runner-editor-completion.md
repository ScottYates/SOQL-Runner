# Field-name completion in the SOQL editor — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** While a SOQL query is typed in the editor, a list under the cursor offers the cached field names of the query's table, the cached table names of the login and the SOQL keywords, picked by the fuzzy match the filter boxes use.

**Architecture:** A new module `soqlrunner/complete.py` holds the rules: the keyword list, the word being typed, the fuzzy ranking of fields, objects and keywords into candidates, and the prompt_toolkit completer that turns candidates into completions. The Tui gives the editor that completer, answers what the cache holds for the selected login and the query's table, floats prompt_toolkit's completion menu over the root layout, and binds the keys that walk and take a name.

**Tech Stack:** Python 3.12, prompt_toolkit 3.0.53 (`Completer`, `Completion`, `CompleteEvent`, `CompletionsMenu`, `Float`, `FloatContainer`), `unittest`.

## Global Constraints

- Spec: `docs/superpowers/specs/2026-12-30-soql-runner-editor-completion-design.md`.
- Nothing is fetched: the completer reads `self._cache` and starts no tool.
- Cached means the cache's own rule: an entry younger than a day, looked up by the exact login and the exact table name as written in the query.
- Keywords are always offered; fields need a login, a table in the query and a cached schema; tables need a login and cached objects.
- An empty word offers nothing, and so does a word inside a quoted string.
- The main hint line is not touched.
- No new dependencies. `pyodbc` must never be imported at module level and no test may import it.
- Files are LF, `encoding="utf-8"`; no CR bytes.
- Tests live in `tests/`; fixtures go under the git-ignored `tests/.tmp/`.
- Never append `2>&1` to a `python -m unittest` command.
- Commit each task as the repo author: `git -c user.name='Scott Yates' -c user.email='ScottYates@users.noreply.github.com' commit`.

---

### Task 1: the rules and the completer

**Files:**
- Create: `soqlrunner/complete.py`
- Create: `tests/test_complete.py`

**Interfaces:**
- Consumes: `soqlrunner.fuzzy.fuzzy_match`, `soqlrunner.schema.Field`, `soqlrunner.objects.Object`.
- Produces, all used by Task 2 and Task 3:
  - `KEYWORDS: tuple[str, ...]`
  - `MATCH_STYLE = "class:match.editor"`
  - `@dataclass(frozen=True) Candidate` with `text: str`, `kind: str` (`"field"`, `"table"` or `"keyword"`), `meta: str`, `positions: tuple[int, ...]`
  - `word_before(text_before_cursor: str) -> str`
  - `candidates(word: str, fields: Iterable[Field] = (), objects: Iterable[Object] = (), keywords: Sequence[str] = KEYWORDS) -> list[Candidate]`
  - `marked(candidate: Candidate) -> StyleAndTextTuples`
  - `SchemaCompleter(source: Callable[[bool], tuple[Sequence[Field], Sequence[Object]]])`, a `prompt_toolkit.completion.Completer` whose `get_completions(document, complete_event)` yields `Completion` objects. The source is called with `complete_event.completion_requested`: True when the user asked for the list with Tab, False when a character was typed.

- [ ] **Step 1: Write the failing tests**

Create `tests/test_complete.py`:

```python
"""Tests for the names the editor offers while a query is typed."""

import unittest

from prompt_toolkit.completion import CompleteEvent
from prompt_toolkit.document import Document

from soqlrunner.complete import (
    KEYWORDS,
    Candidate,
    SchemaCompleter,
    candidates,
    word_before,
)
from soqlrunner.objects import Object
from soqlrunner.schema import Field


def make_field(name, kind="string", label=""):
    return Field(
        api_name=name,
        type=kind,
        length=255,
        required=False,
        custom=False,
        label=label,
    )


def make_object(name, label=""):
    return Object(
        api_name=name,
        label=label,
        custom=False,
        queryable=True,
        createable=True,
        updateable=True,
        deletable=True,
    )


class WordBeforeTest(unittest.TestCase):
    def test_the_word_being_typed_is_read(self):
        self.assertEqual(word_before("SELECT Nam"), "Nam")

    def test_a_word_after_a_dot_is_read(self):
        self.assertEqual(word_before("Account.Na"), "Na")

    def test_nothing_follows_a_space(self):
        self.assertEqual(word_before("SELECT "), "")

    def test_nothing_follows_a_new_line(self):
        self.assertEqual(word_before("SELECT Id\n"), "")

    def test_a_number_is_not_a_word(self):
        self.assertEqual(word_before("LIMIT 1"), "")

    def test_a_word_inside_a_quoted_string_is_not_read(self):
        self.assertEqual(word_before("WHERE Name = 'abc"), "")

    def test_an_escaped_quote_does_not_close_the_string(self):
        self.assertEqual(word_before("WHERE Name = 'it\\'s abc"), "")

    def test_a_word_after_a_closed_string_is_read(self):
        self.assertEqual(word_before("WHERE Name = 'abc' AND Reg"), "Reg")


class CandidatesTest(unittest.TestCase):
    def test_a_field_name_is_offered(self):
        found = candidates("Nam", fields=[make_field("Name", "string")], keywords=())

        self.assertEqual(
            found,
            [Candidate(text="Name", kind="field", meta="string", positions=(0, 1, 2))],
        )

    def test_a_table_name_is_offered(self):
        found = candidates(
            "Acco", objects=[make_object("Account", "Account")], keywords=()
        )

        self.assertEqual([item.kind for item in found], ["table"])
        self.assertEqual(found[0].meta, "Account")

    def test_a_keyword_is_offered(self):
        found = candidates("sel", keywords=KEYWORDS)

        self.assertEqual(
            found,
            [
                Candidate(
                    text="SELECT", kind="keyword", meta="keyword", positions=(0, 1, 2)
                )
            ],
        )

    def test_a_name_matched_out_of_order_comes_back(self):
        found = candidates(
            "bpc", fields=[make_field("BillingPostalCode")], keywords=()
        )

        self.assertEqual([item.text for item in found], ["BillingPostalCode"])
        self.assertEqual(found[0].positions, (0, 7, 13))

    def test_the_best_match_comes_first(self):
        found = candidates(
            "nam", fields=[make_field("Nickname"), make_field("Name")], keywords=()
        )

        self.assertEqual([item.text for item in found], ["Name", "Nickname"])

    def test_names_that_score_the_same_keep_fields_then_tables_then_keywords(self):
        found = candidates(
            "Ab",
            fields=[make_field("Ab")],
            objects=[make_object("Ab")],
            keywords=("Ab",),
        )

        self.assertEqual([item.kind for item in found], ["field", "table", "keyword"])

    def test_an_empty_word_offers_nothing(self):
        self.assertEqual(
            candidates("", fields=[make_field("Name")], keywords=KEYWORDS), []
        )

    def test_a_word_that_matches_nothing_offers_nothing(self):
        self.assertEqual(
            candidates("zzz", fields=[make_field("Name")], keywords=KEYWORDS), []
        )


class SchemaCompleterTest(unittest.TestCase):
    def completions(self, text, fields=(), objects=()):
        completer = SchemaCompleter(lambda requested: (tuple(fields), tuple(objects)))
        document = Document(text, len(text))
        return list(
            completer.get_completions(document, CompleteEvent(text_inserted=True))
        )

    def test_the_word_before_the_cursor_is_replaced(self):
        found = self.completions("SELECT Nam", fields=[make_field("Name")])

        self.assertEqual([item.text for item in found], ["Name"])
        self.assertEqual(found[0].start_position, -3)

    def test_the_matched_characters_are_marked(self):
        found = self.completions("SELECT Nam", fields=[make_field("Name")])

        self.assertEqual("".join(text for _style, text in found[0].display), "Name")
        marked = "".join(text for style, text in found[0].display if style)
        self.assertEqual(marked, "Nam")

    def test_the_meta_says_what_the_name_is(self):
        field = self.completions("Nam", fields=[make_field("Name", "string")])[0]
        table = self.completions(
            "Acco", objects=[make_object("Account", "Account")]
        )[0]
        keyword = self.completions("sel")[0]

        self.assertEqual(field.display_meta_text, "string")
        self.assertEqual(table.display_meta_text, "Account")
        self.assertEqual(keyword.display_meta_text, "keyword")

    def test_nothing_is_offered_for_an_empty_word(self):
        self.assertEqual(self.completions("SELECT "), [])

    def test_nothing_is_offered_inside_a_quoted_string(self):
        self.assertEqual(self.completions("WHERE Name = 'Nam"), [])

    def test_the_source_is_told_whether_the_list_was_asked_for(self):
        seen = []

        def source(requested):
            seen.append(requested)
            return (), ()

        completer = SchemaCompleter(source)
        document = Document("SELECT Nam", 10)
        list(completer.get_completions(document, CompleteEvent(text_inserted=True)))
        list(
            completer.get_completions(document, CompleteEvent(completion_requested=True))
        )

        self.assertEqual(seen, [False, True])
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python -m unittest tests.test_complete`
Expected: ERROR — `ModuleNotFoundError: No module named 'soqlrunner.complete'`. The module does not exist yet, so every test in the file cannot even be collected.

- [ ] **Step 3: Write the implementation**

Create `soqlrunner/complete.py`:

```python
"""The names the SOQL editor offers while a query is typed.

Three kinds of name are offered: the fields of the table the query names, the
tables of the login, and the SOQL keywords. What is typed picks them with the
fuzzy match the filter boxes use, so the best name comes first and a name can
be found by the letters inside it.

Nothing here fetches anything. The names come from whatever the caller already
has, which for the editor is the cache.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass

from prompt_toolkit.completion import Completer, CompleteEvent, Completion
from prompt_toolkit.document import Document
from prompt_toolkit.formatted_text import StyleAndTextTuples

from .fuzzy import fuzzy_match
from .objects import Object
from .schema import Field

# The keywords of a SOQL query, each written the way it goes into the query.
KEYWORDS: tuple[str, ...] = (
    "SELECT",
    "FROM",
    "WHERE",
    "GROUP BY",
    "HAVING",
    "ORDER BY",
    "LIMIT",
    "OFFSET",
    "ALL ROWS",
    "AND",
    "OR",
    "NOT",
    "IN",
    "LIKE",
    "INCLUDES",
    "EXCLUDES",
    "NULL",
    "TRUE",
    "FALSE",
    "ASC",
    "DESC",
    "NULLS FIRST",
    "NULLS LAST",
    "WITH",
    "TYPEOF",
    "END",
    "USING SCOPE",
)

# The style that picks out the characters that matched, the way a list row
# does. The editor's own colour, beside the colours of the other boxes.
MATCH_STYLE = "class:match.editor"

_WORD = re.compile(r"[A-Za-z_][A-Za-z0-9_]*\Z")
# A quote that is not written as \' opens or closes a string.
_QUOTE = re.compile(r"(?<!\\)'")


@dataclass(frozen=True)
class Candidate:
    """One name that can be offered for the word being typed."""

    text: str
    kind: str
    meta: str
    positions: tuple[int, ...]


def word_before(text_before_cursor: str) -> str:
    """The word being typed, or "" when there is none to complete.

    A word inside a quoted string is not one: a string literal takes text
    rather than names, and SOQL writes a quote inside a string as \\'.
    """
    if len(_QUOTE.findall(text_before_cursor)) % 2:
        return ""
    match = _WORD.search(text_before_cursor)
    return match.group(0) if match is not None else ""


def candidates(
    word: str,
    fields: Iterable[Field] = (),
    objects: Iterable[Object] = (),
    keywords: Sequence[str] = KEYWORDS,
) -> list[Candidate]:
    """The names that match the word, best first.

    Names that score the same keep the order they were found in: fields, then
    tables, then keywords.
    """
    if not word:
        return []
    found: list[tuple[int, Candidate]] = []
    for field in fields:
        match = fuzzy_match(word, field.api_name)
        if match is not None:
            found.append(
                (
                    match.score,
                    Candidate(field.api_name, "field", field.type, match.positions),
                )
            )
    for item in objects:
        match = fuzzy_match(word, item.api_name)
        if match is not None:
            found.append(
                (
                    match.score,
                    Candidate(item.api_name, "table", item.label, match.positions),
                )
            )
    for keyword in keywords:
        match = fuzzy_match(word, keyword)
        if match is not None:
            found.append(
                (match.score, Candidate(keyword, "keyword", "keyword", match.positions))
            )
    found.sort(key=lambda pair: -pair[0])
    return [candidate for _score, candidate in found]


def marked(candidate: Candidate) -> StyleAndTextTuples:
    """The name as the list draws it, with the characters that matched picked out."""
    hit = set(candidate.positions)
    return [
        (MATCH_STYLE if index in hit else "", char)
        for index, char in enumerate(candidate.text)
    ]


class SchemaCompleter(Completer):
    """Offer the names a source finds for the query as it is now.

    The source is asked for the fields and the objects to offer, and is told
    whether the user asked for the list or typed a character, so that it can
    keep the list shut for a word that has just been completed.
    """

    def __init__(
        self, source: Callable[[bool], tuple[Sequence[Field], Sequence[Object]]]
    ) -> None:
        self._source = source

    def get_completions(
        self, document: Document, complete_event: CompleteEvent
    ) -> Iterable[Completion]:
        word = word_before(document.text_before_cursor)
        if not word:
            return
        fields, objects = self._source(complete_event.completion_requested)
        for candidate in candidates(word, fields, objects):
            yield Completion(
                candidate.text,
                start_position=-len(word),
                display=marked(candidate),
                display_meta=candidate.meta,
            )
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python -m unittest tests.test_complete`
Expected: PASS, 22 tests.

- [ ] **Step 5: Commit**

```bash
git add soqlrunner/complete.py tests/test_complete.py
git -c user.name='Scott Yates' -c user.email='ScottYates@users.noreply.github.com' commit -m "feat: rank the cached field, table and keyword names"
```

---

### Task 2: the editor offers the list

**Files:**
- Modify: `soqlrunner/tui.py`
  - the imports (`soqlrunner/tui.py:12`, `:21`, `:29`)
  - `STYLE` (`soqlrunner/tui.py:104`)
  - the state just after `self._preview` (`soqlrunner/tui.py:721`)
  - the editor (`soqlrunner/tui.py:823`)
  - `_on_editor_changed` (`soqlrunner/tui.py:1805`)
  - the `Application` call (`soqlrunner/tui.py:1042`)
- Test: `tests/test_tui.py` — a new class `EditorCompletionTest` at the end of the file

**Interfaces:**
- Consumes: `SchemaCompleter`, `Field`, `Object`, `table_name`, `self._cache`, `self._login`, `self.editor`.
- Produces: `Tui._completion_sources(requested: bool) -> tuple[Sequence[Field], Sequence[Object]]`, `Tui._completion_held: str`, and the editor buffer's `complete_state` holding `Completion` objects.

- [ ] **Step 1: Write the failing tests**

Add this class at the end of `tests/test_tui.py`:

```python
class EditorCompletionTest(TuiTestCase):
    """The names the editor offers while a query is typed."""

    def cached_settings(self, fields=True, objects=True):
        settings = make_settings(self.tmp, schema=True, objects=True)
        cache = ResultCache(default_cache_path(settings.config_path))
        if fields:
            cache.put_fields("ABC-DEV-UAT", "Account", SCHEMA_ROWS)
        if objects:
            cache.put_objects("ABC-DEV-UAT", OBJECTS_ROWS)
        cache.save()
        return settings

    def offered(self, tui):
        """The names in the list, or none when it is closed."""
        state = tui.editor.buffer.complete_state
        return [] if state is None else [item.text for item in state.completions]

    async def test_a_field_name_is_offered(self):
        settings = self.cached_settings()

        tui = await self.drive(
            [ENTER, "SELECT Id FROM Account WHERE Nam"], settings=settings
        )

        self.assertIn("Name", self.offered(tui))

    async def test_a_table_name_is_offered(self):
        settings = self.cached_settings()

        tui = await self.drive([ENTER, "SELECT Id FROM Acco"], settings=settings)

        self.assertIn("Account", self.offered(tui))

    async def test_a_keyword_is_offered_with_nothing_cached(self):
        settings = make_settings(self.tmp)

        tui = await self.drive([ENTER, "sel"], settings=settings)

        self.assertIn("SELECT", self.offered(tui))

    async def test_no_field_is_offered_when_the_schema_is_not_cached(self):
        settings = self.cached_settings(fields=False)

        tui = await self.drive(
            [ENTER, "SELECT Id FROM Account WHERE Nam"], settings=settings
        )

        self.assertNotIn("Name", self.offered(tui))

    async def test_typing_starts_no_tool(self):
        settings = self.cached_settings()

        await self.drive(
            [ENTER, "SELECT Id FROM Account WHERE Nam"], settings=settings
        )

        self.assertEqual(self.runners, [])

    async def test_an_empty_word_offers_nothing(self):
        settings = self.cached_settings()

        tui = await self.drive([ENTER, "SELECT "], settings=settings)

        self.assertEqual(self.offered(tui), [])

    async def test_a_word_inside_a_quoted_string_offers_nothing(self):
        settings = self.cached_settings()

        tui = await self.drive(
            [ENTER, "SELECT Id FROM Account WHERE Name = 'Nam"], settings=settings
        )

        self.assertEqual(self.offered(tui), [])

    async def test_only_the_editor_completes(self):
        settings = self.cached_settings()

        tui = await self.drive(["ABC"], settings=settings)

        self.assertIsNone(tui.login_filter.buffer.complete_state)
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python -m unittest tests.test_tui.EditorCompletionTest`
Expected: FAIL — three of the eight. The editor has no completer, so `test_a_field_name_is_offered`, `test_a_table_name_is_offered` and `test_a_keyword_is_offered_with_nothing_cached` find nothing in the list. The other five pass already, because no completer means no list, no tool and no list in the filters: they are the guards that the change keeps them true.

- [ ] **Step 3: Write the implementation**

In `soqlrunner/tui.py`, make these edits.

1. The imports:

```python
from collections.abc import Callable, Sequence
```

```python
from prompt_toolkit.layout.containers import ConditionalContainer, Float, FloatContainer, VSplit
from prompt_toolkit.layout.menus import CompletionsMenu
```

```python
from .complete import SchemaCompleter
```

2. In `STYLE`, directly after `"match.history": "ansimagenta bold",`:

```python
        "match.editor": "ansigreen bold",
        "completion-menu": "bg:#1c1c1c #d0d0d0",
        "completion-menu.completion.current": "bg:#005f87 #ffffff",
        "completion-menu.meta.completion": "bg:#1c1c1c #808080",
        "completion-menu.meta.completion.current": "bg:#005f87 #d0d0d0",
```

3. The state, directly after the line `self._preview: str | None = None`:

```python
        # The text an accepted name left behind. The list stays shut for it
        # until the next keystroke changes it.
        self._completion_held = ""
```

4. The editor:

```python
        self.editor = TextArea(
            multiline=True,
            wrap_lines=True,
            height=Dimension(min=3, weight=6),
            completer=SchemaCompleter(self._completion_sources),
        )
```

5. The source, directly after `_on_editor_changed`:

```python
    def _completion_sources(
        self, requested: bool
    ) -> tuple[Sequence[Field], Sequence[Object]]:
        """The cached fields of the query's table and the cached objects of the login.

        Nothing is fetched here: an entry that is not in the cache, or is older
        than a day, offers nothing, and so does a query with no table in it.
        `requested` is True when the user asked for the list with Tab; typing
        does not open it again for the text an accepted name left behind.
        """
        if not requested and self.editor.text == self._completion_held:
            return (), ()
        if self._login is None:
            return (), ()
        table = table_name(self.editor.text)
        fields = () if table is None else (self._cache.fields(self._login, table) or ())
        objects = self._cache.objects(self._login) or ()
        return fields, objects
```

6. The menu, in the `Application` call: `root` stays the `HSplit`, and the layout is wrapped:

```python
        self.app = Application(
            layout=Layout(
                FloatContainer(
                    root,
                    floats=[
                        Float(
                            xcursor=True,
                            ycursor=True,
                            content=CompletionsMenu(max_height=8, scroll_offset=1),
                        )
                    ],
                ),
                focused_element=self.login_filter,
            ),
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python -m unittest tests.test_tui.EditorCompletionTest`
Expected: PASS, 8 tests.

- [ ] **Step 5: Commit**

```bash
git add soqlrunner/tui.py tests/test_tui.py
git -c user.name='Scott Yates' -c user.email='ScottYates@users.noreply.github.com' commit -m "feat: offer the cached names in the SOQL editor"
```

---

### Task 3: the keys of the list

**Files:**
- Modify: `soqlrunner/tui.py`
  - the conditions at the top of `_build_key_bindings` (`soqlrunner/tui.py:3190`)
  - the editor's Esc binding (`soqlrunner/tui.py:3250`)
  - the editor's Up and Down bindings (`soqlrunner/tui.py:3731`)
- Test: `tests/test_tui.py` — twelve tests added to `EditorCompletionTest`, and `TAB = "\t"` beside the other key constants

**Interfaces:**
- Consumes: `self.editor.buffer.complete_state`, `Buffer.complete_next()`, `Buffer.complete_previous()`, `Buffer.apply_completion()`, `Buffer.start_completion()`, `self._completion_held`.
- Produces: `Tui._take_completion() -> None`, and the two conditions `menu_open` and `menu_marked` inside `_build_key_bindings`.

- [ ] **Step 1: Write the failing tests**

Add the constant beside the other keys in `tests/test_tui.py`:

```python
TAB = "\t"
```

Add these tests to `EditorCompletionTest`, after `offered`:

```python
    def marked(self, tui):
        """Where the mark sits in the list, or None when nothing is marked."""
        state = tui.editor.buffer.complete_state
        return None if state is None else state.complete_index

    async def test_down_marks_the_first_name(self):
        settings = self.cached_settings()

        tui = await self.drive(
            [ENTER, "SELECT Id FROM Account WHERE Nam", DOWN], settings=settings
        )

        self.assertEqual(tui.editor.text, "SELECT Id FROM Account WHERE Name")
        self.assertEqual(self.marked(tui), 0)

    async def test_up_marks_the_last_name(self):
        settings = self.cached_settings()

        tui = await self.drive(
            [ENTER, "SELECT Id FROM Account WHERE c", UP], settings=settings
        )

        self.assertGreater(len(self.offered(tui)), 1)
        self.assertEqual(self.marked(tui), len(self.offered(tui)) - 1)

    async def test_enter_takes_the_marked_name(self):
        settings = self.cached_settings()

        tui = await self.drive(
            [ENTER, "SELECT Id FROM Account WHERE Nam", DOWN, ENTER],
            settings=settings,
        )

        self.assertEqual(tui.editor.text, "SELECT Id FROM Account WHERE Name")
        self.assertIsNone(tui.editor.buffer.complete_state)

    async def test_tab_takes_the_marked_name(self):
        settings = self.cached_settings()

        first = await self.drive(
            [ENTER, "SELECT Id FROM Account WHERE c"], settings=settings
        )
        name = self.offered(first)[0]
        tui = await self.drive(
            [ENTER, "SELECT Id FROM Account WHERE c", DOWN, TAB], settings=settings
        )

        self.assertEqual(tui.editor.text, f"SELECT Id FROM Account WHERE {name}")
        self.assertIsNone(tui.editor.buffer.complete_state)

    async def test_tab_marks_the_first_name_when_none_is_marked(self):
        settings = self.cached_settings()

        tui = await self.drive(
            [ENTER, "SELECT Id FROM Account WHERE Nam", TAB], settings=settings
        )

        self.assertEqual(self.marked(tui), 0)

    async def test_tab_opens_the_list_when_it_is_closed(self):
        settings = self.cached_settings()

        tui = await self.drive(
            [ENTER, "SELECT Id FROM Account WHERE Nam", LEFT, TAB],
            settings=settings,
        )

        self.assertEqual(self.marked(tui), 0)

    async def test_the_list_stays_shut_after_a_name_is_taken(self):
        settings = self.cached_settings()

        tui = await self.drive(
            [ENTER, "SELECT Id FROM Acco", DOWN, ENTER], settings=settings
        )

        self.assertEqual(tui.editor.text, "SELECT Id FROM Account")
        self.assertIsNone(tui.editor.buffer.complete_state)

    async def test_the_next_keystroke_brings_the_list_back(self):
        settings = self.cached_settings()

        tui = await self.drive(
            [ENTER, "SELECT Id FROM Acco", DOWN, ENTER, " Re"], settings=settings
        )

        self.assertIn("Region__c", self.offered(tui))

    async def test_esc_closes_the_list_and_keeps_the_editor(self):
        settings = self.cached_settings()

        tui = await self.drive(
            [ENTER, "SELECT Id FROM Account WHERE Nam", ESCAPE], settings=settings
        )

        self.assertIsNone(tui.editor.buffer.complete_state)
        self.assertTrue(tui.app.layout.has_focus(tui.editor))

    async def test_esc_leaves_the_editor_when_no_list_is_open(self):
        settings = self.cached_settings()

        tui = await self.drive([ENTER, "SELECT ", ESCAPE], settings=settings)

        self.assertTrue(tui.app.layout.has_focus(tui.login_filter))

    async def test_enter_with_nothing_marked_makes_a_new_line(self):
        settings = self.cached_settings()

        tui = await self.drive(
            [ENTER, "SELECT Id FROM Account WHERE Nam", ENTER], settings=settings
        )

        self.assertEqual(tui.editor.text, "SELECT Id FROM Account WHERE Nam\n")

    async def test_up_moves_a_line_when_no_list_is_open(self):
        settings = make_settings(self.tmp)

        tui = await self.drive([ENTER, "zzz", ENTER, "zzz", UP], settings=settings)

        self.assertEqual(tui.editor.text, "zzz\nzzz")
        self.assertEqual(tui.editor.buffer.cursor_position, 3)
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python -m unittest tests.test_tui.EditorCompletionTest`
Expected: FAIL — eight of the twenty. The list opens after Task 2, but no key walks it: `test_down_marks_the_first_name`, `test_up_marks_the_last_name`, `test_enter_takes_the_marked_name`, `test_tab_takes_the_marked_name`, `test_tab_opens_the_list_when_it_is_closed`, `test_the_list_stays_shut_after_a_name_is_taken`, `test_the_next_keystroke_brings_the_list_back` and `test_esc_closes_the_list_and_keeps_the_editor` fail. Four of the twelve new ones pass already and are guards: `test_tab_marks_the_first_name_when_none_is_marked` (prompt_toolkit's own Tab marks the first name too), `test_esc_leaves_the_editor_when_no_list_is_open`, `test_enter_with_nothing_marked_makes_a_new_line` and `test_up_moves_a_line_when_no_list_is_open`.

- [ ] **Step 3: Write the implementation**

In `soqlrunner/tui.py`, make these edits.

1. In `_build_key_bindings`, directly after the line `editor = Condition(lambda: self.app.layout.has_focus(self.editor))`:

```python
        # The completion list of the editor. While the editor holds a list with
        # names in it, Up and Down walk the list instead of moving a line, Tab
        # and Enter take the marked name, and Esc closes the list instead of
        # leaving the editor.
        menu_open = Condition(
            lambda: bool(
                self.editor.buffer.complete_state
                and self.editor.buffer.complete_state.completions
            )
        )
        menu_marked = Condition(
            lambda: self.editor.buffer.complete_state is not None
            and self.editor.buffer.complete_state.complete_index is not None
        )
```

2. The editor's Esc binding keeps its handler and gains the condition:

```python
        @bindings.add("escape", filter=main & editor & ~menu_open)
        def _escape_editor(event):
```

3. The editor's Up and Down bindings keep their handlers and gain the condition:

```python
        @bindings.add("up", filter=main & editor & ~menu_open)
        def _editor_up(event):
            move_wrapped_line(self.editor.buffer, self.editor.window, -1)

        @bindings.add("down", filter=main & editor & ~menu_open)
        def _editor_down(event):
            move_wrapped_line(self.editor.buffer, self.editor.window, 1)
```

4. Directly after those two bindings, add the bindings of the list:

```python
        @bindings.add("up", filter=main & editor & menu_open)
        def _menu_up(event):
            self.editor.buffer.complete_previous()

        @bindings.add("down", filter=main & editor & menu_open)
        def _menu_down(event):
            self.editor.buffer.complete_next()

        @bindings.add("c-i", filter=main & editor)
        def _menu_tab(event):
            buffer = self.editor.buffer
            state = buffer.complete_state
            if state is not None and state.complete_index is not None:
                self._take_completion()
            elif state is not None and state.completions:
                buffer.complete_next()
            else:
                buffer.start_completion(select_first=True)

        @bindings.add("enter", filter=main & editor & menu_marked)
        def _menu_enter(event):
            self._take_completion()

        @bindings.add("escape", filter=main & editor & menu_open)
        def _menu_escape(event):
            self.editor.buffer.complete_state = None
```

5. Directly after `_completion_sources`:

```python
    def _take_completion(self) -> None:
        """Put the marked name into the query and close the list."""
        buffer = self.editor.buffer
        state = buffer.complete_state
        if state is None or state.complete_index is None:
            return
        buffer.apply_completion(state.completions[state.complete_index])
        self._completion_held = buffer.text
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `python -m unittest tests.test_tui.EditorCompletionTest`
Expected: PASS, 20 tests.

- [ ] **Step 5: Run the whole of `tests.test_tui`**

The new bindings take keys the editor already had, so every other test that types in the editor has to be checked. Run in the background (about 480 seconds):

```bash
python -m unittest tests.test_tui
```

Expected: OK. A test that presses Up, Down, Enter or Esc in the editor after typing a word that now matches a name would fail here; if one does, read what it expects and make the new bindings leave that case alone rather than weakening the new tests.

- [ ] **Step 6: Commit**

```bash
git add soqlrunner/tui.py tests/test_tui.py
git -c user.name='Scott Yates' -c user.email='ScottYates@users.noreply.github.com' commit -m "feat: walk and take names from the completion list"
```

---

### Task 4: the README, the whole suite, then push

**Files:**
- Modify: `README.md` — three rows of the "Using it" key table and one new section

**Interfaces:**
- Consumes: the commits from Tasks 1 to 3.
- Produces: `origin/main` at the same commit as `HEAD`.

- [ ] **Step 1: Change the key rows**

In the key table of "Using it", replace

```markdown
| Up / Down | editor | moves by display line, so a long line that wraps moves too |
```

with

```markdown
| Up / Down | editor | moves through the completion list while it is open; otherwise by display line, so a long line that wraps moves too |
```

replace

```markdown
| Enter | editor | new line |
```

with

```markdown
| Enter | editor | new line, or takes the name marked in the completion list |
| Tab | editor | opens the completion list, marks the first name and takes the marked one |
```

and replace

```markdown
| Esc | history or editor | moves up one box; with no saved queries the editor goes straight back to the login box; at the top it clears the filter |
```

with

```markdown
| Esc | history or editor | closes the completion list in the editor; otherwise moves up one box; with no saved queries the editor goes straight back to the login box; at the top it clears the filter |
```

- [ ] **Step 2: Add the section**

Directly before the line `## Sending the table to SQL Server`, add:

```markdown
## Completing names in the query

While you type in the SOQL box, a list drops down under the cursor. It offers
the field names of the table the query names, the table names of the login and
the SOQL keywords. What you type picks them the way a filter does, so `bpc`
finds `BillingPostalCode` and the best match comes first. Each row shows what
the name is: the type of a field, the label of a table, or `keyword`.

The list only uses what the cache already holds, the entries F7 and F8 keep for
a day. Nothing is fetched while you type, so a table whose schema has never
been fetched offers no fields, and a query with no `FROM` in it yet offers
keywords and table names only. A word inside a quoted string offers nothing.

The list stays shut for the text a name you took leaves behind, and opens
again with the next keystroke or with Tab.
```

- [ ] **Step 3: Run the whole suite**

Run in the background (about 500 seconds): `python -m unittest discover -s tests -t .`
Expected: OK, with 1256 tests and 8 skips (1214 today plus 22 in `tests/test_complete.py`, 8 from Task 2 and 12 from Task 3), and no failures or errors.

- [ ] **Step 4: Check the line endings of what changed**

```bash
python -c "import pathlib,sys; bad=[str(p) for p in map(pathlib.Path, sys.argv[1:]) if b'\r' in p.read_bytes()]; print('CR byte in:', bad); sys.exit(1 if bad else 0)" soqlrunner/complete.py soqlrunner/tui.py tests/test_complete.py tests/test_tui.py README.md
```

Expected: `CR byte in: []` and exit code 0.

- [ ] **Step 5: Commit and push**

```bash
git add README.md
git -c user.name='Scott Yates' -c user.email='ScottYates@users.noreply.github.com' commit -m "docs: describe the completion list in the query editor"
git fetch -q origin
git -c http.https://github.com/.extraheader="AUTHORIZATION: basic $(printf 'x-access-token:%s' \"$GITHUB_TOKEN\" | base64 -w0)" push -q origin main
git rev-list --left-right --count origin/main...HEAD
```

Expected: `0\t0`.

## Notes from the build

- The tests type the word at the end of a query that already names its table, `SELECT Id FROM Account WHERE Nam`. The first draft moved the cursor to the start of the line and typed there, which ran the word into `SELECT` and left the query with no table in it, so no fields could be looked up. The feature was right; the test text was not.
- The `prompt_toolkit.layout.containers` import is written over several lines: `Float` and `FloatContainer` made the one-line form long.
