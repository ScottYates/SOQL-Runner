"""Tests for the output view: scrolling, following, searching and saving."""

import csv
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from soqlrunner.outputview import OutputView

PROJECT_ROOT = Path(__file__).resolve().parent.parent
TMP_ROOT = PROJECT_ROOT / "tests" / ".tmp"


def row_text(row):
    return "".join(text for _style, text in row)


class OutputViewTest(unittest.TestCase):
    def setUp(self):
        TMP_ROOT.mkdir(parents=True, exist_ok=True)
        self._scratch = TemporaryDirectory(dir=TMP_ROOT)
        self.addCleanup(self._scratch.cleanup)
        self.tmp = Path(self._scratch.name)

    def filled(self, count=10):
        view = OutputView()
        view.append_lines([f"line {index}" for index in range(count)])
        return view

    def test_the_pane_shows_the_tail_while_it_follows(self):
        view = self.filled()

        rows = view.rows(3, 40)

        self.assertEqual([row_text(row) for row in rows], ["line 7", "line 8", "line 9"])

    def test_scrolling_up_stops_following(self):
        view = self.filled()
        view.rows(3, 40)

        view.scroll(-2)

        self.assertFalse(view.follow)
        self.assertEqual(row_text(view.rows(3, 40)[0]), "line 5")

    def test_scrolling_back_to_the_bottom_follows_again(self):
        view = self.filled()
        view.rows(3, 40)
        view.scroll(-2)

        view.scroll(10)
        view.append_lines(["line 10"])

        self.assertTrue(view.follow)
        self.assertEqual(row_text(view.rows(3, 40)[-1]), "line 10")

    def test_a_page_scroll_moves_by_the_pane_height(self):
        view = self.filled()
        view.rows(4, 40)

        view.scroll_page(-1)

        self.assertEqual(row_text(view.rows(4, 40)[0]), "line 2")

    def test_a_match_is_marked_and_the_current_match_is_reversed(self):
        view = OutputView()
        view.append_lines(["alpha", "beta"])
        view.apply_search("beta")

        rows = view.rows(2, 40)
        self.assertIn(("class:match", "beta"), rows[1])

        view.next_match()
        rows = view.rows(2, 40)
        self.assertIn(("class:reverse", "beta"), rows[1])

    def test_next_match_scrolls_the_current_match_into_view(self):
        view = self.filled(20)
        view.apply_search("line 1")
        view.rows(3, 40)

        view.next_match()

        row = view.buffer.current().line_index
        self.assertGreaterEqual(row, view.top)
        self.assertLess(row, view.top + 3)

    def test_hide_non_matching_leaves_only_matching_lines(self):
        view = OutputView()
        view.append_lines(["alpha", "beta", "gamma"])
        view.toggle_hide()

        view.apply_search("beta")

        self.assertEqual([row_text(row) for row in view.rows(3, 40)], ["beta"])

    def test_an_invalid_pattern_is_reported_and_the_old_filter_stays(self):
        view = OutputView()
        view.append_lines(["alpha", "beta"])
        view.apply_search("beta")
        view.toggle_regex()

        view.apply_search("[")

        self.assertTrue(view.error)
        self.assertEqual(
            [row_text(row) for row in view.rows(2, 40)], ["alpha", "beta"]
        )

    def test_saving_writes_every_captured_line(self):
        view = OutputView()
        view.append_lines(["alpha", "beta"])
        view.apply_search("alpha")

        view.save_to_file(self.tmp)

        self.assertTrue(view.message.startswith("saved "))
        saved = list(self.tmp.glob("soql-output-*.txt"))
        self.assertEqual(len(saved), 1)
        self.assertEqual(saved[0].read_text(encoding="utf-8"), "alpha\nbeta\n")

    def test_a_second_save_in_the_same_second_gets_a_suffix(self):
        view = OutputView()
        view.append_lines(["alpha"])

        view.save_to_file(self.tmp)
        view.save_to_file(self.tmp)

        names = sorted(path.name for path in self.tmp.glob("soql-output-*.txt"))
        self.assertEqual(len(names), 2)
        # The suffixed name sorts before the plain one, because "-" comes
        # before ".".
        self.assertTrue(any(name.endswith("-1.txt") for name in names))

    def test_a_save_that_cannot_be_written_reports_the_error(self):
        blocker = self.tmp / "blocker"
        blocker.write_text("x", encoding="utf-8")
        view = OutputView()
        view.append_lines(["alpha"])

        view.save_to_file(blocker)

        self.assertTrue(view.message.startswith("could not save"))

    def test_saving_creates_the_folder_when_it_is_missing(self):
        view = OutputView()
        view.append_lines(["one", "two"])
        folder = self.tmp / "not-there-yet"

        view.save_to_file(folder)

        saved = list(folder.glob("soql-output-*.txt"))
        self.assertEqual(len(saved), 1)
        self.assertEqual(saved[0].read_text(encoding="utf-8"), "one\ntwo\n")


