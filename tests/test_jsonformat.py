"""Tests for laying out the JSON in captured output."""

import unittest

from soqlrunner.jsonformat import formatted_lines


class FormattedLinesTest(unittest.TestCase):
    def test_the_colons_of_a_block_are_lined_up(self):
        lines = ['{"Id": "006", "Name": "First"}']

        self.assertEqual(
            formatted_lines(lines),
            ["{", '  "Id":   "006",', '  "Name": "First"', "}"],
        )

    def test_output_without_json_is_left_alone(self):
        lines = ["one", "two"]

        self.assertEqual(formatted_lines(lines), lines)

    def test_text_around_the_json_is_left_alone(self):
        lines = ["fetching ...", '{"Id": "1"}', "done"]

        self.assertEqual(
            formatted_lines(lines),
            ["fetching ...", "{", '  "Id": "1"', "}", "done"],
        )

    def test_an_empty_output_stays_empty(self):
        self.assertEqual(formatted_lines([]), [])

    def test_a_brace_that_is_not_json_is_left_alone(self):
        lines = ["{not json}", "still here"]

        self.assertEqual(formatted_lines(lines), lines)

    def test_a_list_of_records_is_laid_out(self):
        lines = ['[{"Id": "1", "Name": "a"}]']

        self.assertEqual(
            formatted_lines(lines),
            ["[", "  {", '    "Id":   "1",', '    "Name": "a"', "  }", "]"],
        )

    def test_the_keys_of_an_object_align_around_a_nested_object(self):
        lines = ['{"attributes": {"type": "Account"}, "Id": "1"}']

        self.assertEqual(
            formatted_lines(lines),
            [
                "{",
                '  "attributes": {',
                '    "type": "Account"',
                "  },",
                '  "Id":         "1"',
                "}",
            ],
        )

    def test_characters_outside_ascii_are_kept(self):
        lines = ['{"Name": "café"}']

        self.assertEqual(formatted_lines(lines), ["{", '  "Name": "café"', "}"])


if __name__ == "__main__":
    unittest.main()