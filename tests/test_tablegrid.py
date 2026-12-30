"""Tests for the table grid: the cells, the bar, the scrolling and the search."""

import unittest

from soqlrunner.tablegrid import MAX_WIDTH, TableGrid, describe_sort, wrap_text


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

    def test_ctrl_home_and_end_jump_to_the_first_and_last_row(self):
        grid = self.grid()
        grid.move_column(1)

        grid.jump_row(True)
        self.assertEqual((grid.row_index, grid.column_index), (4, 1))

        grid.jump_row(False)
        self.assertEqual((grid.row_index, grid.column_index), (0, 1))

    def test_jumping_rows_does_nothing_without_rows(self):
        grid = TableGrid(["Id"], [])

        grid.jump_row(True)

        self.assertEqual(grid.row_index, 0)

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


class SearchTest(unittest.TestCase):
    def grid(self):
        return TableGrid(
            ["Id", "Name"],
            [["006", "alpha"], ["007", "beta"], ["008", "alpha"]],
        )

    def test_a_match_hidden_past_the_cap_is_still_found(self):
        grid = TableGrid(["Name"], [["x" * 29 + "needle"]])

        grid.set_search("needle", False, False, False, False)

        self.assertEqual(grid.match_count(), 1)
        self.assertEqual((grid.row_index, grid.column_index), (0, 0))

    def test_header_cells_are_not_searched(self):
        grid = self.grid()

        grid.set_search("Name", False, False, False, False)

        self.assertEqual(grid.match_count(), 0)

    def test_only_the_column_under_the_bar_is_searched(self):
        grid = self.grid()

        grid.set_search("alpha", False, False, False, False)

        self.assertEqual(grid.match_count(), 0)

        grid.move_column(1)

        self.assertEqual(grid.match_count(), 2)

    def test_a_new_search_puts_the_bar_on_the_first_match(self):
        grid = self.grid()
        grid.move_column(1)

        grid.set_search("beta", False, False, False, False)

        self.assertEqual((grid.row_index, grid.column_index), (1, 1))

    def test_a_search_keeps_the_column_of_the_bar(self):
        grid = self.grid()
        grid.move_column(1)

        grid.set_search("alpha", False, False, False, False)

        self.assertEqual(grid.column_index, 1)

    def test_a_search_that_matches_nothing_keeps_the_bar(self):
        grid = self.grid()
        grid.move_row(1)
        grid.move_column(1)

        grid.set_search("nothing here", False, False, False, False)

        self.assertEqual((grid.row_index, grid.column_index), (1, 1))

    def test_next_match_moves_down_the_column_and_wraps(self):
        grid = self.grid()
        grid.move_column(1)
        grid.set_search("alpha", False, False, False, False)

        grid.next_match()
        self.assertEqual((grid.row_index, grid.column_index), (2, 1))

        grid.next_match()
        self.assertEqual((grid.row_index, grid.column_index), (0, 1))

    def test_previous_match_moves_back_and_wraps(self):
        grid = self.grid()
        grid.move_column(1)
        grid.set_search("alpha", False, False, False, False)

        grid.previous_match()

        self.assertEqual((grid.row_index, grid.column_index), (2, 1))

    def test_stepping_with_no_search_does_nothing(self):
        grid = self.grid()

        grid.next_match()
        grid.previous_match()

        self.assertEqual((grid.row_index, grid.column_index), (0, 0))

    def test_the_current_match_is_reversed(self):
        grid = self.grid()
        grid.move_column(1)
        grid.set_search("alpha", False, False, False, False)

        row = grid.rows(5, 40)[2]

        marked = [text for style, text in row if "class:reverse" in style]
        self.assertEqual("".join(marked), "alpha")

    def test_hide_leaves_only_the_rows_with_a_match_in_the_column(self):
        grid = self.grid()
        grid.move_column(1)

        grid.set_search("alpha", False, False, True, False)

        self.assertEqual(grid.shown_rows(), [0, 2])

    def test_an_invalid_pattern_changes_nothing(self):
        grid = self.grid()
        grid.move_column(1)
        grid.set_search("alpha", False, False, False, False)

        error = grid.set_search("[", False, True, False, False)

        self.assertTrue(error)
        self.assertEqual(grid.needle, "alpha")
        self.assertEqual(grid.match_count(), 2)

    def test_match_case_is_honoured(self):
        grid = self.grid()
        grid.move_column(1)

        grid.set_search("ALPHA", True, False, False, False)

        self.assertEqual(grid.match_count(), 0)

    def test_all_columns_searches_every_cell(self):
        grid = self.grid()

        grid.set_search("alpha", False, False, False, True)

        self.assertEqual(grid.match_count(), 2)
        self.assertEqual((grid.row_index, grid.column_index), (0, 1))

    def test_all_columns_hide_leaves_the_rows_with_a_match_anywhere(self):
        grid = self.grid()

        grid.set_search("alpha", False, False, True, True)

        self.assertEqual(grid.shown_rows(), [0, 2])

    def test_moving_the_bar_searches_the_new_column(self):
        grid = self.grid()
        grid.set_search("007", False, False, False, False)

        self.assertEqual(grid.match_count(), 1)

        grid.move_column(1)

        self.assertEqual(grid.match_count(), 0)
        self.assertEqual(grid.column_index, 1)

    def test_the_bar_stays_on_its_record_when_the_column_changes(self):
        grid = TableGrid(
            ["Id", "Name"],
            [["alpha", "x"], ["alpha", "alpha"], ["beta", "alpha"]],
        )
        grid.set_search("alpha", False, False, True, False)
        grid.move_row(1)

        self.assertEqual(grid.shown_rows(), [0, 1])

        grid.move_column(1)

        self.assertEqual(grid.shown_rows(), [1, 2])
        self.assertEqual((grid.row_index, grid.column_index), (0, 1))

    def test_the_current_match_follows_the_bar_after_a_column_move(self):
        grid = TableGrid(
            ["Id", "Name"],
            [["alpha", "x"], ["alpha", "alpha"], ["beta", "alpha"]],
        )
        grid.set_search("alpha", False, False, True, False)
        grid.move_row(1)

        grid.move_column(1)

        # The bar is on the second record, which the new column keeps, so the
        # current match is the one that sits there.
        self.assertEqual(grid.row_index, 0)
        grid.next_match()

        self.assertEqual(grid.row_index, 1)