JSON_RECORDS = (
    '[{"attributes": {"type": "Opportunity"}, "Id": "006", "Name": "First"},'
    ' {"Id": "007", "Name": "Second"}]'
)


class TableViewTest(unittest.TestCase):
    def setUp(self):
        TMP_ROOT.mkdir(parents=True, exist_ok=True)
        self._scratch = TemporaryDirectory(dir=TMP_ROOT)
        self.addCleanup(self._scratch.cleanup)
        self.tmp = Path(self._scratch.name)

    def filled_json(self):
        view = OutputView()
        view.append_lines([JSON_RECORDS])
        return view

    def test_the_table_shows_the_columns_and_the_rows(self):
        view = self.filled_json()

        view.toggle_table()

        self.assertTrue(view.table)
        self.assertIsNotNone(view.grid)
        rows = view.rows(6, 40)
        self.assertIn("Id", row_text(rows[0]))
        self.assertIn("006", row_text(rows[2]))
        self.assertIn("Second", row_text(rows[3]))

    def test_the_table_says_when_the_output_is_not_json(self):
        view = OutputView()
        view.append_lines(["one", "two"])

        view.toggle_table()

        self.assertFalse(view.table)
        self.assertIsNone(view.grid)
        self.assertEqual(view.message, "not a JSON list of records")

    def test_toggling_twice_goes_back_to_the_text(self):
        view = self.filled_json()

        view.toggle_table()
        view.toggle_table()

        self.assertFalse(view.table)
        self.assertIsNone(view.grid)
        self.assertIs(view.active, view.buffer)

    def test_searching_looks_at_the_whole_cell_under_the_bar(self):
        view = self.filled_json()
        view.toggle_table()
        view.select_column(1)

        view.apply_search("Second")

        self.assertEqual(view.match_count(), 1)
        self.assertEqual(view.error, "")

    def test_saving_still_writes_the_raw_output(self):
        view = self.filled_json()
        view.toggle_table()

        view.save_to_file(self.tmp)

        saved = list(self.tmp.glob("soql-output-*.txt"))
        self.assertEqual(len(saved), 1)
        self.assertEqual(saved[0].read_text(encoding="utf-8"), JSON_RECORDS + "\n")


WIDE_JSON = (
    '[{"Id": "0063k00000vxnbmBAD",'
    ' "Name": "ISI - 12/31/2003 - TESTING Center, Inc."}]'
)


class HomeEndTest(unittest.TestCase):
    def filled(self, count=10):
        view = OutputView()
        view.append_lines([f"line {index}" for index in range(count)])
        view.rows(3, 40)
        return view

    def test_home_goes_to_the_first_line_and_stops_following(self):
        view = self.filled()

        view.scroll_home()

        self.assertFalse(view.follow)
        self.assertEqual(row_text(view.rows(3, 40)[0]), "line 0")

    def test_end_goes_to_the_last_page_and_follows_again(self):
        view = self.filled()
        view.scroll_home()

        view.scroll_end()

        self.assertTrue(view.follow)
        self.assertEqual(row_text(view.rows(3, 40)[-1]), "line 9")

    def test_home_holds_while_more_output_arrives(self):
        view = self.filled()
        view.scroll_home()

        view.append_lines(["line 10"])

        self.assertEqual(row_text(view.rows(3, 40)[0]), "line 0")


MANY_RECORDS = "[" + ", ".join(
    '{"Id": "%03d", "Name": "row %d"}' % (index, index) for index in range(20)
) + "]"


