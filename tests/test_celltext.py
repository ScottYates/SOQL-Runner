"""Tests for marking and wrapping the value a cell dialog shows."""

import unittest

from soqlrunner.celltext import NON_ASCII, SPACE, marked_line, wrap_value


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


if __name__ == "__main__":
    unittest.main()
