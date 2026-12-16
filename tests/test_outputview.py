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
        lines = view.active.lines()
        self.assertEqual([name.strip() for name in lines[0].split("|")], ["Id", "Name"])
        self.assertIn("006", lines[2])
        self.assertIn("Second", lines[3])

    def test_the_table_says_when_the_output_is_not_json(self):
        view = OutputView()
        view.append_lines(["one", "two"])

        view.toggle_table()

        self.assertFalse(view.table)
        self.assertEqual(view.message, "not a JSON list of records")

    def test_toggling_twice_goes_back_to_the_text(self):
        view = self.filled_json()

        view.toggle_table()
        view.toggle_table()

        self.assertFalse(view.table)
        self.assertIs(view.active, view.buffer)

    def test_searching_looks_at_the_table_lines(self):
        view = self.filled_json()
        view.toggle_table()

        view.apply_search("Second")

        self.assertEqual([match.line_index for match in view.active.matches()], [3])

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


class TableSideScrollTest(unittest.TestCase):
    def wide_view(self, width=20):
        view = OutputView()
        view.append_lines([WIDE_JSON])
        view.toggle_table()
        view.rows(5, width)
        return view

    def test_the_table_scrolls_sideways(self):
        view = self.wide_view()

        view.scroll_side(8)

        self.assertEqual(view.left, 8)
        self.assertEqual(
            row_text(view.rows(5, 20)[0]), view.active.lines()[0][8:28]
        )

    def test_side_scrolling_stops_at_both_edges(self):
        view = self.wide_view()

        view.scroll_side(-100)
        self.assertEqual(view.left, 0)

        view.scroll_side(1000)
        self.assertEqual(view.left, view.active.widest_line() - 20)

    def test_side_scrolling_does_nothing_in_text_mode(self):
        view = OutputView()
        view.append_lines([WIDE_JSON])
        view.rows(5, 20)

        view.scroll_side(8)

        self.assertEqual(view.left, 0)

    def test_leaving_the_table_puts_the_side_scroll_back(self):
        view = self.wide_view()
        view.scroll_side(8)

        view.toggle_table()

        self.assertEqual(view.left, 0)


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

    def test_the_header_and_rule_are_the_first_two_rows_at_the_top(self):
        view = self.table_view()
        view.scroll_home()

        rows = self.texts(view)

        self.assertEqual(rows[0], view.active.line(0))
        self.assertEqual(rows[1], view.active.line(1))
        self.assertIn("000", rows[2])

    def test_the_header_and_rule_stay_while_the_rows_are_scrolled(self):
        view = self.table_view()
        view.scroll_home()
        view.scroll(5)

        rows = self.texts(view)

        self.assertEqual(rows[0], view.active.line(0))
        self.assertEqual(rows[1], view.active.line(1))
        self.assertIn("005", rows[2])

    def test_the_header_and_rule_stay_at_the_bottom(self):
        view = self.table_view()
        view.scroll_end()

        rows = self.texts(view)

        self.assertEqual(rows[0], view.active.line(0))
        self.assertEqual(rows[1], view.active.line(1))
        self.assertIn("016", rows[2])
        self.assertIn("019", rows[-1])

    def test_a_page_scroll_moves_by_the_data_height(self):
        view = self.table_view()
        view.scroll_home()

        view.scroll_page(1)

        self.assertIn("004", self.texts(view)[2])

    def test_the_header_moves_sideways_with_the_rows(self):
        view = OutputView()
        view.append_lines([WIDE_JSON])
        view.toggle_table()
        view.rows(5, 20)

        view.scroll_side(8)

        rows = [row_text(row) for row in view.rows(5, 20)]
        self.assertEqual(rows[0], view.active.line(0)[8:28])
        self.assertEqual(rows[1], view.active.line(1)[8:28])
        self.assertEqual(rows[2], view.active.line(2)[8:28])

    def test_the_header_stays_when_hide_leaves_it_out(self):
        view = self.table_view()
        view.toggle_hide()

        view.apply_search("row 1")

        rows = self.texts(view)
        self.assertEqual(rows[0], view.active.line(0))
        self.assertEqual(rows[1], view.active.line(1))
        self.assertIn("row 1", rows[2])

    def test_the_header_row_is_bold_and_the_rows_are_not(self):
        view = self.table_view()
        view.scroll_home()

        rows = view.rows(self.HEIGHT, self.WIDTH)

        self.assertTrue(all("class:table.header" in style for style, _text in rows[0]))
        self.assertTrue(
            all("class:table.header" not in style for style, _text in rows[1])
        )
        self.assertTrue(
            all("class:table.header" not in style for style, _text in rows[2])
        )

    def test_next_match_reveals_a_data_row_in_the_table(self):
        view = self.table_view()
        view.apply_search("row 19")
        view.rows(self.HEIGHT, self.WIDTH)

        view.next_match()

        self.assertIsNotNone(view.active.current())
        self.assertIn("019", self.texts(view)[-1])

    def test_a_match_in_the_locked_header_does_not_scroll(self):
        view = self.table_view()
        view.apply_search("Name")
        view.rows(self.HEIGHT, self.WIDTH)
        view.scroll(3)

        view.next_match()

        self.assertEqual(view.active.current().line_index, 0)
        self.assertEqual(view.top, 3)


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
        self.assertEqual(spot.left, 0)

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
        view.scroll_home()

        spot = view.position()

        self.assertEqual((spot.first, spot.last, spot.total), (1, 4, 20))
        self.assertEqual(spot.where, "top")

    def test_the_table_reports_the_sideways_offset(self):
        view = OutputView()
        view.append_lines([WIDE_JSON])
        view.toggle_table()
        view.rows(5, 20)
        view.scroll_side(8)

        spot = view.position()

        self.assertEqual(spot.left, 8)
        self.assertEqual(spot.total, 1)

    def test_the_text_view_reports_no_sideways_offset(self):
        view = OutputView()
        view.append_lines([WIDE_JSON])
        view.rows(5, 20)

        self.assertEqual(view.position().left, 0)

    def test_an_empty_output_has_no_rows(self):
        view = OutputView()
        view.rows(10, 40)

        spot = view.position()

        self.assertEqual((spot.first, spot.last, spot.total), (0, 0, 0))
        self.assertEqual(spot.percent, 0)