class TableHeaderTest(unittest.TestCase):
    """The column names and the rule stay at the top while the rows scroll."""

    HEIGHT = 6
    WIDTH = 40

    def table_view(self):
        view = OutputView()
        view.append_lines([MANY_RECORDS])
        view.toggle_table()
        view.rows(self.HEIGHT, self.WIDTH)
        return view

    def texts(self, view):
        return [row_text(row) for row in view.rows(self.HEIGHT, self.WIDTH)]

    def test_the_header_and_rule_are_the_first_two_rows(self):
        view = self.table_view()

        rows = self.texts(view)

        self.assertIn("Id", rows[0])
        self.assertIn("Name", rows[0])
        self.assertTrue(set(rows[1]) <= set("-+"))
        self.assertIn("000", rows[2])

    def test_the_header_stays_while_the_bar_moves_down(self):
        view = self.table_view()

        view.select_row(15)

        rows = self.texts(view)
        self.assertIn("Id", rows[0])
        self.assertIn("015", rows[-1])

    def test_the_header_row_is_bold_and_the_rows_are_not(self):
        view = self.table_view()

        rows = view.rows(self.HEIGHT, self.WIDTH)

        self.assertTrue(all("class:table.header" in style for style, _text in rows[0]))
        self.assertTrue(
            all("class:table.header" not in style for style, _text in rows[1])
        )
        self.assertTrue(
            all("class:table.header" not in style for style, _text in rows[2])
        )

    def test_a_page_moves_the_bar_a_screen_of_rows(self):
        view = self.table_view()

        view.select_page(1)

        self.assertEqual(view.grid.row_index, 4)

    def test_hide_leaves_only_the_rows_with_a_match(self):
        view = self.table_view()
        view.select_column(1)
        view.toggle_hide()

        view.apply_search("row 1")

        rows = self.texts(view)
        self.assertIn("Id", rows[0])
        self.assertIn("row 1", rows[2])


CSV_RECORDS = (
    '[{"attributes": {"type": "Opportunity"}, "Id": "006", "Name": "First, Inc."},'
    ' {"Id": "007", "Name": "Second"}]'
)


class TableCsvTest(unittest.TestCase):
    """The CSV holds the column names and the rows the pane is showing."""

    def setUp(self):
        TMP_ROOT.mkdir(parents=True, exist_ok=True)
        self._scratch = TemporaryDirectory(dir=TMP_ROOT)
        self.addCleanup(self._scratch.cleanup)
        self.tmp = Path(self._scratch.name)

    def view(self):
        view = OutputView()
        view.append_lines([CSV_RECORDS])
        return view

    def saved(self, folder):
        files = list(folder.glob("soql-output-*.csv"))
        self.assertEqual(len(files), 1)
        return files[0]

    def rows_of(self, path):
        with path.open(encoding="utf-8-sig", newline="") as handle:
            return list(csv.reader(handle))

    def test_the_csv_holds_the_column_names_and_every_record(self):
        view = self.view()

        view.save_table_csv(self.tmp)

        self.assertTrue(view.message.startswith("saved "))
        self.assertEqual(
            self.rows_of(self.saved(self.tmp)),
            [["Id", "Name"], ["006", "First, Inc."], ["007", "Second"]],
        )

    def test_the_csv_starts_with_a_bom(self):
        view = self.view()

        view.save_table_csv(self.tmp)

        self.assertTrue(self.saved(self.tmp).read_bytes().startswith(b"\xef\xbb\xbf"))

    def test_a_cell_with_a_comma_is_quoted(self):
        view = self.view()

        view.save_table_csv(self.tmp)

        text = self.saved(self.tmp).read_text(encoding="utf-8-sig")
        self.assertIn('"First, Inc."', text)

    def test_only_the_shown_rows_are_written_when_hide_is_on(self):
        view = self.view()
        view.toggle_hide()
        view.apply_search("Second")

        view.save_table_csv(self.tmp)

        self.assertEqual(
            self.rows_of(self.saved(self.tmp)),
            [["Id", "Name"], ["007", "Second"]],
        )

    def test_every_row_is_written_when_nothing_is_hidden(self):
        view = self.view()
        view.apply_search("Second")

        view.save_table_csv(self.tmp)

        self.assertEqual(
            self.rows_of(self.saved(self.tmp)),
            [["Id", "Name"], ["006", "First, Inc."], ["007", "Second"]],
        )

    def test_the_search_flags_in_force_are_used(self):
        view = self.view()
        view.toggle_hide()
        view.toggle_match_case()
        view.apply_search("second")

        view.save_table_csv(self.tmp)

        self.assertEqual(self.rows_of(self.saved(self.tmp)), [["Id", "Name"]])

    def test_the_csv_works_while_the_table_is_on(self):
        view = self.view()
        view.toggle_table()

        view.save_table_csv(self.tmp)

        self.assertEqual(
            self.rows_of(self.saved(self.tmp)),
            [["Id", "Name"], ["006", "First, Inc."], ["007", "Second"]],
        )

    def test_output_that_is_not_json_writes_nothing(self):
        view = OutputView()
        view.append_lines(["one", "two"])

        view.save_table_csv(self.tmp)

        self.assertEqual(list(self.tmp.glob("soql-output-*")), [])
        self.assertEqual(view.message, "not a JSON list of records")

    def test_the_csv_goes_into_a_folder_that_is_created(self):
        view = self.view()
        folder = self.tmp / "not-there-yet"

        view.save_table_csv(folder)

        self.assertEqual(len(list(folder.glob("soql-output-*.csv"))), 1)

    def test_a_capped_cell_is_written_in_full(self):
        view = OutputView()
        view.append_lines(['[{"Name": "%s"}]' % ("x" * 100)])
        view.toggle_table()

        view.save_table_csv(self.tmp)

        self.assertEqual(
            self.rows_of(self.saved(self.tmp)), [["Name"], ["x" * 100]]
        )

    def test_a_needle_that_only_spans_two_cells_hides_the_row(self):
        # The pane searches the cells, so a needle that runs across the gap
        # between two of them matches nothing and the row is not shown.
        view = OutputView()
        view.append_lines(['[{"A": "ab", "B": "cd"}]'])
        view.toggle_hide()

        view.apply_search("b | c")

        view.save_table_csv(self.tmp)

        self.assertEqual(self.rows_of(self.saved(self.tmp)), [["A", "B"]])


