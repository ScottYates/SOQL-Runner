"""Tests for the per-login query history."""

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

from soqlrunner import history

PROJECT_ROOT = Path(__file__).resolve().parent.parent
TMP_ROOT = PROJECT_ROOT / "tests" / ".tmp"


class HistoryTestCase(unittest.TestCase):
    def setUp(self):
        TMP_ROOT.mkdir(parents=True, exist_ok=True)
        self._scratch = TemporaryDirectory(dir=TMP_ROOT)
        self.addCleanup(self._scratch.cleanup)
        self.tmp = Path(self._scratch.name)
        self.path = self.tmp / "query-history.ini"


class AddAndListTest(HistoryTestCase):
    def test_queries_are_kept_per_login(self):
        store = history.History(self.path, limit=10)

        store.add("a@b.com", "SELECT 1")
        store.add("c@d.com", "SELECT 2")

        self.assertEqual(store.queries("a@b.com"), ["SELECT 1"])
        self.assertEqual(store.queries("c@d.com"), ["SELECT 2"])
        self.assertEqual(store.queries("nobody"), [])

    def test_the_oldest_query_comes_first(self):
        store = history.History(self.path, limit=10)

        store.add("a@b.com", "first")
        store.add("a@b.com", "second")

        self.assertEqual(store.queries("a@b.com"), ["first", "second"])

    def test_the_limit_drops_the_oldest(self):
        store = history.History(self.path, limit=2)

        for query in ("one", "two", "three"):
            store.add("a@b.com", query)

        self.assertEqual(store.queries("a@b.com"), ["two", "three"])

    def test_a_limit_of_zero_keeps_nothing(self):
        store = history.History(self.path, limit=0)

        store.add("a@b.com", "one")

        self.assertEqual(store.queries("a@b.com"), [])

    def test_clear_removes_only_that_login(self):
        store = history.History(self.path, limit=10)
        store.add("a@b.com", "one")
        store.add("c@d.com", "two")

        store.clear("a@b.com")

        self.assertEqual(store.queries("a@b.com"), [])
        self.assertEqual(store.queries("c@d.com"), ["two"])


class SaveAndLoadTest(HistoryTestCase):
    def test_queries_survive_a_round_trip(self):
        store = history.History(self.path, limit=10)
        store.add("Scott@Example.com", "SELECT Id\nFROM Account")
        store.add("Scott@Example.com", "SELECT Name FROM Contact WHERE x LIKE '%y%'")
        store.add("Scott@Example.com", "SELECT # FROM Thing")

        store.save()
        reloaded = history.History(self.path, limit=10)
        reloaded.load()

        self.assertEqual(
            reloaded.queries("Scott@Example.com"),
            [
                "SELECT Id\nFROM Account",
                "SELECT Name FROM Contact WHERE x LIKE '%y%'",
                "SELECT # FROM Thing",
            ],
        )

    def test_the_login_name_keeps_its_case(self):
        store = history.History(self.path, limit=10)
        store.add("Scott@Example.com", "SELECT 1")

        store.save()
        reloaded = history.History(self.path, limit=10)
        reloaded.load()

        self.assertEqual(reloaded.queries("Scott@Example.com"), ["SELECT 1"])
        self.assertEqual(reloaded.queries("scott@example.com"), [])

    def test_logins_called_default_and_default_login_both_survive(self):
        store = history.History(self.path, limit=10)
        store.add("DEFAULT", "SELECT 1")
        store.add("default-login", "SELECT 2")

        store.save()
        reloaded = history.History(self.path, limit=10)
        reloaded.load()

        self.assertEqual(reloaded.queries("DEFAULT"), ["SELECT 1"])
        self.assertEqual(reloaded.queries("default-login"), ["SELECT 2"])

    def test_two_logins_round_trip_through_one_file(self):
        store = history.History(self.path, limit=10)
        store.add("a@b.com", "SELECT 1")
        store.add("c@d.com", "SELECT 2")

        store.save()
        reloaded = history.History(self.path, limit=10)
        reloaded.load()

        self.assertEqual(reloaded.queries("a@b.com"), ["SELECT 1"])
        self.assertEqual(reloaded.queries("c@d.com"), ["SELECT 2"])

    def test_the_limit_also_applies_when_loading(self):
        store = history.History(self.path, limit=10)
        for query in ("one", "two", "three"):
            store.add("a@b.com", query)
        store.save()

        reloaded = history.History(self.path, limit=2)
        reloaded.load()

        self.assertEqual(reloaded.queries("a@b.com"), ["two", "three"])

    def test_a_limit_of_zero_keeps_nothing_when_loading(self):
        store = history.History(self.path, limit=10)
        store.add("a@b.com", "SELECT 1")
        store.save()

        reloaded = history.History(self.path, limit=0)
        reloaded.load()

        self.assertEqual(reloaded.queries("a@b.com"), [])

    def test_a_missing_file_loads_as_empty(self):
        store = history.History(self.tmp / "nothing.ini", limit=10)

        store.load()

        self.assertEqual(store.queries("a@b.com"), [])

    def test_a_failed_write_leaves_the_saved_file_alone(self):
        store = history.History(self.path, limit=10)
        store.add("a@b.com", "SELECT 1")
        store.save()
        before = self.path.read_text(encoding="utf-8")
        store.add("a@b.com", "SELECT 2")

        with mock.patch.object(history.os, "replace", side_effect=OSError("disk full")):
            with self.assertRaises(OSError):
                store.save()

        self.assertEqual(self.path.read_text(encoding="utf-8"), before)
        self.assertFalse(self.path.with_name(self.path.name + ".tmp").exists())

    def test_an_unreadable_file_raises(self):
        self.path.write_text("this is not an ini file\n", encoding="utf-8")
        store = history.History(self.path, limit=10)

        with self.assertRaises(history.HistoryError):
            store.load()

    def test_a_default_section_does_not_leak_into_other_logins(self):
        self.path.write_text(
            "[DEFAULT]\nq = shared\n\n[a@b.com]\n1 = SELECT 1\n", encoding="utf-8"
        )
        store = history.History(self.path, limit=10)

        store.load()

        self.assertEqual(store.queries("a@b.com"), ["SELECT 1"])


