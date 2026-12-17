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


class SelectionTest(unittest.TestCase):
    def grid(self, rows=5, columns=4):
        return TableGrid(
            [f"c{index}" for index in range(columns)],
            [
                [f"r{row}c{column}" for column in range(columns)]
                for row in range(rows)
            ],
        )

    def test_the_bar_starts_on_the_first_cell(self):
        grid = self.grid()

        self.assertEqual((grid.row_index, grid.column_index), (0, 0))

    def test_right_moves_to_the_next_column(self):
        grid = self.grid()

        grid.move_column(1)

        self.assertEqual(grid.column_index, 1)

    def test_right_stops_at_the_last_column(self):
        grid = self.grid()

        grid.move_column(100)

        self.assertEqual(grid.column_index, 3)

    def test_left_stops_at_the_first_column(self):
        grid = self.grid()

        grid.move_column(-1)

        self.assertEqual(grid.column_index, 0)

    def test_down_moves_to_the_next_row(self):
        grid = self.grid()

        grid.move_row(1)

        self.assertEqual(grid.row_index, 1)

    def test_down_stops_at_the_last_row(self):
        grid = self.grid()

        grid.move_row(100)

        self.assertEqual(grid.row_index, 4)

    def test_up_stops_at_the_first_row(self):
        grid = self.grid()

        grid.move_row(-1)

        self.assertEqual(grid.row_index, 0)

    def test_home_and_end_jump_to_the_first_and_last_column(self):
        grid = self.grid()

        grid.jump_column(True)
        self.assertEqual(grid.column_index, 3)

        grid.jump_column(False)
        self.assertEqual(grid.column_index, 0)

    def test_a_page_moves_a_screen_of_rows(self):
        grid = self.grid(rows=20)
        # The header and the rule take two rows, so a pane of six holds four.
        grid.rows(6, 40)

        grid.page_row(1)

        self.assertEqual(grid.row_index, 4)

    def test_a_table_with_no_rows_has_no_bar(self):
        grid = TableGrid(["Id"], [])

        self.assertFalse(grid.has_selection())
        grid.move_row(1)
        grid.move_column(1)
        self.assertEqual((grid.row_index, grid.column_index), (0, 0))


class ScrollTest(unittest.TestCase):
    def grid(self, rows=20):
        return TableGrid(
            ["Id", "Name"],
            [[f"{row:03d}", f"row {row}"] for row in range(rows)],
        )

    def test_the_pane_scrolls_down_to_keep_the_bar_visible(self):
        grid = self.grid()
        grid.rows(6, 40)

        grid.move_row(10)

        self.assertEqual(grid.top, 7)

    def test_the_pane_scrolls_back_up_at_the_top_edge(self):
        grid = self.grid()
        grid.rows(6, 40)
        grid.move_row(10)

        grid.move_row(-10)

        self.assertEqual(grid.top, 0)

    def test_the_pane_scrolls_sideways_to_keep_the_bar_visible(self):
        grid = TableGrid(
            [f"column{index}" for index in range(6)],
            [[f"value{index}" for index in range(6)]],
        )
        grid.rows(5, 30)

        grid.move_column(5)

        spot = grid.position()
        self.assertGreater(grid.left, 0)
        self.assertLessEqual(spot.first_column, 6)
        self.assertGreaterEqual(spot.last_column, 6)

    def test_the_selected_cell_is_drawn_reversed(self):
        grid = self.grid()

        row = grid.rows(6, 40)[2]

        selected = [text for style, text in row if "class:cell.selected" in style]
        self.assertEqual("".join(selected), "000")

    def test_the_header_of_the_selected_column_is_marked(self):
        grid = self.grid()
        grid.move_column(1)

        header = grid.rows(6, 40)[0]

        marked = "".join(
            text for style, text in header if "class:cell.selected" in style
        )
        self.assertIn("Name", marked)
        self.assertEqual(marked, grid.shown_header(1))

    def test_the_header_and_the_rule_are_the_first_two_rows(self):
        grid = self.grid()

        rows = grid.rows(6, 40)

        self.assertEqual(row_text(rows[0]).rstrip(), "Id  | Name")
        self.assertTrue(set(row_text(rows[1])) <= set("-+"))
        self.assertEqual(len(row_text(rows[1])), len(row_text(rows[0])))
        self.assertTrue(row_text(rows[2]).startswith("000"))

    def test_a_table_with_no_rows_draws_only_the_header(self):
        grid = TableGrid(["Id"], [])

        rows = grid.rows(6, 40)

        self.assertEqual(len(rows), 2)


class GridPositionTest(unittest.TestCase):
    def test_the_position_names_the_rows_and_the_columns_on_screen(self):
        grid = TableGrid(
            ["Id", "Name"],
            [[f"{row:03d}", f"row {row}"] for row in range(40)],
        )
        # A pane of twelve rows holds ten data rows.
        grid.rows(12, 40)

        grid.move_row(20)

        spot = grid.position()
        self.assertEqual((spot.first_row, spot.last_row, spot.rows), (12, 21, 40))
        self.assertEqual(
            (spot.first_column, spot.last_column, spot.columns), (1, 2, 2)
        )

    def test_an_empty_table_has_nothing_on_screen(self):
        grid = TableGrid([], [])

        grid.rows(6, 40)

        spot = grid.position()
        self.assertEqual((spot.first_row, spot.last_row, spot.rows), (0, 0, 0))
        self.assertEqual(
            (spot.first_column, spot.last_column, spot.columns), (0, 0, 0)
        )