class PositionTest(unittest.TestCase):
    """Where the pane is, as the border shows it."""

    def filled(self, count=100):
        view = OutputView()
        view.append_lines([f"line {index}" for index in range(count)])
        view.rows(10, 40)
        return view

    def test_the_tail_reads_as_following(self):
        view = self.filled()

        spot = view.position()

        self.assertEqual((spot.first, spot.last, spot.total), (91, 100, 100))
        self.assertEqual(spot.percent, 100)
        self.assertEqual(spot.where, "following")
        self.assertEqual(spot.columns, 0)

    def test_the_top_reads_as_top(self):
        view = self.filled()
        view.scroll_home()

        spot = view.position()

        self.assertEqual((spot.first, spot.last, spot.total), (1, 10, 100))
        self.assertEqual(spot.percent, 10)
        self.assertEqual(spot.where, "top")

    def test_the_middle_has_no_word(self):
        view = self.filled()
        view.scroll_home()
        view.scroll(20)

        spot = view.position()

        self.assertEqual((spot.first, spot.last), (21, 30))
        self.assertEqual(spot.percent, 30)
        self.assertEqual(spot.where, "")

    def test_the_last_page_reads_as_bottom_when_it_is_not_following(self):
        view = self.filled()
        view.apply_search("line 99")
        view.rows(10, 40)
        view.next_match()

        spot = view.position()

        self.assertEqual((spot.first, spot.last), (91, 100))
        self.assertEqual(spot.where, "bottom")

    def test_the_total_counts_the_shown_rows(self):
        view = OutputView()
        view.append_lines(["alpha", "beta", "gamma"])
        view.toggle_hide()
        view.apply_search("alpha")
        view.rows(10, 40)

        spot = view.position()

        self.assertEqual((spot.first, spot.last, spot.total), (1, 1, 1))
        self.assertEqual(spot.percent, 100)

    def test_the_table_counts_data_rows_only(self):
        view = OutputView()
        view.append_lines([MANY_RECORDS])
        view.toggle_table()
        view.rows(6, 40)

        spot = view.position()

        self.assertEqual((spot.first, spot.last, spot.total), (1, 4, 20))
        self.assertEqual(
            (spot.first_column, spot.last_column, spot.columns), (1, 2, 2)
        )

    def test_the_text_view_reports_no_columns(self):
        view = OutputView()
        view.append_lines([WIDE_JSON])
        view.rows(5, 20)

        spot = view.position()

        self.assertEqual(
            (spot.first_column, spot.last_column, spot.columns), (0, 0, 0)
        )

    def test_an_empty_output_has_no_rows(self):
        view = OutputView()
        view.rows(10, 40)

        spot = view.position()

        self.assertEqual((spot.first, spot.last, spot.total), (0, 0, 0))
        self.assertEqual(spot.percent, 0)