class EscapeTest(unittest.TestCase):
    def test_a_query_is_flattened_onto_one_line(self):
        self.assertEqual(history.encode_query("SELECT Id\nFROM Account"), "SELECT Id\\nFROM Account")

    def test_the_flattened_query_reads_back(self):
        self.assertEqual(history.decode_query("SELECT Id\\nFROM Account"), "SELECT Id\nFROM Account")

    def test_a_backslash_survives(self):
        self.assertEqual(history.decode_query(history.encode_query("a\\b")), "a\\b")

    def test_a_trailing_backslash_survives(self):
        self.assertEqual(history.decode_query(history.encode_query("a\\")), "a\\")


class TidyQueryTest(unittest.TestCase):
    def test_a_carriage_return_pair_becomes_a_line_feed(self):
        self.assertEqual(
            history.tidy_query("SELECT Id\r\nFROM Account"), "SELECT Id\nFROM Account"
        )

    def test_a_lone_carriage_return_becomes_a_line_feed(self):
        self.assertEqual(
            history.tidy_query("SELECT Id\rFROM Account"), "SELECT Id\nFROM Account"
        )

    def test_trailing_spaces_and_tabs_go_from_every_line(self):
        self.assertEqual(
            history.tidy_query("SELECT Id   \nFROM Account\t"),
            "SELECT Id\nFROM Account",
        )

    def test_leading_spaces_stay(self):
        self.assertEqual(
            history.tidy_query("SELECT Id\n    FROM Account"),
            "SELECT Id\n    FROM Account",
        )

    def test_a_run_of_blank_lines_becomes_one(self):
        self.assertEqual(
            history.tidy_query("SELECT Id\n\n\n\nFROM Account"),
            "SELECT Id\n\nFROM Account",
        )

    def test_a_line_of_spaces_counts_as_blank(self):
        self.assertEqual(
            history.tidy_query("SELECT Id\n   \nFROM Account"),
            "SELECT Id\n\nFROM Account",
        )

    def test_blank_lines_at_both_ends_go(self):
        self.assertEqual(history.tidy_query("\n\nSELECT Id\n\n\n"), "SELECT Id")

    def test_whitespace_only_becomes_empty(self):
        self.assertEqual(history.tidy_query("  \n\t\n "), "")

    def test_a_tidy_query_is_left_alone(self):
        query = "SELECT Id\n\nFROM Account"

        self.assertEqual(history.tidy_query(query), query)