class InheritTest(unittest.TestCase):
    def test_a_rebuilt_grid_keeps_the_search_and_the_bar(self):
        first = TableGrid(["Id", "Name"], [["006", "alpha"], ["007", "beta"]])
        first.move_column(1)
        first.set_search("alpha", False, False, False, False)
        first.rows(5, 40)

        second = TableGrid(
            ["Id", "Name"], [["006", "alpha"], ["007", "beta"], ["008", "alpha"]]
        )
        second.inherit(first)

        self.assertEqual(second.match_count(), 2)
        self.assertEqual((second.row_index, second.column_index), (0, 1))

    def test_a_rebuilt_grid_keeps_the_scope(self):
        first = TableGrid(["Id", "Name"], [["006", "alpha"]])
        first.set_search("alpha", False, False, False, True)

        second = TableGrid(["Id", "Name"], [["006", "alpha"], ["007", "beta"]])
        second.inherit(first)

        self.assertTrue(second.all_columns)

    def test_the_bar_is_clamped_when_rows_disappear(self):
        first = TableGrid(["Id"], [["0"], ["1"], ["2"]])
        first.move_row(2)

        second = TableGrid(["Id"], [["0"]])
        second.inherit(first)

        self.assertEqual(second.row_index, 0)


class CsvRowsTest(unittest.TestCase):
    def test_the_csv_rows_hold_the_full_values(self):
        grid = TableGrid(["Name"], [["x" * 100]])

        self.assertEqual(grid.csv_rows(), [["x" * 100]])

    def test_only_the_rows_shown_are_written(self):
        grid = TableGrid(["Name"], [["alpha"], ["beta"]])
        grid.set_search("alpha", False, False, True, False)

        self.assertEqual(grid.csv_rows(), [["alpha"]])