class TableSelectionTest(unittest.TestCase):
    """The bar is moved through the view, and the grid is rebuilt as output arrives."""

    def view(self):
        view = OutputView()
        view.append_lines([MANY_RECORDS])
        view.toggle_table()
        view.rows(6, 40)
        return view

    def test_the_bar_moves_through_the_view(self):
        view = self.view()

        view.select_row(1)
        view.select_column(1)

        self.assertEqual((view.grid.row_index, view.grid.column_index), (1, 1))

    def test_selecting_does_nothing_in_the_text_view(self):
        view = OutputView()
        view.append_lines(["one", "two"])

        view.select_row(1)
        view.select_column(1)
        view.select_page(1)
        view.select_column_edge(True)

        self.assertIsNone(view.grid)

    def test_the_bar_jumps_to_the_first_and_last_row(self):
        view = self.view()

        view.select_column(1)
        view.select_row_edge(True)

        self.assertEqual((view.grid.row_index, view.grid.column_index), (19, 1))

        view.select_row_edge(False)

        self.assertEqual((view.grid.row_index, view.grid.column_index), (0, 1))

    def test_jumping_rows_does_nothing_in_the_text_view(self):
        view = OutputView()
        view.append_lines(["one", "two"])

        view.select_row_edge(True)

        self.assertIsNone(view.grid)

    def test_more_output_keeps_the_bar(self):
        view = OutputView()
        view.append_lines(['[{"Id": "1"}, {"Id": "2"}]'])
        view.toggle_table()
        view.select_row(1)

        view.append_lines(['[{"Id": "1"}, {"Id": "2"}, {"Id": "3"}]'])

        self.assertTrue(view.table)
        self.assertEqual(view.grid.row_index, 1)

    def test_more_output_that_is_not_json_leaves_the_table_on(self):
        view = OutputView()
        view.append_lines(['[{"Id": "1"}]'])
        view.toggle_table()

        view.append_lines(["[exit code 0]"])

        self.assertTrue(view.table)
        self.assertEqual(view.grid.row_count, 1)

    def test_there_is_no_cell_to_open_in_the_text_view(self):
        view = OutputView()
        view.append_lines(["one", "two"])

        self.assertIsNone(view.selected_cell())


class TableWidthTest(unittest.TestCase):
    def view(self):
        view = OutputView()
        view.append_lines([JSON_RECORDS])
        view.toggle_table()
        view.rows(6, 40)
        return view

    def test_the_three_methods_change_the_column_under_the_bar(self):
        view = self.view()
        view.select_column(1)

        view.grow_column()
        self.assertIn("Name", view.grid.manual_widths())

        view.reset_column()
        self.assertNotIn("Name", view.grid.manual_widths())

        view.shrink_column()
        self.assertIn("Name", view.grid.manual_widths())

    def test_the_manual_widths_carry_over_when_more_output_arrives(self):
        view = self.view()
        view.grow_column()

        view.append_lines(
            ['[{"Id": "006", "Name": "First"}, {"Id": "007", "Name": "Second"}]']
        )

        self.assertIn("Id", view.grid.manual_widths())
        self.assertIs(view.widths, view.grid.manual_widths())

    def test_the_widths_of_other_columns_are_kept(self):
        view = self.view()
        view.widths["Other"] = 9

        view.grow_column()

        self.assertIn("Other", view.widths)

    def test_the_methods_do_nothing_in_the_text_view(self):
        view = OutputView()
        view.append_lines(["one", "two"])

        view.grow_column()
        view.shrink_column()
        view.reset_column()

        self.assertIsNone(view.grid)

