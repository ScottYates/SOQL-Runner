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

class AskedForListTest(unittest.TestCase):
    """A list asked for with no word typed offers every name there is."""

    def asked_for(self, text, fields=(), objects=()):
        completer = SchemaCompleter(lambda requested: (tuple(fields), tuple(objects)))
        document = Document(text, len(text))
        return list(
            completer.get_completions(document, CompleteEvent(completion_requested=True))
        )

    def test_every_name_is_offered_when_no_word_is_typed(self):
        found = self.asked_for(
            "SELECT Id FROM ",
            fields=[make_field("Name")],
            objects=[make_object("Account")],
        )

        self.assertEqual([item.text for item in found], ["Name", "Account", *KEYWORDS])

    def test_nothing_is_replaced(self):
        found = self.asked_for("SELECT Id FROM ", objects=[make_object("Account")])

        self.assertTrue(all(item.start_position == 0 for item in found))

    def test_the_source_is_told_the_list_was_asked_for(self):
        seen = []

        def source(requested):
            seen.append(requested)
            return (), ()

        completer = SchemaCompleter(source)
        document = Document("SELECT Id FROM ", len("SELECT Id FROM "))
        list(completer.get_completions(document, CompleteEvent(completion_requested=True)))

        self.assertEqual(seen, [True])

    def test_nothing_is_offered_inside_a_quoted_string(self):
        self.assertEqual(self.asked_for("WHERE Name = 'Nam"), [])