class DialogTextTest(unittest.TestCase):
    def test_the_title_names_the_column_the_row_and_the_length(self):
        grid = TableGrid(["Id", "Name"], [["006", "alpha"], ["007", "beta"]])
        grid.move_column(1)
        grid.move_row(1)

        self.assertEqual(grid.selected_title(), "Name    row 2 of 2    4 characters")

    def test_the_title_counts_the_rows_of_the_table_not_the_shown_rows(self):
        grid = TableGrid(["Name"], [["alpha"], ["beta"], ["alpha"]])
        grid.set_search("alpha", False, False, True, False)

        self.assertEqual(grid.shown_rows(), [0, 2])
        self.assertIn("row 1 of 3", grid.selected_title())

    def test_an_empty_cell_reads_as_empty(self):
        grid = TableGrid(["Name"], [[""]])

        self.assertEqual(grid.selected_value(), "(empty)")

    def test_the_value_is_the_whole_cell(self):
        grid = TableGrid(["Name"], [["x" * 100]])

        self.assertEqual(len(grid.selected_value()), 100)

    def test_a_table_with_no_rows_has_no_title(self):
        grid = TableGrid(["Name"], [])

        self.assertEqual(grid.selected_title(), "")
        self.assertEqual(grid.selected_value(), "(empty)")
        self.assertFalse(grid.has_selection())


class AutomaticWidthTest(unittest.TestCase):
    def grid(self):
        return TableGrid(["A", "B"], [["x" * 40, "y" * 35]])

    def drawn(self, width):
        grid = self.grid()
        grid.rows(5, width)
        return grid

    def test_the_natural_width_is_not_capped(self):
        grid = self.grid()

        self.assertEqual(grid.natural_width(0), 40)
        self.assertEqual(grid.natural_width(1), 35)

    def test_a_column_is_widened_when_the_whole_table_fits(self):
        grid = self.drawn(200)

        self.assertEqual(grid.display_width(0), 40)
        self.assertEqual(grid.display_width(1), 35)

    def test_a_column_that_does_not_fit_keeps_the_cap(self):
        grid = self.drawn(70)

        self.assertEqual(grid.display_width(0), 30)
        self.assertEqual(grid.display_width(1), 35)

    def test_nothing_is_widened_when_the_table_does_not_fit(self):
        grid = self.drawn(50)

        self.assertEqual(grid.display_width(0), 30)
        self.assertEqual(grid.display_width(1), 30)

    def test_the_total_never_passes_the_pane(self):
        grid = self.drawn(70)

        total = grid.display_width(0) + grid.display_width(1) + 3
        self.assertLessEqual(total, 70)

    def test_the_widths_are_worked_out_again_for_a_narrower_pane(self):
        grid = self.drawn(200)

        grid.rows(5, 50)

        self.assertEqual(grid.display_width(0), 30)


class ManualWidthTest(unittest.TestCase):
    def grid(self, width=200):
        grid = TableGrid(["A", "B"], [["x" * 40, "y" * 35]])
        grid.rows(5, width)
        return grid

    def test_a_manual_width_wins_over_the_automatic_one(self):
        grid = self.grid()
        grid.set_widths({"A": 12})

        self.assertEqual(grid.display_width(0), 12)
        self.assertEqual(grid.display_width(1), 35)

    def test_growing_and_shrinking_move_by_one(self):
        grid = self.grid()
        grid.set_widths({"A": 12})

        grid.grow_column()
        self.assertEqual(grid.display_width(0), 13)

        grid.shrink_column()
        grid.shrink_column()
        self.assertEqual(grid.display_width(0), 11)

    def test_a_column_never_gets_narrower_than_one(self):
        grid = self.grid()
        grid.set_widths({"A": 3})

        for _ in range(10):
            grid.shrink_column()

        self.assertEqual(grid.display_width(0), 1)

    def test_a_column_never_gets_wider_than_the_pane(self):
        grid = self.grid(width=50)

        for _ in range(100):
            grid.grow_column()

        self.assertEqual(grid.display_width(0), 50)

    def test_reset_puts_the_column_back_to_automatic(self):
        grid = self.grid()
        grid.set_widths({"A": 12})

        grid.reset_column()

        self.assertEqual(grid.manual_widths(), {})
        self.assertEqual(grid.display_width(0), 40)

    def test_a_manual_width_wider_than_the_pane_is_drawn_at_the_pane_width(self):
        grid = self.grid(width=50)
        grid.set_widths({"A": 500})

        self.assertEqual(grid.display_width(0), 50)

    def test_the_keys_change_the_column_under_the_bar(self):
        grid = self.grid()
        grid.move_column(1)

        grid.grow_column()

        self.assertEqual(grid.manual_widths(), {"B": 36})

    def test_a_manual_width_survives_a_grid_built_from_the_same_columns(self):
        widths = {"A": 12}
        first = TableGrid(["A", "B"], [["x", "y"]])
        first.set_widths(widths)

        second = TableGrid(["A", "B"], [["x", "y"]])
        second.set_widths(widths)
        second.rows(5, 40)

        self.assertEqual(second.display_width(0), 12)

    def test_the_keys_do_nothing_before_the_table_is_drawn(self):
        grid = TableGrid(["A", "B"], [["x", "y"]])

        grid.grow_column()

        self.assertEqual(grid.manual_widths(), {})

