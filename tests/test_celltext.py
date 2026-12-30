"""Tests for marking and wrapping the value a cell dialog shows."""

import unicodedata
import unittest

from soqlrunner import celltext
from soqlrunner.celltext import (
    CURSOR,
    NON_ASCII,
    SPACE,
    describe_char,
    line_spans,
    marked_line,
    wrap_value,
)


class WrapValueTest(unittest.TestCase):
    def test_a_short_value_stays_on_one_line(self):
        self.assertEqual(wrap_value("alpha beta", 20), ["alpha beta"])

    def test_every_character_is_kept(self):
        text = "  two  spaces  and a long run of words that has to wrap  "

        lines = wrap_value(text, 7)

        self.assertEqual("".join(lines), text)

    def test_leading_spaces_are_kept(self):
        self.assertEqual(wrap_value("  Account", 20), ["  Account"])

    def test_a_line_breaks_after_a_space(self):
        self.assertEqual(wrap_value("alpha beta gamma", 10), ["alpha ", "beta gamma"])

    def test_a_long_word_is_broken_at_the_width(self):
        self.assertEqual(wrap_value("abcdefghij", 4), ["abcd", "efgh", "ij"])

    def test_a_line_break_in_the_value_starts_a_new_line(self):
        self.assertEqual(wrap_value("one\ntwo", 10), ["one", "two"])

    def test_an_empty_value_is_one_empty_line(self):
        self.assertEqual(wrap_value("", 10), [""])

    def test_a_width_below_one_becomes_one(self):
        self.assertEqual(wrap_value("ab", 0), ["a", "b"])


class MarkedLineTest(unittest.TestCase):
    def test_a_plain_line_is_one_fragment(self):
        self.assertEqual(marked_line("abc"), [("", "abc")])

    def test_a_space_is_marked(self):
        self.assertEqual(marked_line("a b"), [("", "a"), (SPACE, " "), ("", "b")])

    def test_a_tab_is_marked_like_a_space(self):
        self.assertEqual(marked_line("a\tb"), [("", "a"), (SPACE, "\t"), ("", "b")])

    def test_a_non_ascii_character_is_marked(self):
        self.assertEqual(marked_line("café"), [("", "caf"), (NON_ASCII, "é")])

    def test_a_run_of_one_kind_is_one_fragment(self):
        self.assertEqual(marked_line("a   b"), [("", "a"), (SPACE, "   "), ("", "b")])

    def test_an_empty_line_has_no_fragments(self):
        self.assertEqual(marked_line(""), [])


class DescribeCharTest(unittest.TestCase):
    def test_a_letter_with_a_glyph_is_shown(self):
        self.assertEqual(
            describe_char("a"), "a  U+0061  97  ASCII  LATIN SMALL LETTER A"
        )

    def test_a_non_ascii_letter_is_shown(self):
        self.assertEqual(
            describe_char("é"),
            "é  U+00E9  233  non-ASCII  LATIN SMALL LETTER E WITH ACUTE",
        )

    def test_a_space_has_no_glyph(self):
        self.assertEqual(describe_char(" "), "U+0020  32  ASCII  SPACE")

    def test_a_tab_has_no_glyph(self):
        self.assertEqual(
            describe_char("\t"), "U+0009  9  ASCII  CHARACTER TABULATION"
        )

    def test_a_character_with_no_name_ends_at_the_code_point(self):
        self.assertEqual(describe_char("\u0378"), "U+0378  888  non-ASCII")


class LineSpansTest(unittest.TestCase):
    def test_the_spans_follow_the_wrapped_lines(self):
        self.assertEqual(line_spans("abcdefghij", 4), [(0, 4), (4, 8), (8, 10)])

    def test_a_line_break_is_in_no_span(self):
        self.assertEqual(line_spans("ab\ncd", 10), [(0, 2), (3, 5)])

    def test_an_empty_line_has_an_empty_span(self):
        self.assertEqual(line_spans("a\n\nb", 10), [(0, 1), (2, 2), (3, 4)])


class MarkedLineCursorTest(unittest.TestCase):
    def test_no_cursor_marks_nothing_extra(self):
        self.assertEqual(marked_line("café"), [("", "caf"), (NON_ASCII, "é")])

    def test_a_plain_character_under_the_cursor(self):
        self.assertEqual(marked_line("ab", 1), [("", "a"), (CURSOR, "b")])

    def test_a_marked_character_under_the_cursor_keeps_its_mark(self):
        self.assertEqual(
            marked_line("café", 3),
            [("", "caf"), (NON_ASCII + " " + CURSOR, "é")],
        )

    def test_a_cursor_past_the_line_is_left_out(self):
        self.assertEqual(marked_line("ab", 5), [("", "ab")])


class ControlNamesTest(unittest.TestCase):
    def test_a_control_character_is_named_by_its_alias(self):
        self.assertEqual(describe_char("\x85"), "U+0085  133  non-ASCII  NEXT LINE")

    def test_every_name_is_the_one_unicode_gives_the_character(self):
        for char, name in celltext._CONTROL_NAMES.items():
            with self.subTest(name=name):
                self.assertEqual(unicodedata.lookup(name), char)


if __name__ == "__main__":
    unittest.main()
