"""Tests for the colours of the SOQL box."""

import unittest

from prompt_toolkit.document import Document

from soqlrunner.complete import KEYWORDS
from soqlrunner.highlight import (
    KEYWORD_STYLE,
    KEYWORD_WORDS,
    NUMBER_STYLE,
    STRING_STYLE,
    SoqlLexer,
    tokens,
)


class TokensTest(unittest.TestCase):
    """The pieces a query is split into."""

    def test_a_keyword_is_one_coloured_piece(self):
        self.assertEqual(tokens("SELECT"), [(KEYWORD_STYLE, "SELECT")])

    def test_a_keyword_is_coloured_in_any_case(self):
        self.assertEqual(tokens("select"), [(KEYWORD_STYLE, "select")])

    def test_both_words_of_a_two_word_keyword_are_coloured(self):
        self.assertEqual(
            tokens("GROUP BY"),
            [(KEYWORD_STYLE, "GROUP"), ("", " "), (KEYWORD_STYLE, "BY")],
        )

    def test_every_word_of_every_keyword_is_coloured(self):
        for word in KEYWORD_WORDS:
            with self.subTest(word=word):
                self.assertEqual(tokens(word), [(KEYWORD_STYLE, word)])

    def test_every_word_of_every_keyword_is_a_keyword_word(self):
        for entry in KEYWORDS:
            for word in entry.split():
                with self.subTest(word=word):
                    self.assertIn(word, KEYWORD_WORDS)

    def test_a_name_is_left_as_it_is(self):
        self.assertEqual(tokens("Id"), [("", "Id")])

    def test_a_string_is_one_piece(self):
        self.assertEqual(tokens("'hello'"), [(STRING_STYLE, "'hello'")])

    def test_a_keyword_inside_a_string_stays_a_string(self):
        self.assertEqual(tokens("'select 1'"), [(STRING_STYLE, "'select 1'")])

    def test_a_quoted_quote_does_not_end_a_string(self):
        self.assertEqual(tokens(r"'it\'s'"), [(STRING_STYLE, r"'it\'s'")])

    def test_a_string_that_is_never_closed_runs_to_the_end(self):
        self.assertEqual(tokens("'abc"), [(STRING_STYLE, "'abc")])

    def test_a_string_may_run_over_two_lines(self):
        self.assertEqual(tokens("'a\nb'"), [(STRING_STYLE, "'a\nb'")])

    def test_a_whole_number_is_one_piece(self):
        self.assertEqual(tokens("10"), [(NUMBER_STYLE, "10")])

    def test_a_decimal_is_one_piece(self):
        self.assertEqual(tokens("1.5"), [(NUMBER_STYLE, "1.5")])

    def test_a_date_is_one_piece(self):
        self.assertEqual(tokens("2026-01-01"), [(NUMBER_STYLE, "2026-01-01")])

    def test_digits_inside_a_name_are_not_a_number(self):
        self.assertEqual(tokens("Amount1__c"), [("", "Amount1__c")])

    def test_a_query_keeps_every_character(self):
        query = (
            "SELECT Id, Name FROM Account WHERE Name = 'a b' "
            "AND Amount > 1.5 LIMIT 10"
        )

        self.assertEqual("".join(text for _style, text in tokens(query)), query)


class SoqlLexerTest(unittest.TestCase):
    """The lines the box asks the lexer for."""

    def line(self, text, lineno):
        return SoqlLexer().lex_document(Document(text))(lineno)

    def test_the_first_line_comes_back_in_pieces(self):
        self.assertEqual(
            self.line("SELECT Id\nFROM Account", 0),
            [(KEYWORD_STYLE, "SELECT"), ("", " Id")],
        )

    def test_a_later_line_comes_back_in_pieces(self):
        self.assertEqual(
            self.line("SELECT Id\nFROM Account", 1),
            [(KEYWORD_STYLE, "FROM"), ("", " Account")],
        )

    def test_a_line_past_the_end_is_empty(self):
        self.assertEqual(self.line("SELECT", 5), [])

    def test_an_empty_query_has_an_empty_first_line(self):
        self.assertEqual(self.line("", 0), [])

    def test_a_string_that_runs_over_two_lines_is_split(self):
        self.assertEqual(self.line("'a\nb'", 0), [(STRING_STYLE, "'a")])
        self.assertEqual(self.line("'a\nb'", 1), [(STRING_STYLE, "b'")])

    def test_the_pieces_of_a_line_cover_the_line(self):
        text = "SELECT Id FROM Account WHERE Name = 'x' LIMIT 1"

        pieces = self.line(text, 0)

        self.assertEqual("".join(piece for _style, piece in pieces), text)