class BooleanFilterTest(unittest.TestCase):
    def grid(self):
        return TableGrid(
            ["Name", "Active"],
            [["a", "true"], ["b", "false"], ["c", ""], ["d", "True"]],
        )

    def test_a_column_of_true_and_false_is_a_boolean_one(self):
        grid = self.grid()

        self.assertTrue(grid.column_is_boolean(1))
        self.assertFalse(grid.column_is_boolean(0))

    def test_the_cycle_is_both_true_false_both(self):
        grid = self.grid()
        grid.move_column(1)

        self.assertEqual(grid.cycle_filter(), (True, "true"))
        self.assertEqual(grid.cycle_filter(), (True, "false"))
        self.assertEqual(grid.cycle_filter(), (True, None))
        self.assertEqual(grid.filters, {})

    def test_a_filter_shows_only_the_rows_that_pass(self):
        grid = self.grid()
        grid.move_column(1)

        grid.cycle_filter()

        self.assertEqual(grid.shown_rows(), [0, 3])

    def test_false_shows_the_false_rows(self):
        grid = self.grid()
        grid.move_column(1)
        grid.cycle_filter()

        grid.cycle_filter()

        self.assertEqual(grid.shown_rows(), [1])

    def test_a_blank_passes_neither(self):
        grid = self.grid()
        grid.move_column(1)

        grid.cycle_filter()
        self.assertNotIn(2, grid.shown_rows())

        grid.cycle_filter()
        self.assertNotIn(2, grid.shown_rows())

    def test_two_columns_stack(self):
        grid = TableGrid(
            ["Active", "Deleted"],
            [["true", "false"], ["true", "true"], ["false", "false"]],
        )
        grid.cycle_filter()
        grid.move_column(1)
        grid.cycle_filter()

        self.assertEqual(grid.shown_rows(), [1])

    def test_a_column_that_is_not_boolean_is_left_alone(self):
        grid = self.grid()

        self.assertEqual(grid.cycle_filter(), (False, None))
        self.assertEqual(grid.filters, {})

    def test_the_bar_is_kept_inside_the_rows_left(self):
        grid = self.grid()
        grid.move_column(1)
        grid.move_row(3)

        grid.cycle_filter()

        self.assertEqual(grid.shown_rows(), [0, 3])
        self.assertEqual(grid.row_index, 1)

    def test_a_filter_that_leaves_no_rows_shows_none(self):
        grid = TableGrid(["Active"], [["true"]])
        grid.cycle_filter()

        grid.cycle_filter()

        self.assertEqual(grid.shown_rows(), [])
        self.assertFalse(grid.has_selection())

    def test_a_filter_still_works_when_no_row_is_shown(self):
        grid = TableGrid(["Active"], [["true"]])
        grid.cycle_filter()
        grid.cycle_filter()

        self.assertEqual(grid.cycle_filter(), (True, None))
        self.assertEqual(grid.shown_rows(), [0])

    def test_clearing_takes_every_filter_off(self):
        grid = self.grid()
        grid.move_column(1)
        grid.cycle_filter()

        self.assertTrue(grid.clear_filters())
        self.assertEqual(grid.filters, {})
        self.assertEqual(len(grid.shown_rows()), 4)
        self.assertFalse(grid.clear_filters())

    def test_pruning_drops_a_filter_whose_column_has_gone(self):
        filters = {"Active": "true"}
        grid = TableGrid(["Name"], [["a"], ["b"]])
        grid.set_filters(filters)

        self.assertTrue(grid.prune_filters())
        self.assertEqual(filters, {})

    def test_pruning_keeps_a_filter_whose_column_is_still_boolean(self):
        filters = {"Active": "true"}
        grid = TableGrid(["Active"], [["true"], ["false"]])
        grid.set_filters(filters)

        self.assertFalse(grid.prune_filters())
        self.assertEqual(filters, {"Active": "true"})

    def test_the_csv_rows_follow_the_filters(self):
        grid = self.grid()
        grid.move_column(1)
        grid.cycle_filter()

        self.assertEqual(grid.csv_rows(), [["a", "true"], ["d", "True"]])

    def test_a_filter_and_a_hiding_search_stack(self):
        grid = self.grid()
        grid.move_column(1)
        grid.cycle_filter()
        grid.move_column(-1)

        grid.set_search("d", False, False, True, False)

        self.assertEqual(grid.shown_rows(), [3])