class BooleanFilterTest(unittest.TestCase):
    RECORDS = [
        '[{"Id": "1", "Name": "a", "Active": true},',
        ' {"Id": "2", "Name": "b", "Active": false},',
        ' {"Id": "3", "Name": "c", "Active": true}]',
    ]

    def setUp(self):
        TMP_ROOT.mkdir(parents=True, exist_ok=True)
        self._scratch = TemporaryDirectory(dir=TMP_ROOT)
        self.addCleanup(self._scratch.cleanup)
        self.tmp = Path(self._scratch.name)

    def view(self):
        view = OutputView()
        view.append_lines(self.RECORDS)
        view.toggle_table()
        return view

    def test_a_filter_shows_only_the_rows_that_pass(self):
        view = self.view()
        view.select_column(2)

        view.cycle_filter()

        self.assertEqual(view.grid.shown_rows(), [0, 2])
        self.assertEqual(view.message, "Active = true")

    def test_the_message_says_when_the_column_is_not_true_false(self):
        view = self.view()

        view.cycle_filter()

        self.assertEqual(view.message, "not a true/false column")
        self.assertEqual(view.filters, {})

    def test_a_filter_survives_more_output(self):
        view = self.view()
        view.select_column(2)
        view.cycle_filter()

        view.append_lines(["done"])

        self.assertEqual(view.filters, {"Active": "true"})
        self.assertEqual(view.grid.shown_rows(), [0, 2])

    def test_a_filter_survives_turning_the_table_off_and_on(self):
        view = self.view()
        view.select_column(2)
        view.cycle_filter()

        view.toggle_table()
        view.toggle_table()

        self.assertEqual(view.filters, {"Active": "true"})
        self.assertEqual(view.grid.shown_rows(), [0, 2])

    def test_a_filter_whose_column_has_gone_is_dropped_on_a_rebuild(self):
        view = self.view()
        view.filters["Gone"] = "true"

        view.append_lines(["done"])

        self.assertEqual(view.filters, {})

    def test_clearing_the_filters_says_what_happened(self):
        view = self.view()
        view.select_column(2)
        view.cycle_filter()

        view.clear_filters()

        self.assertEqual(view.filters, {})
        self.assertEqual(view.message, "filters cleared")

        view.clear_filters()

        self.assertEqual(view.message, "no filters to clear")

    def test_the_summary_names_every_filter(self):
        view = self.view()
        view.select_column(2)
        view.cycle_filter()

        self.assertEqual(view.filter_summary(), "Active=true")

    def test_the_csv_holds_the_rows_the_pane_shows(self):
        view = self.view()
        view.select_column(2)
        view.cycle_filter()

        view.save_table_csv(self.tmp)

        path = next(self.tmp.glob("soql-output-*.csv"))
        with path.open(encoding="utf-8-sig", newline="") as handle:
            rows = list(csv.reader(handle))
        self.assertEqual(
            rows,
            [
                ["Id", "Name", "Active"],
                ["1", "a", "True"],
                ["3", "c", "True"],
            ],
        )


class NonAsciiRowsTest(unittest.TestCase):
    RECORDS = [
        '[{"Id": "1", "Name": "plain"},',
        ' {"Id": "2", "Name": "café"},',
        ' {"Id": "3", "Name": "other"}]',
    ]

    def setUp(self):
        TMP_ROOT.mkdir(parents=True, exist_ok=True)
        self._scratch = TemporaryDirectory(dir=TMP_ROOT)
        self.addCleanup(self._scratch.cleanup)
        self.tmp = Path(self._scratch.name)

    def view(self):
        view = OutputView()
        view.append_lines(self.RECORDS)
        view.toggle_table()
        return view

    def test_it_is_off_to_begin_with(self):
        view = self.view()

        self.assertFalse(view.non_ascii_only)
        self.assertEqual(view.grid.shown_rows(), [0, 1, 2])

    def test_toggling_keeps_only_the_rows_with_a_non_ascii_value(self):
        view = self.view()

        view.toggle_non_ascii()

        self.assertTrue(view.non_ascii_only)
        self.assertEqual(view.grid.shown_rows(), [1])
        self.assertEqual(view.message, "non-ASCII rows only")

    def test_toggling_again_puts_every_row_back(self):
        view = self.view()
        view.toggle_non_ascii()

        view.toggle_non_ascii()

        self.assertFalse(view.non_ascii_only)
        self.assertEqual(view.grid.shown_rows(), [0, 1, 2])
        self.assertEqual(view.message, "all rows")

    def test_the_note_says_when_no_row_is_left(self):
        view = OutputView()
        view.append_lines(['[{"Id": "1", "Name": "plain"}]'])
        view.toggle_table()

        view.toggle_non_ascii()

        self.assertEqual(view.grid.shown_rows(), [])
        self.assertEqual(view.message, "no row holds a non-ASCII character")

    def test_it_survives_more_output(self):
        view = self.view()
        view.toggle_non_ascii()

        view.append_lines(["done"])

        self.assertTrue(view.non_ascii_only)
        self.assertEqual(view.grid.shown_rows(), [1])

    def test_it_survives_turning_the_table_off_and_on(self):
        view = self.view()
        view.toggle_non_ascii()

        view.toggle_table()
        view.toggle_table()

        self.assertTrue(view.non_ascii_only)
        self.assertEqual(view.grid.shown_rows(), [1])

    def test_the_export_holds_only_the_rows_left(self):
        view = self.view()
        view.toggle_non_ascii()

        columns, rows = view.export_table()

        self.assertEqual(columns, ["Id", "Name"])
        self.assertEqual(rows, [["2", "café"]])


