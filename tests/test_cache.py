"""Tests for the results kept for a day in one text file."""

import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory

from soqlrunner.cache import CACHE_NAME, ResultCache, age_note, default_cache_path

SAMPLE_OBJECTS = [
    "API Name                Label                     Custom  Queryable  Createable  Updateable  Deletable",
    "----------------------------------------------------------------------------------------------------",
    "Account                 Account                   False   True       True        True        True",
    "Contact                 Contact                   False   True       True        True        True",
]

SAMPLE_FIELDS = [
    "API Name   Type       Length  Required  Custom  Label",
    "------------------------------------------------------",
    "Id         id         18      False     False   Record ID",
    "Name       string     255     True      False   Name",
]

MOMENT = datetime(2026, 12, 22, 12, 0, tzinfo=timezone.utc)


class CacheFileTest(unittest.TestCase):
    def setUp(self):
        self._scratch = TemporaryDirectory()
        self.addCleanup(self._scratch.cleanup)
        self.folder = Path(self._scratch.name)
        self.path = self.folder / CACHE_NAME

    def test_the_file_sits_beside_the_config_file(self):
        self.assertEqual(
            default_cache_path(self.folder / "soql-runner.ini"),
            self.folder / "soql-cache.txt",
        )

    def test_nothing_kept_is_a_miss(self):
        cache = ResultCache(self.path)
        cache.load()

        self.assertIsNone(cache.objects("ABC-DEV-UAT"))
        self.assertIsNone(cache.fields("ABC-DEV-UAT", "Account"))
        self.assertIsNone(cache.age("ABC-DEV-UAT"))
        self.assertIsNone(cache.age("ABC-DEV-UAT", "Account"))

    def test_an_entry_round_trips_through_the_file(self):
        cache = ResultCache(self.path, now=lambda: MOMENT)
        cache.put_objects("ABC-DEV-UAT", SAMPLE_OBJECTS)
        cache.put_fields("ABC-DEV-UAT", "Account", SAMPLE_FIELDS)
        cache.save()

        again = ResultCache(self.path, now=lambda: MOMENT)
        again.load()

        self.assertEqual(
            [item.api_name for item in again.objects("ABC-DEV-UAT")],
            ["Account", "Contact"],
        )
        self.assertEqual(
            [field.api_name for field in again.fields("ABC-DEV-UAT", "Account")],
            ["Id", "Name"],
        )
        self.assertEqual(again.age("ABC-DEV-UAT"), timedelta(0))
        self.assertEqual(
            again.age("ABC-DEV-UAT", "Account"), timedelta(0)
        )

    def test_a_fresh_entry_is_a_hit_and_an_old_one_is_a_miss(self):
        cache = ResultCache(self.path, now=lambda: MOMENT)
        cache.put_fields("ABC-DEV-UAT", "Account", SAMPLE_FIELDS)
        cache.save()

        fresh = ResultCache(
            self.path, now=lambda: MOMENT + timedelta(hours=23, minutes=59)
        )
        fresh.load()
        self.assertIsNotNone(fresh.fields("ABC-DEV-UAT", "Account"))
        self.assertEqual(
            fresh.age("ABC-DEV-UAT", "Account"), timedelta(hours=23, minutes=59)
        )

        stale = ResultCache(self.path, now=lambda: MOMENT + timedelta(hours=24))
        stale.load()
        self.assertIsNone(stale.fields("ABC-DEV-UAT", "Account"))

    def test_an_expired_entry_is_gone_after_a_save(self):
        cache = ResultCache(self.path, now=lambda: MOMENT)
        cache.put_objects("ABC-DEV-UAT", SAMPLE_OBJECTS)
        cache.save()

        later = MOMENT + timedelta(days=2)
        stale = ResultCache(self.path, now=lambda: later)
        stale.load()
        stale.put_fields("ABC-DEV-UAT", "Account", SAMPLE_FIELDS)
        stale.save()

        self.assertNotIn("[objects ABC-DEV-UAT]", self.path.read_text(encoding="utf-8"))
        again = ResultCache(self.path, now=lambda: later)
        again.load()
        self.assertIsNone(again.objects("ABC-DEV-UAT"))
        self.assertIsNotNone(again.fields("ABC-DEV-UAT", "Account"))

    def test_an_entry_that_yields_nothing_is_a_miss_and_is_dropped(self):
        cache = ResultCache(self.path, now=lambda: MOMENT)
        cache.put_objects("ABC-DEV-UAT", ["the tool printed no table"])
        cache.save()

        again = ResultCache(self.path, now=lambda: MOMENT)
        again.load()
        self.assertIsNone(again.objects("ABC-DEV-UAT"))

        cache.put_objects("ABC-DEV-UAT", ["the tool printed no table"])
        self.assertIsNone(cache.objects("ABC-DEV-UAT"))
        cache.save()
        self.assertNotIn("[objects ABC-DEV-UAT]", self.path.read_text(encoding="utf-8"))

    def test_a_name_holding_brackets_equals_and_spaces_round_trips(self):
        login = "a b]c=d"
        table = "My Table] = x"
        cache = ResultCache(self.path, now=lambda: MOMENT)
        cache.put_fields(login, table, SAMPLE_FIELDS)
        cache.save()

        again = ResultCache(self.path, now=lambda: MOMENT)
        again.load()
        self.assertEqual(
            [field.api_name for field in again.fields(login, table)], ["Id", "Name"]
        )

    def test_a_file_that_cannot_be_parsed_loads_as_empty_and_is_replaced(self):
        self.path.write_text("this is not an ini file\n", encoding="utf-8")

        cache = ResultCache(self.path, now=lambda: MOMENT)
        cache.load()
        self.assertIsNone(cache.objects("ABC-DEV-UAT"))

        cache.put_objects("ABC-DEV-UAT", SAMPLE_OBJECTS)
        cache.save()

        again = ResultCache(self.path, now=lambda: MOMENT)
        again.load()
        self.assertIsNotNone(again.objects("ABC-DEV-UAT"))

    def test_a_section_that_is_not_an_entry_is_ignored(self):
        self.path.write_text(
            "[something else]\nfetched = 2026-12-22T12:00:00+00:00\n",
            encoding="utf-8",
        )

        cache = ResultCache(self.path, now=lambda: MOMENT)
        cache.load()

        self.assertIsNone(cache.objects("ABC-DEV-UAT"))
        self.assertIsNone(cache.age("ABC-DEV-UAT"))

    def test_an_entry_without_a_moment_is_ignored(self):
        self.path.write_text(
            "[objects ABC-DEV-UAT]\n1 = Account\n", encoding="utf-8"
        )

        cache = ResultCache(self.path, now=lambda: MOMENT)
        cache.load()

        self.assertIsNone(cache.objects("ABC-DEV-UAT"))

    def test_saving_leaves_no_temporary_file_behind(self):
        cache = ResultCache(self.path, now=lambda: MOMENT)
        cache.put_objects("ABC-DEV-UAT", SAMPLE_OBJECTS)
        cache.save()

        self.assertEqual([item.name for item in self.folder.iterdir()], [CACHE_NAME])

    def test_a_file_that_cannot_be_written_does_not_stop_the_tool(self):
        blocker = self.folder / "blocker"
        blocker.write_text("not a folder\n", encoding="utf-8")

        cache = ResultCache(blocker / CACHE_NAME, now=lambda: MOMENT)
        cache.put_objects("ABC-DEV-UAT", SAMPLE_OBJECTS)
        cache.save()

        self.assertEqual([item.name for item in self.folder.iterdir()], ["blocker"])


class AgeNoteTest(unittest.TestCase):
    def test_the_note_reads_in_words(self):
        self.assertEqual(age_note(timedelta(seconds=5)), "just now")
        self.assertEqual(age_note(timedelta(seconds=59)), "just now")
        self.assertEqual(age_note(timedelta(minutes=1)), "1 min ago")
        self.assertEqual(age_note(timedelta(minutes=12)), "12 min ago")
        self.assertEqual(age_note(timedelta(minutes=59)), "59 min ago")
        self.assertEqual(age_note(timedelta(hours=1)), "1 h ago")
        self.assertEqual(age_note(timedelta(hours=3, minutes=20)), "3 h ago")