class NonAsciiRowsTest(unittest.TestCase):
    def grid(self):
        return TableGrid(
            ["Id", "Name"],
            [["1", "plain"], ["2", "café"], ["3", "other"], ["4", "5 €"]],
        )

    def test_every_row_is_shown_to_begin_with(self):
        grid = self.grid()

        self.assertFalse(grid.non_ascii_only)
        self.assertEqual(grid.shown_rows(), [0, 1, 2, 3])

    def test_only_the_rows_with_a_non_ascii_value_are_kept(self):
        grid = self.grid()

        grid.set_non_ascii_only(True)

        self.assertEqual(grid.shown_rows(), [1, 3])

    def test_a_column_name_is_not_looked_at(self):
        grid = TableGrid(["Café"], [["plain"], ["café"]])

        grid.set_non_ascii_only(True)

        self.assertEqual(grid.shown_rows(), [1])

    def test_an_empty_value_holds_nothing(self):
        grid = TableGrid(["Name"], [[""], ["é"]])

        grid.set_non_ascii_only(True)

        self.assertEqual(grid.shown_rows(), [1])

    def test_toggling_flips_it_and_says_which_way_it_went(self):
        grid = self.grid()

        self.assertTrue(grid.toggle_non_ascii())
        self.assertEqual(grid.shown_rows(), [1, 3])

        self.assertFalse(grid.toggle_non_ascii())
        self.assertEqual(grid.shown_rows(), [0, 1, 2, 3])

    def test_it_composes_with_a_true_false_filter(self):
        grid = TableGrid(
            ["Name", "Active"],
            [["café", "true"], ["plain", "true"], ["thé", "false"]],
        )
        grid.move_column(1)
        grid.cycle_filter()

        grid.set_non_ascii_only(True)

        self.assertEqual(grid.shown_rows(), [0])

    def test_it_composes_with_a_hiding_search(self):
        grid = self.grid()
        grid.move_column(1)

        grid.set_search("a", False, False, True, False)
        grid.set_non_ascii_only(True)

        self.assertEqual(grid.shown_rows(), [1])

    def test_it_composes_with_the_sort(self):
        grid = TableGrid(["Name"], [["b"], ["é"], ["ä"]])
        grid.set_sort("Name", False)

        grid.set_non_ascii_only(True)

        self.assertEqual(grid.shown_rows(), [2, 1])

    def test_the_bar_stays_on_the_record_it_was_on(self):
        grid = self.grid()
        grid.move_row(1)

        grid.set_non_ascii_only(True)

        self.assertEqual(grid.shown_rows(), [1, 3])
        self.assertEqual(grid.row_index, 0)

    def test_the_bar_is_kept_inside_the_rows_left(self):
        grid = self.grid()
        grid.move_row(2)

        grid.set_non_ascii_only(True)

        self.assertEqual(grid.shown_rows(), [1, 3])
        self.assertEqual(grid.row_index, 1)

    def test_a_filter_that_leaves_no_rows_shows_none(self):
        grid = TableGrid(["Name"], [["plain"], ["other"]])

        grid.set_non_ascii_only(True)

        self.assertEqual(grid.shown_rows(), [])
        self.assertFalse(grid.has_selection())
        self.assertEqual(grid.row_index, 0)

    def test_the_csv_rows_follow_the_filter(self):
        grid = self.grid()

        grid.set_non_ascii_only(True)

        self.assertEqual(grid.csv_rows(), [["2", "café"], ["4", "5 €"]])


