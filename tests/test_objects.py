"""Tests for reading the objects table a tool prints."""

import unittest

from soqlrunner.objects import COLUMNS, Object, object_table, parse_objects

# The rows from the request, with the header and the rule as they were shown.
SAMPLE = [
    "API Name                                           Label                                         Custom   Queryable  Createable Updateable Deletable",
    "------------------------------------------------------------------------------------------------------------------------------------------------------",
    "AIPredictionEvent                                  AI Prediction Event                           False    False      False      False      False",
    "AcceptedEventRelation                              Accepted Event Relation                       False    True       False      False      False",
    "Account                                            Account                                       False    True       True       True       True",
    "AccountContactRelation                             Account Contact Relationship                  False    True       True       True       True",
    "ApexLog                                            Apex Debug Log                                False    True       False      False      True",
]

HEADER = SAMPLE[0]
RULE = SAMPLE[1]


class ParseObjectsTest(unittest.TestCase):
    def test_the_sample_rows_are_read(self):
        objects = parse_objects(SAMPLE)

        self.assertEqual(len(objects), 5)
        self.assertEqual(
            objects[0],
            Object("AIPredictionEvent", "AI Prediction Event", False, False, False, False, False),
        )
        self.assertEqual(
            objects[2], Object("Account", "Account", False, True, True, True, True)
        )

    def test_the_flags_are_booleans(self):
        objects = parse_objects(SAMPLE)

        self.assertIs(objects[1].queryable, True)
        self.assertIs(objects[1].createable, False)
        self.assertIs(objects[4].deletable, True)
        self.assertIs(objects[0].custom, False)

    def test_a_label_holding_spaces_stays_whole(self):
        objects = parse_objects(SAMPLE)

        self.assertEqual(objects[3].label, "Account Contact Relationship")

    def test_a_label_holding_several_spaces_stays_whole(self):
        objects = parse_objects(
            [HEADER, RULE, "Account  Account  Contact  False  True  True  True  True"]
        )

        self.assertEqual(objects[0].label, "Account  Contact")

    def test_the_rows_end_at_a_blank_line(self):
        objects = parse_objects(SAMPLE + ["", "Address  Address  False  True  True  True  True"])

        self.assertEqual(len(objects), 5)

    def test_text_before_the_table_is_ignored(self):
        objects = parse_objects(["login: ABC-DEV-UAT", "", *SAMPLE])

        self.assertEqual(len(objects), 5)

    def test_text_after_the_table_is_ignored(self):
        objects = parse_objects(SAMPLE + ["", "5 objects"])

        self.assertEqual(len(objects), 5)

    def test_the_header_is_found_in_another_case(self):
        objects = parse_objects(
            [
                "api name  label  custom  queryable  createable  updateable  deletable",
                RULE,
                *SAMPLE[2:],
            ]
        )

        self.assertEqual(len(objects), 5)

    def test_a_header_with_no_rule_after_it_is_skipped(self):
        objects = parse_objects([HEADER, "something else", HEADER, RULE, *SAMPLE[2:]])

        self.assertEqual(len(objects), 5)

    def test_a_header_with_no_rule_and_no_table_gives_nothing(self):
        self.assertEqual(parse_objects([HEADER, *SAMPLE[2:]]), [])

    def test_a_row_whose_flag_is_not_true_or_false_ends_the_rows(self):
        objects = parse_objects(
            [HEADER, RULE, SAMPLE[2], "Address  Address  False  yes  True  True  True"]
        )

        self.assertEqual(len(objects), 1)

    def test_a_row_whose_name_is_not_an_api_name_ends_the_rows(self):
        objects = parse_objects(
            [HEADER, RULE, SAMPLE[2], "2024  Address  False  True  True  True  True"]
        )

        self.assertEqual(len(objects), 1)

    def test_a_row_with_too_few_parts_ends_the_rows(self):
        objects = parse_objects([HEADER, RULE, SAMPLE[2], "Address  Address  False  True"])

        self.assertEqual(len(objects), 1)

    def test_output_with_no_table_gives_nothing(self):
        self.assertEqual(parse_objects(["login: ABC-DEV-UAT", "no objects"]), [])

    def test_no_output_gives_nothing(self):
        self.assertEqual(parse_objects([]), [])

    def test_a_line_ending_in_a_carriage_return_is_read(self):
        objects = parse_objects([line + "\r" for line in SAMPLE])

        self.assertEqual(objects[3].label, "Account Contact Relationship")

    def test_only_the_first_table_is_read(self):
        objects = parse_objects(
            SAMPLE + [HEADER, RULE, "Address  Address  False  True  True  True  True"]
        )

        self.assertEqual(len(objects), 5)


class ObjectTableTest(unittest.TestCase):
    def test_the_columns_are_the_seven_names_in_order(self):
        self.assertEqual(
            list(COLUMNS),
            [
                "API Name",
                "Label",
                "Custom",
                "Queryable",
                "Createable",
                "Updateable",
                "Deletable",
            ],
        )

    def test_an_object_becomes_one_row_of_seven_cells(self):
        columns, rows = object_table(
            [Object("Account", "Account", False, True, True, True, True)]
        )

        self.assertEqual(columns, list(COLUMNS))
        self.assertEqual(
            rows,
            [["Account", "Account", "False", "True", "True", "True", "True"]],
        )

    def test_the_rows_keep_the_order_of_the_objects(self):
        objects = parse_objects(SAMPLE)

        columns, rows = object_table(objects)

        self.assertEqual(len(rows), len(objects))
        self.assertEqual(
            [row[0] for row in rows], [item.api_name for item in objects]
        )
        self.assertEqual(rows[3][1], "Account Contact Relationship")

    def test_no_objects_gives_no_rows(self):
        columns, rows = object_table([])

        self.assertEqual(columns, list(COLUMNS))
        self.assertEqual(rows, [])


if __name__ == "__main__":
    unittest.main()
