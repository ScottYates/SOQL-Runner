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
        self.assertEqual(match.positions, (0, 1, 2, 12, 22, 23))

    def test_an_empty_needle_matches_everything(self):
        match = fuzzy.fuzzy_match("", "anything")

        self.assertEqual(match, fuzzy.FuzzyMatch("anything", 0, ()))

    def test_a_needle_of_only_spaces_matches_everything(self):
        match = fuzzy.fuzzy_match("   ", "anything")

        self.assertEqual(match.positions, ())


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
