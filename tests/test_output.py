"""Tests for the captured output and the search that runs over it."""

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


class OutputBufferTest(unittest.TestCase):
    def test_lines_are_kept_in_order(self):
        buffer = output.OutputBuffer()
        buffer.append_lines(["one", "two"])
        buffer.append_lines(["three"])

        self.assertEqual(buffer.lines(), ["one", "two", "three"])

    def test_a_needle_finds_matches(self):
        buffer = output.OutputBuffer()
        buffer.append_lines(["alpha", "beta", "BETA"])

        self.assertIsNone(buffer.set_filter("beta", False, False, False))

        self.assertEqual(
            [(m.line_index, m.start, m.end) for m in buffer.matches()],
            [(1, 0, 4), (2, 0, 4)],
        )

    def test_match_case_and_regex_are_honoured(self):
        buffer = output.OutputBuffer()
        buffer.append_lines(["Beta", "id=42"])

        buffer.set_filter("beta", True, False, False)
        self.assertEqual(buffer.matches(), [])

        buffer.set_filter(r"id=\d+", False, True, False)
        self.assertEqual([m.line_index for m in buffer.matches()], [1])

    def test_next_and_previous_wrap(self):
        buffer = output.OutputBuffer()
        buffer.append_lines(["a", "a", "a"])
        buffer.set_filter("a", False, False, False)

        buffer.next_match()
        self.assertEqual(buffer.current().line_index, 0)
        buffer.next_match()
        self.assertEqual(buffer.current().line_index, 1)
        buffer.previous_match()
        self.assertEqual(buffer.current().line_index, 0)
        buffer.previous_match()
        self.assertEqual(buffer.current().line_index, 2)

    def test_previous_without_a_current_goes_to_the_last(self):
        buffer = output.OutputBuffer()
        buffer.append_lines(["a", "a"])
        buffer.set_filter("a", False, False, False)

        buffer.previous_match()

        self.assertEqual(buffer.current().line_index, 1)

    def test_hide_non_matching_shows_only_matching_lines(self):
        buffer = output.OutputBuffer()
        buffer.append_lines(["alpha", "beta", "gamma"])

        buffer.set_filter("beta", False, False, True)

        self.assertEqual(buffer.visible_lines(), ["beta"])

    def test_without_hiding_every_line_is_visible(self):
        buffer = output.OutputBuffer()
        buffer.append_lines(["alpha", "beta"])

        buffer.set_filter("beta", False, False, False)

        self.assertEqual(buffer.visible_lines(), ["alpha", "beta"])

    def test_visible_row_maps_a_captured_line_to_its_row(self):
        buffer = output.OutputBuffer()
        buffer.append_lines(["alpha", "beta", "gamma"])
        buffer.set_filter("beta", False, False, True)

        self.assertEqual(buffer.visible_row(1), 0)
        self.assertIsNone(buffer.visible_row(0))
        self.assertEqual(buffer.visible_rows(), [(1, "beta")])

    def test_an_invalid_pattern_keeps_the_previous_filter(self):
        buffer = output.OutputBuffer()
        buffer.append_lines(["alpha", "beta"])
        buffer.set_filter("beta", False, False, False)

        error = buffer.set_filter("[", False, True, False)

        self.assertIsNotNone(error)
        self.assertEqual([m.line_index for m in buffer.matches()], [1])
        self.assertEqual(buffer.visible_lines(), ["alpha", "beta"])

    def test_one_line_can_be_read_on_its_own(self):
        buffer = output.OutputBuffer()
        buffer.append_lines(["alpha", "beta"])

        self.assertEqual(buffer.line(1), "beta")
        self.assertEqual(buffer.line_count(), 2)


class SearchReuseTest(unittest.TestCase):
    """The shortcuts the search takes must never lose a match."""

    def test_a_growing_needle_finds_the_same_matches_as_a_full_scan(self):
        buffer = output.OutputBuffer()
        buffer.append_lines(["alpha beta", "BETA gamma", "delta", "beta"])

        for needle in ("b", "be", "bet", "beta"):
            buffer.set_filter(needle, False, False, False)
            self.assertEqual(
                buffer.matches(),
                output.find_matches(buffer.lines(), needle),
                needle,
            )

    def test_appending_after_a_search_finds_the_new_matches(self):
        buffer = output.OutputBuffer()
        buffer.append_lines(["alpha", "beta"])
        buffer.set_filter("beta", False, False, False)

        buffer.append_lines(["beta again", "gamma"])

        self.assertEqual([match.line_index for match in buffer.matches()], [1, 2])

    def test_a_growing_needle_after_an_append_still_finds_the_new_lines(self):
        buffer = output.OutputBuffer()
        buffer.append_lines(["alpha", "beta"])
        buffer.set_filter("bet", False, False, False)

        buffer.append_lines(["beta again"])
        buffer.set_filter("beta", False, False, False)

        self.assertEqual([match.line_index for match in buffer.matches()], [1, 2])

    def test_a_needle_that_grows_past_the_candidates_still_matches_everywhere(self):
        buffer = output.OutputBuffer()
        buffer.append_lines(["xbeta", "betax"])
        buffer.set_filter("beta", False, False, False)

        buffer.set_filter("betax", False, False, False)

        self.assertEqual([match.line_index for match in buffer.matches()], [1])

    def test_a_shorter_needle_scans_everything_again(self):
        buffer = output.OutputBuffer()
        buffer.append_lines(["alpha", "beta"])
        buffer.set_filter("beta", False, False, False)

        buffer.set_filter("a", False, False, False)

        # "alpha" holds two a's, so a full scan finds three matches.
        self.assertEqual([match.line_index for match in buffer.matches()], [0, 0, 1])

    def test_switching_to_regex_scans_everything_again(self):
        buffer = output.OutputBuffer()
        buffer.append_lines(["alpha", "beta"])
        buffer.set_filter("a", False, False, False)

        buffer.set_filter("a", False, True, False)

        self.assertEqual([match.line_index for match in buffer.matches()], [0, 0, 1])

    def test_switching_match_case_scans_everything_again(self):
        buffer = output.OutputBuffer()
        buffer.append_lines(["Alpha", "alpha"])
        buffer.set_filter("alpha", False, False, False)

        buffer.set_filter("alpha", True, False, False)

        self.assertEqual([match.line_index for match in buffer.matches()], [1])

    def test_matches_by_line_groups_the_matches(self):
        buffer = output.OutputBuffer()
        buffer.append_lines(["aa", "a"])
        buffer.set_filter("a", False, False, False)

        self.assertEqual(sorted(buffer.matches_by_line()), [0, 1])
        self.assertEqual(buffer.match_count(), 3)
