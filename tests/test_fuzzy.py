"""Tests for the fuzzy matching behind the two filter boxes."""

import unittest

from soqlrunner import fuzzy


class FuzzyMatchTest(unittest.TestCase):
    def test_a_subsequence_matches(self):
        match = fuzzy.fuzzy_match("adu", "ABC-DEV-UAT")

        self.assertIsNotNone(match)
        self.assertEqual(match.text, "ABC-DEV-UAT")

    def test_a_missing_character_does_not_match(self):
        self.assertIsNone(fuzzy.fuzzy_match("adz", "ABC-DEV-UAT"))

    def test_matching_ignores_case(self):
        self.assertIsNotNone(fuzzy.fuzzy_match("ABC", "abc-dev-uat"))

    def test_positions_index_the_original_text(self):
        match = fuzzy.fuzzy_match("adu", "ABC-DEV-UAT")

        self.assertEqual(match.positions, (0, 4, 8))

    def test_spaces_in_the_needle_are_skipped(self):
        match = fuzzy.fuzzy_match("sel acc", "SELECT Id, Name FROM Account")

        self.assertIsNotNone(match)
        # The space is dropped, so "acc" takes both c's from "Account".
        self.assertEqual(match.positions, (0, 1, 2, 21, 22, 23))

    def test_an_empty_needle_matches_everything(self):
        match = fuzzy.fuzzy_match("", "anything")

        self.assertEqual(match, fuzzy.FuzzyMatch("anything", 0, ()))

    def test_a_needle_of_only_spaces_matches_everything(self):
        match = fuzzy.fuzzy_match("   ", "anything")

        self.assertEqual(match.positions, ())

    def test_the_best_alignment_is_kept(self):
        match = fuzzy.fuzzy_match("ab", "xa-ab")

        self.assertIsNotNone(match)
        self.assertEqual(match.positions, (3, 4))

    def test_a_tie_keeps_the_earliest_alignment(self):
        # "b-b abc" holds "bc" at (0, 6) and at (2, 6). Both score 23, so the
        # earlier one wins.
        match = fuzzy.fuzzy_match("bc", "b-b abc")

        self.assertIsNotNone(match)
        self.assertEqual(match.positions, (0, 6))

    def test_a_character_whose_lower_case_is_longer_keeps_its_position(self):
        # The lower case of the first character is two characters long, so
        # lowercasing the whole text would move every position along.
        match = fuzzy.fuzzy_match("b", "\u0130abc")

        self.assertIsNotNone(match)
        self.assertEqual(match.positions, (2,))

    def test_the_needle_can_hold_a_character_whose_lower_case_is_longer(self):
        match = fuzzy.fuzzy_match("\u0130", "\u0130abc")

        self.assertIsNotNone(match)
        self.assertEqual(match.positions, (0,))


class PositionsContractTest(unittest.TestCase):
    """The positions always point at the characters that matched."""

    CASES = (
        ("adu", "ABC-DEV-UAT"),
        ("sel acc", "SELECT Id, Name FROM Account"),
        ("ab", "xa-ab"),
        ("dev", "xx-dev"),
        ("b", "xbx"),
        ("", "anything"),
    )

    def _match(self, needle, text):
        match = fuzzy.fuzzy_match(needle, text)
        self.assertIsNotNone(match)
        return match

    def test_one_position_for_every_needle_character(self):
        for needle, text in self.CASES:
            with self.subTest(needle=needle, text=text):
                match = self._match(needle, text)
                wanted = needle.replace(" ", "")

                self.assertEqual(len(match.positions), len(wanted))

    def test_the_positions_are_in_order(self):
        for needle, text in self.CASES:
            with self.subTest(needle=needle, text=text):
                match = self._match(needle, text)

                self.assertEqual(list(match.positions), sorted(match.positions))
                self.assertEqual(len(set(match.positions)), len(match.positions))

    def test_every_position_points_at_the_matching_character(self):
        for needle, text in self.CASES:
            with self.subTest(needle=needle, text=text):
                match = self._match(needle, text)
                wanted = needle.replace(" ", "")

                for char, index in zip(wanted, match.positions):
                    self.assertEqual(text[index].lower(), char.lower())


class FuzzyFilterTest(unittest.TestCase):
    def test_items_that_do_not_match_are_dropped(self):
        result = fuzzy.fuzzy_filter("zz", ["abc", "abd"])

        self.assertEqual(result, [])

    def test_an_empty_filter_keeps_every_item_in_order(self):
        result = fuzzy.fuzzy_filter("", ["b", "a"])

        self.assertEqual([match.text for match in result], ["b", "a"])

    def test_a_word_start_beats_a_mid_word_match(self):
        result = fuzzy.fuzzy_filter("dev", ["xdevx", "xx-dev"])

        self.assertEqual([match.text for match in result], ["xx-dev", "xdevx"])

    def test_a_consecutive_run_beats_a_scattered_match(self):
        result = fuzzy.fuzzy_filter("bc", ["xbxc", "abc"])

        self.assertEqual([match.text for match in result], ["abc", "xbxc"])

    def test_an_earlier_match_beats_a_later_one(self):
        result = fuzzy.fuzzy_filter("b", ["xxb", "xbx"])

        self.assertEqual([match.text for match in result], ["xbx", "xxb"])

    def test_a_shorter_text_beats_a_longer_one(self):
        result = fuzzy.fuzzy_filter("ab", ["ab-longer", "ab"])

        self.assertEqual([match.text for match in result], ["ab", "ab-longer"])

    def test_equal_scores_keep_the_input_order(self):
        result = fuzzy.fuzzy_filter("b", ["cb", "ab"])

        self.assertEqual([match.text for match in result], ["cb", "ab"])

    def test_a_word_start_alignment_beats_an_earlier_mid_word_one(self):
        result = fuzzy.fuzzy_filter("ab", ["xab", "xa-ab"])

        self.assertEqual([match.text for match in result], ["xa-ab", "xab"])


class FuzzyRanksTest(unittest.TestCase):
    """The items that match, named by their place in the list."""

    def test_nothing_matches(self):
        self.assertEqual(fuzzy.fuzzy_ranks("zz", [["abc"], ["abd"]]), [])

    def test_an_empty_filter_keeps_every_row_in_order(self):
        self.assertEqual(fuzzy.fuzzy_ranks("", [["b"], ["a"]]), [0, 1])

    def test_the_best_row_comes_first(self):
        self.assertEqual(fuzzy.fuzzy_ranks("dev", [["xdevx"], ["xx-dev"]]), [1, 0])

    def test_equal_scores_keep_the_input_order(self):
        self.assertEqual(fuzzy.fuzzy_ranks("b", [["cb"], ["ab"]]), [0, 1])

    def test_a_row_matches_when_any_of_its_values_does(self):
        self.assertEqual(fuzzy.fuzzy_ranks("acc", [["Account", "x"], ["zzz", "y"]]), [0])

    def test_a_row_scores_its_best_value(self):
        # "ab" scores more at the start of "ab" than inside "xab", so the row
        # that holds it second still ranks by it.
        self.assertEqual(fuzzy.fuzzy_ranks("ab", [["xab"], ["zzz", "ab"]]), [1, 0])

    def test_a_row_with_no_values_does_not_match(self):
        self.assertEqual(fuzzy.fuzzy_ranks("a", [[]]), [])
