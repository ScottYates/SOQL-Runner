"""Tests for the output view: scrolling, following, searching and saving."""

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