class SortTest(unittest.TestCase):
    def grid(self):
        return TableGrid(
            ["Name", "Amount"],
            [["b", "10"], ["a", "9"], ["B", "9"], ["c", ""]],
        )

    def test_the_cycle_is_ascending_descending_unsorted(self):
        grid = self.grid()

        self.assertEqual(grid.cycle_sort(), ("Name", False))
        self.assertEqual(grid.cycle_sort(), ("Name", True))
        self.assertEqual(grid.cycle_sort(), (None, False))

    def test_ascending_puts_text_in_order_ignoring_case(self):
        grid = self.grid()

        grid.cycle_sort()

        self.assertEqual(grid.shown_rows(), [1, 0, 2, 3])

    def test_descending_keeps_equal_values_in_the_printed_order(self):
        grid = self.grid()
        grid.cycle_sort()

        grid.cycle_sort()

        self.assertEqual(grid.shown_rows(), [3, 0, 2, 1])

    def test_numbers_sort_as_numbers_and_before_text_with_blanks_first(self):
        grid = self.grid()
        grid.move_column(1)

        grid.cycle_sort()

        self.assertEqual(grid.shown_rows(), [3, 1, 2, 0])

    def test_descending_numbers_keep_equal_values_in_the_printed_order(self):
        grid = self.grid()
        grid.move_column(1)
        grid.cycle_sort()

        grid.cycle_sort()

        self.assertEqual(grid.shown_rows(), [3, 0, 1, 2])

    def test_a_second_column_starts_at_ascending_and_replaces_the_first(self):
        grid = self.grid()
        grid.cycle_sort()
        grid.move_column(1)

        self.assertEqual(grid.cycle_sort(), ("Amount", False))
        self.assertEqual(grid.sort_state(), ("Amount", False))

    def test_the_bar_stays_on_the_record_it_was_on(self):
        grid = self.grid()

        grid.cycle_sort()

        # The bar was on the row "b", which is now the second row shown.
        self.assertEqual(grid.shown_rows()[grid.row_index], 0)

    def test_the_sort_orders_the_rows_the_filters_leave(self):
        grid = TableGrid(
            ["Name", "Active"],
            [["c", "true"], ["a", "false"], ["b", "true"]],
        )
        grid.move_column(1)
        grid.cycle_filter()
        grid.move_column(-1)

        grid.cycle_sort()

        self.assertEqual(grid.shown_rows(), [2, 0])

    def test_the_csv_rows_follow_the_sort(self):
        grid = self.grid()

        grid.cycle_sort()

        self.assertEqual([row[0] for row in grid.csv_rows()], ["a", "b", "B", "c"])

    def test_a_sort_can_be_set_by_name_and_taken_off(self):
        grid = self.grid()

        grid.set_sort("Amount", True)

        self.assertEqual(grid.sort_state(), ("Amount", True))
        self.assertEqual(grid.shown_rows(), [3, 0, 1, 2])

        grid.set_sort(None)

        self.assertEqual(grid.sort_state(), (None, False))
        self.assertEqual(grid.shown_rows(), [0, 1, 2, 3])

    def test_a_sort_on_a_column_that_is_not_there_is_off(self):
        grid = self.grid()

        grid.set_sort("Gone")

        self.assertEqual(grid.sort_state(), (None, False))
        self.assertEqual(grid.shown_rows(), [0, 1, 2, 3])

    def test_a_blank_cell_sorts_above_everything(self):
        grid = self.grid()
        grid.move_column(1)

        grid.cycle_sort()

        self.assertEqual(grid.shown_rows(), [3, 1, 2, 0])

    def test_a_blank_cell_stays_on_top_when_descending(self):
        grid = self.grid()
        grid.move_column(1)
        grid.cycle_sort()

        grid.cycle_sort()

        self.assertEqual(grid.shown_rows(), [3, 0, 1, 2])

    def test_a_cell_of_spaces_counts_as_blank(self):
        grid = TableGrid(["Name"], [["b"], ["   "], ["a"]])

        grid.cycle_sort()

        self.assertEqual(grid.shown_rows(), [1, 2, 0])

    def test_blank_cells_keep_the_printed_order(self):
        grid = TableGrid(["Name"], [["b"], [""], ["  "], ["a"]])

        grid.cycle_sort()

        self.assertEqual(grid.shown_rows(), [1, 2, 3, 0])

    def test_a_column_mixing_blanks_numbers_and_text(self):
        grid = TableGrid(["Amount"], [["b"], ["10"], [""], ["9"], ["  "]])

        grid.cycle_sort()

        self.assertEqual(grid.shown_rows(), [2, 4, 3, 1, 0])

    def test_the_sorted_header_shows_the_direction(self):
        grid = TableGrid(["Name"], [["bbbbbb"], ["a"]])

        grid.cycle_sort()

        self.assertEqual(grid.shown_header(0), "Name ▲")

        grid.cycle_sort()

        self.assertEqual(grid.shown_header(0), "Name ▼")

    def test_an_unsorted_header_is_the_name_alone(self):
        grid = TableGrid(["Name"], [["bbbbbb"], ["a"]])

        self.assertEqual(grid.shown_header(0), "Name  ")

    def test_a_name_that_does_not_fit_is_cut_short_and_the_mark_stays(self):
        grid = TableGrid(["Name"], [["b"], ["a"]])

        grid.cycle_sort()

        self.assertEqual(grid.shown_header(0), "N> ▲")

    def test_only_the_sorted_column_is_marked(self):
        grid = self.grid()
        grid.move_column(1)

        grid.cycle_sort()

        self.assertEqual(grid.shown_header(0), "Name")
        self.assertEqual(grid.shown_header(1), "Amo> ▲")

    def test_a_column_too_narrow_for_the_name_shows_the_mark_alone(self):
        grid = TableGrid(["Name"], [["a"], ["b"]])
        grid.set_widths({"Name": 2})

        grid.cycle_sort()

        self.assertEqual(grid.shown_header(0), "▲ ")

    def test_a_sort_does_not_change_the_widths(self):
        grid = TableGrid(["Name"], [["bbbbbb"], ["a"]])
        before = grid.display_width(0)

        grid.cycle_sort()

        self.assertEqual(grid.display_width(0), before)


