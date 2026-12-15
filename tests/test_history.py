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
