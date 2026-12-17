"""Tests for the table grid: the cells, the bar, the scrolling and the search."""

import unittest

from soqlrunner.tablegrid import MAX_WIDTH, TableGrid, wrap_text


def row_text(row):
    return "".join(text for _style, text in row)


class GridDataTest(unittest.TestCase):
    def grid(self):
        return TableGrid(
            ["Id", "Name"],
            [["006", "First"], ["007", "Second"]],
        )

    def test_the_whole_value_of_a_cell_is_kept(self):
        grid = TableGrid(["Name"], [["x" * 100]])

        self.assertEqual(len(grid.cell(0, 0)), 100)

    def test_a_column_is_as_wide_as_its_widest_cell(self):
        grid = self.grid()

        self.assertEqual(grid.display_width(0), 3)
        self.assertEqual(grid.display_width(1), 6)

    def test_a_column_is_capped_at_thirty(self):
        grid = TableGrid(["Name"], [["x" * 100]])

        self.assertEqual(MAX_WIDTH, 30)
        self.assertEqual(grid.display_width(0), MAX_WIDTH)

    def test_a_cell_that_does_not_fit_shows_a_mark(self):
        grid = TableGrid(["Name"], [["x" * 100]])

        shown = grid.shown_cell(0, 0)

        self.assertEqual(len(shown), 30)
        self.assertEqual(shown, "x" * 29 + ">")

    def test_a_column_name_that_does_not_fit_shows_a_mark(self):
        grid = TableGrid(["y" * 40], [[""]])

        self.assertEqual(grid.shown_header(0), "y" * 29 + ">")

    def test_a_short_cell_is_padded_to_its_column(self):
        grid = self.grid()

        self.assertEqual(grid.shown_cell(0, 0), "006")
        self.assertEqual(grid.shown_cell(0, 1), "First ")
        self.assertEqual(grid.shown_cell(1, 1), "Second")

    def test_the_counts_are_the_rows_and_the_columns(self):
        grid = self.grid()

        self.assertEqual(grid.row_count, 2)
        self.assertEqual(grid.column_count, 2)


class WrapTextTest(unittest.TestCase):
    def test_a_long_value_is_broken_on_spaces(self):
        self.assertEqual(wrap_text("alpha beta gamma", 10), ["alpha beta", "gamma"])

    def test_a_word_longer_than_the_width_is_broken(self):
        self.assertEqual(wrap_text("abcdefghij", 4), ["abcd", "efgh", "ij"])

    def test_a_line_break_in_the_value_starts_a_new_line(self):
        self.assertEqual(wrap_text("one\ntwo", 10), ["one", "two"])

    def test_an_empty_value_is_one_empty_line(self):
        self.assertEqual(wrap_text("", 10), [""])