class DedupeTest(HistoryTestCase):
    def test_the_query_is_tidied_when_it_is_added(self):
        store = history.History(self.path, limit=10)

        store.add("a@b.com", "SELECT Id  \r\nFROM Account")

        self.assertEqual(store.queries("a@b.com"), ["SELECT Id\nFROM Account"])

    def test_the_same_query_is_not_saved_twice(self):
        store = history.History(self.path, limit=10)
        store.add("a@b.com", "SELECT Id")
        store.add("a@b.com", "SELECT Id")

        self.assertEqual(store.queries("a@b.com"), ["SELECT Id"])

    def test_noise_only_differences_count_as_the_same_query(self):
        store = history.History(self.path, limit=10)
        store.add("a@b.com", "SELECT Id\nFROM Account")
        store.add("a@b.com", "SELECT Id  \r\nFROM Account")

        self.assertEqual(store.queries("a@b.com"), ["SELECT Id\nFROM Account"])

    def test_a_blank_line_between_clauses_is_a_different_query(self):
        # One blank line is kept, so it is part of the query rather than noise.
        store = history.History(self.path, limit=10)
        store.add("a@b.com", "SELECT Id\nFROM Account")
        store.add("a@b.com", "SELECT Id\n\nFROM Account")

        self.assertEqual(
            store.queries("a@b.com"),
            ["SELECT Id\nFROM Account", "SELECT Id\n\nFROM Account"],
        )

    def test_the_order_does_not_change_when_a_duplicate_is_skipped(self):
        store = history.History(self.path, limit=10)
        store.add("a@b.com", "one")
        store.add("a@b.com", "two")
        store.add("a@b.com", "one")

        self.assertEqual(store.queries("a@b.com"), ["one", "two"])

    def test_the_same_query_for_another_login_is_saved(self):
        store = history.History(self.path, limit=10)
        store.add("a@b.com", "SELECT Id")
        store.add("c@d.com", "SELECT Id")

        self.assertEqual(store.queries("c@d.com"), ["SELECT Id"])

    def test_an_empty_query_is_not_saved(self):
        store = history.History(self.path, limit=10)

        store.add("a@b.com", "   \n\n ")

        self.assertEqual(store.queries("a@b.com"), [])

    def test_a_duplicate_does_not_take_up_a_slot(self):
        store = history.History(self.path, limit=2)
        store.add("a@b.com", "one")
        store.add("a@b.com", "two")
        store.add("a@b.com", "one")

        self.assertEqual(store.queries("a@b.com"), ["one", "two"])


class LoadTidyTest(HistoryTestCase):
    def write(self, text):
        self.path.write_text(text, encoding="utf-8")

    def test_existing_entries_are_tidied_when_loaded(self):
        self.write("[a@b.com]\n1 = SELECT Id  \\r\\nFROM Account\n")

        store = history.History(self.path, limit=10)
        store.load()

        self.assertEqual(store.queries("a@b.com"), ["SELECT Id\nFROM Account"])

    def test_existing_duplicates_go_and_the_newest_copy_is_kept(self):
        self.write("[a@b.com]\n1 = SELECT Id\n2 = other\n3 = SELECT Id\n")

        store = history.History(self.path, limit=10)
        store.load()

        self.assertEqual(store.queries("a@b.com"), ["other", "SELECT Id"])

    def test_the_limit_applies_after_the_dedupe(self):
        self.write("[a@b.com]\n1 = one\n2 = two\n3 = two\n4 = three\n")

        store = history.History(self.path, limit=3)
        store.load()

        self.assertEqual(store.queries("a@b.com"), ["one", "two", "three"])

    def test_the_tidied_history_is_written_on_the_next_save(self):
        self.write("[a@b.com]\n1 = SELECT Id \n2 = SELECT Id\n")
        store = history.History(self.path, limit=10)
        store.load()

        store.save()
        reloaded = history.History(self.path, limit=10)
        reloaded.load()

        self.assertEqual(reloaded.queries("a@b.com"), ["SELECT Id"])


