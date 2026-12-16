"""The JSON table: which columns, which rows, and when there is no table."""

import unittest

from soqlrunner.jsontable import pad_table, table_data, table_lines

SAMPLE = """
[
  {
    "attributes": {
      "type": "Opportunity",
      "url": "/services/data/v48.0/sobjects/Opportunity/0063k00000vxnbmBAD"
    },
    "Id": "0063k00000vxnbmBAD",
    "Name": "ISI - 12/31/2003 - TESTING Center, Inc."
  },
  {
    "attributes": {
      "type": "Opportunity",
      "url": "/services/data/v48.0/sobjects/Opportunity/0063k00000vxnbnBAD"
    },
    "Id": "0063k00000vxnbnBAD",
    "Name": "ISI - 10/27/2003 - TESTING Paper Inc"
  }
]
"""


class TableLinesTest(unittest.TestCase):
    def test_the_columns_are_the_top_level_scalar_fields(self):
        lines = table_lines(SAMPLE)

        self.assertEqual([name.strip() for name in lines[0].split("|")], ["Id", "Name"])
        self.assertNotIn("attributes", lines[0])

    def test_every_record_becomes_a_row(self):
        lines = table_lines(SAMPLE)

        self.assertEqual(len(lines), 4)
        self.assertIn("0063k00000vxnbmBAD", lines[2])
        self.assertIn("ISI - 10/27/2003 - TESTING Paper Inc", lines[3])

    def test_every_line_is_the_same_width(self):
        lines = table_lines(SAMPLE)

        self.assertEqual(len({len(line) for line in lines}), 1)

    def test_the_rule_sits_under_the_header(self):
        lines = table_lines(SAMPLE)

        self.assertEqual(
            lines[1],
            "-+-".join("-" * len(part) for part in lines[0].split(" | ")),
        )

    def test_a_field_missing_from_a_record_is_blank(self):
        lines = table_lines('[{"Id": "1", "Name": "a"}, {"Id": "2"}]')

        self.assertEqual(lines[3].split(" | ")[1].strip(), "")

    def test_a_records_object_is_accepted(self):
        self.assertIsNotNone(table_lines('{"records": [{"Id": "1"}]}'))

    def test_text_that_is_not_json_has_no_table(self):
        self.assertIsNone(table_lines("one\ntwo\n"))

    def test_a_list_of_scalars_has_no_table(self):
        self.assertIsNone(table_lines("[1, 2, 3]"))

    def test_a_list_of_objects_with_only_nested_fields_has_no_table(self):
        self.assertIsNone(table_lines('[{"attributes": {"type": "x"}}]'))

    def test_an_empty_list_has_no_table(self):
        self.assertIsNone(table_lines("[]"))

    def test_text_before_the_json_is_ignored(self):
        lines = table_lines('starting the run\n[{"Id": "1", "Name": "a"}]')

        self.assertIsNotNone(lines)
        self.assertEqual([name.strip() for name in lines[0].split("|")], ["Id", "Name"])

    def test_text_after_the_json_is_ignored(self):
        lines = table_lines('[{"Id": "1"}]\n[exit code 0]')

        self.assertEqual(len(lines), 3)
        self.assertIn("1", lines[2])

    def test_brackets_in_the_text_before_the_json_are_skipped(self):
        lines = table_lines('list [1, 2, 3] done\n[{"Id": "1"}]')

        self.assertEqual(len(lines), 3)
        self.assertIn("Id", lines[0])

    def test_a_records_object_after_text_is_found(self):
        lines = table_lines('log line\n{"records": [{"Id": "1"}]}')

        self.assertIsNotNone(lines)

    def test_text_with_no_json_at_all_has_no_table(self):
        self.assertIsNone(table_lines("starting the run\nall done\n"))


class TableDataTest(unittest.TestCase):
    """The cells behind the table, for the CSV."""

    def test_the_columns_and_the_cells_come_back_unpadded(self):
        columns, rows = table_data(SAMPLE)

        self.assertEqual(columns, ["Id", "Name"])
        self.assertEqual(
            rows[0],
            ["0063k00000vxnbmBAD", "ISI - 12/31/2003 - TESTING Center, Inc."],
        )
        self.assertEqual(rows[1][1], "ISI - 10/27/2003 - TESTING Paper Inc")

    def test_a_field_missing_from_a_record_is_an_empty_cell(self):
        columns, rows = table_data('[{"Id": "1", "Name": "a"}, {"Id": "2"}]')

        self.assertEqual(rows[1], ["2", ""])

    def test_text_that_is_not_json_has_no_data(self):
        self.assertIsNone(table_data("one\ntwo\n"))

    def test_padding_gives_the_lines_the_table_shows(self):
        columns, rows = table_data(SAMPLE)

        self.assertEqual(pad_table(columns, rows), table_lines(SAMPLE))