class ExportTableTest(unittest.TestCase):
    RECORDS = [
        '[{"Id": "1", "Name": "a", "Active": true},',
        ' {"Id": "2", "Name": "b", "Active": false},',
        ' {"Id": "3", "Name": "c", "Active": true}]',
    ]

    def view(self):
        view = OutputView()
        view.append_lines(self.RECORDS)
        view.toggle_table()
        return view

    def test_the_columns_and_every_row(self):
        view = self.view()

        columns, rows = view.export_table()

        self.assertEqual(columns, ["Id", "Name", "Active"])
        self.assertEqual(len(rows), 3)
        self.assertEqual(rows[0], ["1", "a", "True"])

    def test_a_hiding_search_leaves_only_the_matching_rows(self):
        view = self.view()
        view.select_column(1)
        view.apply_search("b")
        view.toggle_hide()

        _columns, rows = view.export_table()

        self.assertEqual(rows, [["2", "b", "False"]])

    def test_a_true_false_filter_leaves_only_the_rows_that_pass(self):
        view = self.view()
        view.select_column(2)
        view.cycle_filter()

        _columns, rows = view.export_table()

        self.assertEqual([row[0] for row in rows], ["1", "3"])

    def test_output_that_is_not_a_table_gives_nothing(self):
        view = OutputView()
        view.append_lines(["one", "two"])

        self.assertIsNone(view.export_table())


class SortTest(unittest.TestCase):
    RECORDS = [
        '[{"Id": "1", "Name": "b"},',
        ' {"Id": "2", "Name": "a"},',
        ' {"Id": "3", "Name": "c"}]',
    ]

    def view(self):
        view = OutputView()
        view.append_lines(self.RECORDS)
        view.toggle_table()
        # The bar starts on Id; these tests sort by Name.
        view.select_column(1)
        return view

    def test_the_message_names_the_column_and_the_state(self):
        view = self.view()

        view.cycle_sort()

        self.assertEqual(view.message, "Name sorted ascending")
        self.assertEqual((view.sort_column, view.sort_descending), ("Name", False))

        view.cycle_sort()

        self.assertEqual(view.message, "Name sorted descending")

        view.cycle_sort()

        self.assertEqual(view.message, "Name unsorted")
        self.assertIsNone(view.sort_column)

    def test_the_rows_come_out_in_the_sorted_order(self):
        view = self.view()

        view.cycle_sort()

        self.assertEqual(view.grid.shown_rows(), [1, 0, 2])

    def test_the_summary_names_the_sort(self):
        view = self.view()

        self.assertEqual(view.sort_summary(), "")

        view.cycle_sort()

        self.assertEqual(view.sort_summary(), "sorted Name asc")

        view.cycle_sort()

        self.assertEqual(view.sort_summary(), "sorted Name desc")

    def test_the_sort_survives_more_output(self):
        view = self.view()
        view.cycle_sort()

        view.append_lines(["done"])

        self.assertEqual(view.sort_column, "Name")
        self.assertEqual(view.grid.shown_rows(), [1, 0, 2])

    def test_the_sort_survives_turning_the_table_off_and_on(self):
        view = self.view()
        view.cycle_sort()

        view.toggle_table()
        view.toggle_table()

        self.assertEqual(view.sort_column, "Name")
        self.assertEqual(view.grid.shown_rows(), [1, 0, 2])

    def test_a_sort_whose_column_has_gone_is_dropped_on_a_rebuild(self):
        view = self.view()
        view.sort_column = "Gone"

        view.append_lines(["done"])

        self.assertIsNone(view.sort_column)
        self.assertEqual(view.grid.shown_rows(), [0, 1, 2])

    def test_the_export_follows_the_sort(self):
        view = self.view()
        view.cycle_sort()

        _columns, rows = view.export_table()

        self.assertEqual([row[1] for row in rows], ["a", "b", "c"])
