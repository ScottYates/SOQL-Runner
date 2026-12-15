"""Tests for the search rules behind the output window."""

import re
import unittest

from soqlrunner import output


class FindMatchesTest(unittest.TestCase):
    def test_finds_a_substring(self):
        lines = ["alpha beta", "gamma", "beta gamma"]

        matches = output.find_matches(lines, "beta")

        self.assertEqual(
            [(m.line_index, m.start, m.end) for m in matches],
            [(0, 6, 10), (2, 0, 4)],
        )

    def test_is_case_insensitive_by_default(self):
        matches = output.find_matches(["Beta"], "beta")

        self.assertEqual(len(matches), 1)

    def test_match_case_is_honoured(self):
        matches = output.find_matches(["Beta"], "beta", match_case=True)

        self.assertEqual(matches, [])

    def test_regex_mode_finds_each_hit(self):
        matches = output.find_matches(["id=42", "id=7"], r"id=\d+", use_regex=True)

        self.assertEqual([(m.line_index, m.start) for m in matches], [(0, 0), (1, 0)])

    def test_regex_mode_is_case_insensitive_by_default(self):
        matches = output.find_matches(["ID=42"], "id=\\d+", use_regex=True)

        self.assertEqual(len(matches), 1)

    def test_an_invalid_pattern_raises(self):
        with self.assertRaises(re.error):
            output.find_matches(["x"], "[", use_regex=True)

    def test_an_empty_needle_finds_nothing(self):
        self.assertEqual(output.find_matches(["x"], ""), [])

    def test_matches_do_not_overlap(self):
        matches = output.find_matches(["aaa"], "aa")

        self.assertEqual(len(matches), 1)

    def test_a_needle_longer_than_the_line_finds_nothing(self):
        self.assertEqual(output.find_matches(["ab"], "abcdef"), [])

    def test_finds_two_hits_on_one_line(self):
        matches = output.find_matches(["aXbXc"], "X", match_case=True)

        self.assertEqual(
            [(m.line_index, m.start, m.end) for m in matches],
            [(0, 1, 2), (0, 3, 4)],
        )

    def test_regex_mode_honours_match_case(self):
        matches = output.find_matches(
            ["ID=42", "id=7"], r"id=\d+", match_case=True, use_regex=True
        )

        self.assertEqual([(m.line_index, m.start) for m in matches], [(1, 0)])

    def test_offsets_stay_on_the_original_line_when_lowercasing_grows_it(self):
        # Lowercasing this character makes the line one character longer, so
        # offsets taken from the lowercased text would point one past the hit.
        matches = output.find_matches(["\u0130x"], "x")

        self.assertEqual([(m.start, m.end) for m in matches], [(1, 2)])