class DescribeSortTest(unittest.TestCase):
    def test_no_sort_says_nothing(self):
        self.assertEqual(describe_sort((None, False)), "")

    def test_it_names_the_column_and_the_direction(self):
        self.assertEqual(describe_sort(("Name", False)), "sorted Name asc")
        self.assertEqual(describe_sort(("Name", True)), "sorted Name desc")


class MarkedColumnsTest(unittest.TestCase):
    """The columns the search looks at besides the bar's."""

    def grid(self):
        return TableGrid(
            ["Id", "Name", "Amount"],
            [
                ["1", "alpha", "10"],
                ["2", "beta", "20"],
                ["3", "gamma", "30"],
            ],
        )

    def test_nothing_is_marked_to_begin_with(self):
        grid = self.grid()

        self.assertEqual(grid.marked, set())
        self.assertEqual(grid.scope(), [0])

    def test_shift_right_marks_the_run_from_the_anchor(self):
        grid = self.grid()

        grid.extend_column(1)
        grid.extend_column(1)

        self.assertEqual(grid.column_index, 2)
        self.assertEqual(grid.marked, {0, 1, 2})

    def test_shift_left_shrinks_the_run_back_towards_the_anchor(self):
        grid = self.grid()

        grid.extend_column(1)
        grid.extend_column(1)
        grid.extend_column(-1)

        self.assertEqual(grid.column_index, 1)
        self.assertEqual(grid.marked, {0, 1})

    def test_the_run_grows_leftwards_past_the_anchor(self):
        grid = self.grid()
        grid.move_column(1)  # the anchor is the second column

        grid.extend_column(-1)

        self.assertEqual(grid.column_index, 0)
        self.assertEqual(grid.marked, {0, 1})

    def test_the_run_stops_at_the_last_column(self):
        grid = self.grid()

        for _ in range(5):
            grid.extend_column(1)

        self.assertEqual(grid.column_index, 2)
        self.assertEqual(grid.marked, {0, 1, 2})

    def test_a_plain_move_clears_the_marks(self):
        grid = self.grid()
        grid.extend_column(1)

        grid.move_column(1)

        self.assertEqual(grid.marked, set())
        self.assertEqual(grid.scope(), [2])

    def test_a_plain_jump_clears_the_marks(self):
        grid = self.grid()
        grid.extend_column(1)

        grid.jump_column(True)

        self.assertEqual(grid.marked, set())
        self.assertEqual(grid.scope(), [2])

    def test_toggle_adds_a_column_and_leaves_the_bar_alone(self):
        grid = self.grid()

        grid.toggle_column(2)

        self.assertEqual(grid.marked, {2})
        self.assertEqual(grid.column_index, 0)
        self.assertEqual(grid.scope(), [0, 2])

    def test_toggle_takes_a_column_out_again(self):
        grid = self.grid()
        grid.toggle_column(2)

        grid.toggle_column(2)

        self.assertEqual(grid.marked, set())

    def test_toggle_does_nothing_on_the_bar_column(self):
        grid = self.grid()

        grid.toggle_column(0)

        self.assertEqual(grid.marked, set())

    def test_toggle_ignores_a_column_the_table_does_not_hold(self):
        grid = self.grid()

        grid.toggle_column(9)

        self.assertEqual(grid.marked, set())

    def test_the_search_scans_the_marked_columns_and_the_bar(self):
        grid = self.grid()
        grid.toggle_column(2)

        grid.set_search("30", False, False, False, False)

        self.assertEqual(grid.match_count(), 1)

    def test_the_search_does_not_look_at_an_unmarked_column(self):
        grid = self.grid()

        grid.set_search("30", False, False, False, False)

        self.assertEqual(grid.match_count(), 0)

    def test_all_columns_wins_over_the_marks(self):
        grid = self.grid()

        grid.set_search("30", False, False, False, True)

        self.assertEqual(grid.match_count(), 1)
        self.assertEqual(grid.scope(), [0, 1, 2])

    def test_a_marked_column_is_drawn_in_the_header(self):
        grid = self.grid()
        grid.toggle_column(2)

        header = grid.rows(5, 40)[0]
        marked = [text.strip() for style, text in header if "cell.marked" in style]

        self.assertEqual(marked, ["Amount"])

    def test_the_bar_column_keeps_its_own_mark_in_the_header(self):
        grid = self.grid()
        # The pane size is known once it is drawn; without it the bar moving
        # scrolls the first column out of view.
        grid.rows(5, 40)
        grid.extend_column(1)

        header = grid.rows(5, 40)[0]
        styles = {text.strip(): style for style, text in header}

        # The bar has moved to Name, so Id is only marked.
        self.assertIn("cell.selected", styles["Name"])
        self.assertNotIn("cell.marked", styles["Name"])
        self.assertIn("cell.marked", styles["Id"])

    def test_a_click_puts_the_bar_on_a_cell_and_clears_the_marks(self):
        grid = self.grid()
        grid.toggle_column(2)

        grid.select_cell(1, 2)

        self.assertEqual(grid.column_index, 1)
        self.assertEqual(grid.row_index, 2)
        self.assertEqual(grid.marked, set())

    def test_a_click_on_a_column_alone_leaves_the_row(self):
        grid = self.grid()

        grid.select_cell(2)

        self.assertEqual(grid.column_index, 2)
        self.assertEqual(grid.row_index, 0)

    def test_column_at_finds_the_drawn_column(self):
        grid = self.grid()
        grid.rows(5, 40)  # the pane size is known once it is drawn

        # Id is two wide, then " | ", then Name, then " | ", then Amount.
        self.assertEqual(grid.column_at(0), 0)
        self.assertEqual(grid.column_at(1), 0)
        self.assertIsNone(grid.column_at(2))
        self.assertEqual(grid.column_at(5), 1)
        self.assertEqual(grid.column_at(13), 2)
        self.assertIsNone(grid.column_at(100))

    def test_row_at_skips_the_header_and_the_rule(self):
        grid = self.grid()
        grid.rows(5, 40)

        self.assertIsNone(grid.row_at(0))
        self.assertIsNone(grid.row_at(1))
        self.assertEqual(grid.row_at(2), 0)
        self.assertEqual(grid.row_at(4), 2)
        self.assertIsNone(grid.row_at(5))

    def test_marks_carry_over_to_a_new_grid_by_name(self):
        old = self.grid()
        old.toggle_column(2)
        new = TableGrid(["Name", "Amount"], [["alpha", "10"]])

        new.copy_marks(old)

        self.assertEqual(new.marked, {1})

    def test_a_mark_whose_column_is_gone_is_dropped(self):
        old = self.grid()
        old.move_column(1)
        old.toggle_column(0)
        new = TableGrid(["Name"], [["alpha"]])

        new.copy_marks(old)

        self.assertEqual(old.marked, {0})
        self.assertEqual(new.marked, set())

    def test_inherit_keeps_the_marks_and_the_anchor(self):
        old = self.grid()
        old.move_column(1)
        old.extend_column(1)
        new = TableGrid(["Id", "Name", "Amount"], [["9", "zeta", "90"]])

        new.inherit(old)

        self.assertEqual(new.marked, {1, 2})
        self.assertEqual(new.column_index, 2)

    def test_set_marks_takes_what_the_owner_keeps(self):
        grid = self.grid()

        grid.set_marks({1, 5}, 2)

        self.assertEqual(grid.marked, {1})
        self.assertEqual(grid._anchor, 2)