class WidthTest(HistoryTestCase):
    def test_the_widths_round_trip_through_save_and_load(self):
        store = history.History(self.path, limit=10)
        store.add("a@b.com", "SELECT 1")
        store.set_widths("a@b.com", {"Name": 42, "Account.Name": 7})

        store.save()
        reloaded = history.History(self.path, limit=10)
        reloaded.load()

        self.assertEqual(reloaded.widths("a@b.com"), {"Name": 42, "Account.Name": 7})

    def test_a_width_key_is_not_read_as_a_query(self):
        store = history.History(self.path, limit=10)
        store.add("a@b.com", "SELECT 1")
        store.set_widths("a@b.com", {"Name": 42})

        store.save()
        reloaded = history.History(self.path, limit=10)
        reloaded.load()

        self.assertEqual(reloaded.queries("a@b.com"), ["SELECT 1"])

    def test_a_query_under_a_key_that_is_not_a_number_still_loads(self):
        self.path.write_text("[a@b.com]\nfirst = SELECT 1\n", encoding="utf-8")
        store = history.History(self.path, limit=10)

        store.load()

        self.assertEqual(store.queries("a@b.com"), ["SELECT 1"])

    def test_a_column_name_that_needs_escaping_round_trips(self):
        store = history.History(self.path, limit=10)
        store.set_widths("a@b.com", {"a=b": 5, "c:d": 6, "e\\f": 7, "g\nh": 8})

        store.save()
        reloaded = history.History(self.path, limit=10)
        reloaded.load()

        self.assertEqual(
            reloaded.widths("a@b.com"), {"a=b": 5, "c:d": 6, "e\\f": 7, "g\nh": 8}
        )

    def test_a_login_with_widths_and_no_queries_is_written(self):
        store = history.History(self.path, limit=10)
        store.set_widths("a@b.com", {"Name": 42})

        store.save()
        reloaded = history.History(self.path, limit=10)
        reloaded.load()

        self.assertEqual(reloaded.widths("a@b.com"), {"Name": 42})

    def test_clear_forgets_the_widths(self):
        store = history.History(self.path, limit=10)
        store.add("a@b.com", "SELECT 1")
        store.set_widths("a@b.com", {"Name": 42})

        store.clear("a@b.com")

        self.assertEqual(store.widths("a@b.com"), {})

    def test_a_login_whose_widths_are_gone_writes_no_width_keys(self):
        store = history.History(self.path, limit=10)
        store.add("a@b.com", "SELECT 1")
        store.set_widths("a@b.com", {"Name": 42})
        store.set_widths("a@b.com", {})

        store.save()

        self.assertNotIn("width.", self.path.read_text(encoding="utf-8"))

    def test_a_file_with_no_widths_loads_as_no_widths(self):
        self.path.write_text("[a@b.com]\n1 = SELECT 1\n", encoding="utf-8")
        store = history.History(self.path, limit=10)

        store.load()

        self.assertEqual(store.widths("a@b.com"), {})

    def test_a_width_that_is_not_a_number_is_ignored(self):
        self.path.write_text("[a@b.com]\nwidth.Name = wide\n", encoding="utf-8")
        store = history.History(self.path, limit=10)

        store.load()

        self.assertEqual(store.widths("a@b.com"), {})


class RemoveTest(HistoryTestCase):
    def test_an_entry_that_is_there_goes(self):
        store = history.History(self.path, limit=10)
        store.add("a@b.com", "one")
        store.add("a@b.com", "two")

        self.assertTrue(store.remove("a@b.com", "one"))

        self.assertEqual(store.queries("a@b.com"), ["two"])

    def test_an_entry_that_is_not_there_leaves_the_list_alone(self):
        store = history.History(self.path, limit=10)
        store.add("a@b.com", "one")

        self.assertFalse(store.remove("a@b.com", "two"))
        self.assertFalse(store.remove("nobody", "one"))

        self.assertEqual(store.queries("a@b.com"), ["one"])

    def test_only_that_login_goes_and_the_widths_stay(self):
        store = history.History(self.path, limit=10)
        store.add("a@b.com", "one")
        store.add("c@d.com", "one")
        store.set_widths("a@b.com", {"Id": 12})

        store.remove("a@b.com", "one")

        self.assertEqual(store.queries("a@b.com"), [])
        self.assertEqual(store.queries("c@d.com"), ["one"])
        self.assertEqual(store.widths("a@b.com"), {"Id": 12})

    def test_the_entry_is_gone_from_the_file_after_a_save(self):
        store = history.History(self.path, limit=10)
        store.add("a@b.com", "one")
        store.add("a@b.com", "two")
        store.save()

        store.remove("a@b.com", "one")
        store.save()

        reloaded = history.History(self.path, limit=10)
        reloaded.load()
        self.assertEqual(reloaded.queries("a@b.com"), ["two"])