class SearchScopeTest(unittest.TestCase):
    """The output table searches the column the bar is on, or every column."""

    RECORDS = '[{"Id": "1", "Name": "alpha"}, {"Id": "2", "Name": "beta"}]'

    def view(self):
        view = OutputView()
        view.append_lines([self.RECORDS])
        view.toggle_table()
        return view

    def test_the_scope_starts_on_the_column_of_the_bar(self):
        view = self.view()

        self.assertFalse(view.search_all_columns)

    def test_only_the_column_of_the_bar_is_searched(self):
        view = self.view()
        view.select_column(1)

        view.apply_search("alpha")

        self.assertEqual(view.match_count(), 1)

        view.select_column(-1)

        self.assertEqual(view.match_count(), 0)

    def test_toggling_the_scope_searches_every_column(self):
        view = self.view()

        view.toggle_search_scope()
        view.apply_search("alpha")

        self.assertTrue(view.search_all_columns)
        self.assertEqual(view.match_count(), 1)

    def test_the_scope_survives_more_output(self):
        view = self.view()
        view.toggle_search_scope()

        view.append_lines([self.RECORDS])

        self.assertTrue(view.grid.all_columns)

    def test_the_export_follows_the_column_of_the_bar(self):
        view = self.view()
        view.select_column(1)
        view.apply_search("alpha")
        view.toggle_hide()

        _columns, rows = view.export_table()

        self.assertEqual(rows, [["1", "alpha"]])

    def test_the_export_searches_every_column_with_the_table_off(self):
        view = OutputView()
        view.append_lines([self.RECORDS])
        view.toggle_hide()
        view.apply_search("alpha")

        _columns, rows = view.export_table()

        self.assertEqual(rows, [["1", "alpha"]])


class ViewCycleTest(unittest.TestCase):
    """F5 goes raw, formatted, table, raw."""

    def test_the_cycle_goes_raw_formatted_table_raw(self):
        view = OutputView()
        view.append_lines(['[{"Id": "1", "Name": "a"}]'])

        self.assertEqual(view.view_name(), "raw")
        view.toggle_view()
        self.assertEqual(view.view_name(), "formatted")
        view.toggle_view()
        self.assertEqual(view.view_name(), "table")
        view.toggle_view()
        self.assertEqual(view.view_name(), "raw")

    def test_the_formatted_view_draws_the_laid_out_text(self):
        view = OutputView()
        view.append_lines(['{"Id": "006", "Name": "First"}'])

        view.toggle_view()

        rows = [row_text(row) for row in view.rows(10, 80)]

        self.assertEqual(rows[1], '  "Id":   "006",')

    def test_the_search_runs_over_the_formatted_text(self):
        view = OutputView()
        view.append_lines(['{"Id": "006", "Name": "First"}'])
        view.toggle_view()

        view.apply_search("First")

        self.assertEqual(view.match_count(), 1)
        self.assertEqual(view.error, "")

    def test_output_that_is_not_json_skips_the_table_and_says_so(self):
        view = OutputView()
        view.append_lines(["one", "two"])
        view.toggle_view()

        view.toggle_view()

        self.assertEqual(view.view_name(), "raw")
        self.assertEqual(view.message, "not a JSON list of records")

    def test_more_output_reaches_the_formatted_view(self):
        view = OutputView()
        view.append_lines(['{"Id": "1"}'])
        view.toggle_view()

        view.append_lines(['{"Name": "two"}'])

        rows = [row_text(row) for row in view.rows(10, 80)]

        self.assertIn('  "Name": "two"', rows)