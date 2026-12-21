"""Tests for the true/false rules: what a cell reads as, and the filter cycle."""

import unittest

from soqlrunner.truefalse import (
    FALSE,
    TRUE,
    cell_value,
    column_is_boolean,
    next_filter,
)


class CellValueTest(unittest.TestCase):
    def test_a_true_cell_reads_as_true(self):
        self.assertEqual(cell_value("true"), TRUE)

    def test_a_false_cell_reads_as_false(self):
        self.assertEqual(cell_value("false"), FALSE)

    def test_the_case_does_not_matter(self):
        self.assertEqual(cell_value("True"), TRUE)
        self.assertEqual(cell_value("FALSE"), FALSE)

    def test_spaces_around_the_value_do_not_matter(self):
        self.assertEqual(cell_value("  true "), TRUE)

    def test_an_empty_cell_reads_as_nothing(self):
        self.assertIsNone(cell_value(""))
        self.assertIsNone(cell_value("   "))

    def test_anything_else_reads_as_nothing(self):
        self.assertIsNone(cell_value("yes"))
        self.assertIsNone(cell_value("1"))


class ColumnIsBooleanTest(unittest.TestCase):
    def test_a_column_of_true_and_false_is_one(self):
        self.assertTrue(column_is_boolean(["true", "false", "True"]))

    def test_a_blank_among_them_is_allowed(self):
        self.assertTrue(column_is_boolean(["true", "", "false"]))

    def test_one_other_value_makes_it_not_one(self):
        self.assertFalse(column_is_boolean(["true", "maybe"]))

    def test_nothing_but_blanks_is_not_one(self):
        self.assertFalse(column_is_boolean(["", "  "]))

    def test_a_column_with_no_cells_is_not_one(self):
        self.assertFalse(column_is_boolean([]))


class NextFilterTest(unittest.TestCase):
    def test_the_cycle_is_both_true_false_both(self):
        self.assertEqual(next_filter(None), TRUE)
        self.assertEqual(next_filter(TRUE), FALSE)
        self.assertIsNone(next_filter(FALSE))
