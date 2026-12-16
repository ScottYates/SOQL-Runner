"""Tests for reading the schema table a tool prints."""

import unittest

from soqlrunner.schema import Field, parse_schema

# The rows from the request, with the header and the rule as they were shown.
SAMPLE = [
    "API Name                                           Type            Length   Required   Custom   Label",
    "--------------------------------------------------------------------------------------------------------------------------------------------",
    "AccountId                                          reference       18       False      False    Account ID",
    "Account_Region__c                                  string          1300     False      True     Account Region",
    "Amount                                             currency        0        False      False    Premium",
    "AutoConvertedToLead__c                             boolean         0        True       True     AutoConvertedToLead",
]

HEADER = SAMPLE[0]
RULE = SAMPLE[1]


class ParseSchemaTest(unittest.TestCase):
    def test_the_sample_rows_are_read(self):
        fields = parse_schema(SAMPLE)

        self.assertEqual(len(fields), 4)
        self.assertEqual(fields[0], Field("AccountId", "reference", 18, False, False, "Account ID"))
        self.assertEqual(
            fields[1],
            Field("Account_Region__c", "string", 1300, False, True, "Account Region"),
        )

    def test_the_length_is_a_number_and_the_flags_are_booleans(self):
        fields = parse_schema(SAMPLE)

        self.assertEqual(fields[2].length, 0)
        self.assertIs(fields[2].required, False)
        self.assertIs(fields[2].custom, False)
        self.assertIs(fields[3].required, True)
        self.assertIs(fields[3].custom, True)

    def test_a_label_holding_spaces_stays_whole(self):
        fields = parse_schema(SAMPLE)

        self.assertEqual(fields[0].label, "Account ID")

    def test_a_label_holding_several_spaces_stays_whole(self):
        fields = parse_schema([HEADER, RULE, "CloseDate  date  0  True  False  Close  Date"])

        self.assertEqual(fields[0].label, "Close  Date")

    def test_a_row_with_no_label_is_read_with_an_empty_one(self):
        fields = parse_schema([HEADER, RULE, "CloseDate  date  0  True  False"])

        self.assertEqual(fields[0], Field("CloseDate", "date", 0, True, False, ""))

    def test_the_rows_end_at_a_blank_line(self):
        fields = parse_schema(SAMPLE + ["", "Amount  currency  0  False  False  Premium"])

        self.assertEqual(len(fields), 4)

    def test_text_before_the_table_is_ignored(self):
        fields = parse_schema(["login: ABC-DEV-UAT", "table: Account", "", *SAMPLE])

        self.assertEqual(len(fields), 4)

    def test_text_after_the_table_is_ignored(self):
        fields = parse_schema(SAMPLE + ["", "24 fields"])

        self.assertEqual(len(fields), 4)

    def test_the_header_is_found_in_another_case(self):
        fields = parse_schema(
            ["api name  type  length  required  custom  label", RULE, *SAMPLE[2:]]
        )

        self.assertEqual(len(fields), 4)

    def test_a_header_with_no_rule_after_it_is_skipped(self):
        fields = parse_schema([HEADER, "something else", HEADER, RULE, *SAMPLE[2:]])

        self.assertEqual(len(fields), 4)

    def test_a_header_with_no_rule_and_no_table_gives_nothing(self):
        self.assertEqual(parse_schema([HEADER, *SAMPLE[2:]]), [])

    def test_a_row_whose_length_is_not_a_number_ends_the_rows(self):
        fields = parse_schema(
            [HEADER, RULE, SAMPLE[2], "Amount  currency  lots  False  False  Premium"]
        )

        self.assertEqual(len(fields), 1)

    def test_a_row_whose_flag_is_not_true_or_false_ends_the_rows(self):
        fields = parse_schema(
            [HEADER, RULE, SAMPLE[2], "Amount  currency  0  yes  False  Premium"]
        )

        self.assertEqual(len(fields), 1)

    def test_a_row_whose_name_is_not_an_api_name_ends_the_rows(self):
        fields = parse_schema(
            [HEADER, RULE, SAMPLE[2], "2024  currency  0  False  False  Premium"]
        )

        self.assertEqual(len(fields), 1)

    def test_a_row_with_too_few_parts_ends_the_rows(self):
        fields = parse_schema([HEADER, RULE, SAMPLE[2], "Amount  currency  0"])

        self.assertEqual(len(fields), 1)

    def test_output_with_no_table_gives_nothing(self):
        self.assertEqual(parse_schema(["login: ABC-DEV-UAT", "no schema for Account"]), [])

    def test_no_output_gives_nothing(self):
        self.assertEqual(parse_schema([]), [])

    def test_a_line_ending_in_a_carriage_return_is_read(self):
        fields = parse_schema([line + "\r" for line in SAMPLE])

        self.assertEqual(fields[0].label, "Account ID")

    def test_only_the_first_table_is_read(self):
        fields = parse_schema(SAMPLE + [HEADER, RULE, "CloseDate  date  0  True  False  Close Date"])

        self.assertEqual(len(fields), 4)


if __name__ == "__main__":
    unittest.main()
