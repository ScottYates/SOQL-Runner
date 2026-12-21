"""Tests for the names and the types a table sent to SQL Server gets."""

import unittest
from datetime import date, datetime
from decimal import Decimal

from soqlrunner.sqltypes import (
    BIGINT,
    BIT,
    DATE,
    DATETIME2,
    NVARCHAR,
    column_type,
    has_prefix,
    name_is_date,
    prefixed_name,
    quote_identifier,
    split_table_name,
    to_python,
    unique_names,
)


class ColumnTypeTest(unittest.TestCase):
    def test_true_and_false_make_a_bit(self):
        self.assertEqual(column_type(["true", "False", "TRUE"]), BIT)

    def test_whole_numbers_make_a_bigint(self):
        self.assertEqual(column_type(["1", "0", "42", "-7"]), BIGINT)

    def test_decimals_keep_their_scale(self):
        self.assertEqual(column_type(["1.5", "22.25"]), "decimal(4, 2)")

    def test_a_huge_whole_number_becomes_a_decimal(self):
        self.assertEqual(column_type(["1" * 30]), "decimal(30, 0)")

    def test_a_number_too_long_for_a_decimal_stays_text(self):
        self.assertEqual(column_type(["1" * 40]), "nvarchar(50)")

    def test_a_leading_zero_keeps_the_column_text(self):
        self.assertEqual(column_type(["006", "007"]), "nvarchar(50)")
        self.assertEqual(column_type(["1", "007"]), "nvarchar(50)")
        self.assertEqual(column_type(["007.5"]), "nvarchar(50)")

    def test_a_plain_zero_and_a_fraction_are_numbers(self):
        self.assertEqual(column_type(["0", "1"]), BIGINT)
        self.assertEqual(column_type(["0.5"]), "decimal(2, 1)")

    def test_a_date_column(self):
        self.assertEqual(column_type(["2024-01-31", "1999-12-01"]), DATETIME2)

    def test_a_date_that_is_not_one_stays_text(self):
        self.assertEqual(column_type(["2024-02-31"]), "nvarchar(50)")

    def test_a_datetime_without_an_offset(self):
        self.assertEqual(
            column_type(["2024-01-31T10:00:00.000", "2024-01-31 11:30:00"]),
            DATETIME2,
        )

    def test_a_datetime_with_an_offset_stays_text(self):
        self.assertEqual(column_type(["2024-01-31T10:00:00.000+0000"]), "nvarchar(50)")
        self.assertEqual(column_type(["2024-01-31T10:00:00Z"]), "nvarchar(50)")

    def test_one_odd_value_makes_the_whole_column_text(self):
        self.assertEqual(column_type(["1", "2", "three"]), "nvarchar(50)")

    def test_blanks_do_not_count(self):
        self.assertEqual(column_type(["1", "", "2"]), BIGINT)

    def test_a_column_of_blanks_is_text(self):
        self.assertEqual(column_type(["", "  "]), NVARCHAR)

    def test_an_empty_column_is_text(self):
        self.assertEqual(column_type([]), NVARCHAR)

    def test_text_is_sized_to_the_longest_value(self):
        self.assertEqual(column_type(["a", "b" * 51]), "nvarchar(100)")

    def test_a_length_that_is_a_multiple_of_fifty_is_kept(self):
        self.assertEqual(column_type(["x" * 50]), "nvarchar(50)")
        self.assertEqual(column_type(["x" * 100]), "nvarchar(100)")

    def test_text_too_long_for_a_sized_column_is_max(self):
        self.assertEqual(column_type(["x" * 4000]), "nvarchar(4000)")
        self.assertEqual(column_type(["x" * 4001]), NVARCHAR)

    def test_the_step_the_length_is_rounded_up_to_can_be_given(self):
        self.assertEqual(column_type(["x" * 12], step=10), "nvarchar(20)")
        self.assertEqual(column_type(["x" * 12], step=100), "nvarchar(100)")
        self.assertEqual(column_type(["x" * 12], step=1), "nvarchar(12)")

    def test_the_size_counts_what_is_stored(self):
        # The cell is sent as it stands, spaces included, and a character
        # outside the basic plane takes two units in SQL Server.
        self.assertEqual(column_type(["  ab  "]), "nvarchar(50)")
        self.assertEqual(column_type(["😀" * 26]), "nvarchar(100)")


class ToPythonTest(unittest.TestCase):
    def test_an_empty_cell_is_none(self):
        self.assertIsNone(to_python("", NVARCHAR))
        self.assertIsNone(to_python("   ", BIGINT))

    def test_text_is_sent_as_it_stands(self):
        self.assertEqual(to_python("  a b  ", NVARCHAR), "  a b  ")

    def test_true_and_false_become_booleans(self):
        self.assertIs(to_python("true", BIT), True)
        self.assertIs(to_python("False", BIT), False)
        self.assertIs(to_python("1", BIT), True)
        self.assertIs(to_python("0", BIT), False)

    def test_a_bit_column_refuses_anything_else(self):
        with self.assertRaises(ValueError):
            to_python("maybe", BIT)

    def test_numbers_become_numbers(self):
        self.assertEqual(to_python("42", BIGINT), 42)
        self.assertEqual(to_python("1.5", "decimal(2, 1)"), Decimal("1.5"))
        self.assertEqual(to_python("1.5", "float"), 1.5)

    def test_a_date_and_a_datetime(self):
        self.assertEqual(to_python("2024-01-31", DATE), date(2024, 1, 31))
        self.assertEqual(
            to_python("2024-01-31T10:00:00", DATETIME2),
            datetime(2024, 1, 31, 10, 0, 0),
        )

    def test_an_offset_datetime_is_kept_in_utc(self):
        self.assertEqual(
            to_python("2024-01-31T10:00:00+02:00", "datetime2"),
            datetime(2024, 1, 31, 8, 0, 0),
        )


class PrefixTest(unittest.TestCase):
    def test_a_name_without_the_prefix_gets_it(self):
        self.assertEqual(prefixed_name("Orders", "SFEX_"), "SFEX_Orders")

    def test_a_name_that_already_has_it_is_left_alone(self):
        self.assertEqual(prefixed_name("SFEX_Orders", "SFEX_"), "SFEX_Orders")

    def test_the_prefix_is_compared_without_case(self):
        self.assertEqual(prefixed_name("sfex_Orders", "SFEX_"), "sfex_Orders")
        self.assertTrue(has_prefix("sfex_Orders", "SFEX_"))

    def test_a_name_without_it_does_not_have_it(self):
        self.assertFalse(has_prefix("Orders", "SFEX_"))

    def test_an_empty_prefix_turns_the_rule_off(self):
        self.assertEqual(prefixed_name("Orders", ""), "Orders")
        self.assertTrue(has_prefix("Orders", ""))


class NameTest(unittest.TestCase):
    def test_a_name_is_bracketed(self):
        self.assertEqual(quote_identifier("Orders"), "[Orders]")

    def test_a_bracket_in_a_name_is_doubled(self):
        self.assertEqual(quote_identifier("a]b"), "[a]]b]")

    def test_an_empty_name_is_refused(self):
        with self.assertRaises(ValueError):
            quote_identifier("   ")

    def test_a_name_longer_than_128_is_refused(self):
        with self.assertRaises(ValueError):
            quote_identifier("x" * 129)

    def test_names_that_differ_only_in_case_are_told_apart(self):
        names, renamed = unique_names(["Name", "name", "NAME"])

        self.assertEqual(names, ["Name", "name_2", "NAME_3"])
        self.assertEqual(renamed, [("name", "name_2"), ("NAME", "NAME_3")])

    def test_names_that_differ_are_left_alone(self):
        names, renamed = unique_names(["Id", "Name"])

        self.assertEqual(names, ["Id", "Name"])
        self.assertEqual(renamed, [])

    def test_a_bare_name_lands_in_dbo(self):
        self.assertEqual(split_table_name("Orders"), ("dbo", "Orders"))

    def test_a_dotted_name_names_its_schema(self):
        self.assertEqual(split_table_name("sales.Orders"), ("sales", "Orders"))


class DateNameTest(unittest.TestCase):
    def test_a_name_with_date_as_a_word_is_a_date_name(self):
        for name in (
            "CloseDate",
            "LastModifiedDate",
            "Date__c",
            "Order_Date",
            "dateOfBirth",
            "DATE",
            "SQLDate",
            "  CloseDate  ",
        ):
            with self.subTest(name=name):
                self.assertTrue(name_is_date(name))

    def test_a_name_ending_in_date_after_four_letters_is_a_date_name(self):
        for name in ("Birthdate", "closedate", "myBirthdate"):
            with self.subTest(name=name):
                self.assertTrue(name_is_date(name))

    def test_a_name_that_only_holds_date_inside_a_word_is_not_one(self):
        for name in (
            "Mandate",
            "Outdated",
            "Predate",
            "Dated",
            "Dates",
            "col2date",
            "Name",
            "Id",
            "",
        ):
            with self.subTest(name=name):
                self.assertFalse(name_is_date(name))

    def test_a_date_named_column_of_salesforce_datetimes_is_a_date(self):
        self.assertEqual(
            column_type(
                ["2024-01-31T10:00:00.000+0000", "2024-01-31T11:30:00Z"],
                name="CreatedDate",
            ),
            DATETIME2,
        )

    def test_a_date_named_column_may_mix_dates_and_datetimes(self):
        self.assertEqual(
            column_type(["2024-01-31", "2024-01-31 11:30:00", ""], name="ActivityDate"),
            DATETIME2,
        )

    def test_a_date_named_column_with_nothing_filled_in_is_a_date(self):
        self.assertEqual(column_type(["", "  "], name="CloseDate"), DATETIME2)
        self.assertEqual(column_type([], name="CloseDate"), DATETIME2)

    def test_the_name_rule_comes_before_the_other_rules(self):
        self.assertEqual(column_type(["20240131"], name="OrderDate"), DATETIME2)

    def test_a_date_named_column_of_numbers_stays_a_number(self):
        self.assertEqual(column_type(["1", "2"], name="DateCount"), BIGINT)

    def test_one_cell_that_does_not_parse_makes_the_column_text(self):
        self.assertEqual(
            column_type(["2024-01-31", "n/a"], name="CloseDate"), "nvarchar(50)"
        )

    def test_a_name_that_is_not_a_date_name_keeps_its_offsets_as_text(self):
        self.assertEqual(
            column_type(["2024-01-31T10:00:00.000+0000"], name="Created"),
            "nvarchar(50)",
        )

    def test_an_empty_name_is_refused(self):
        with self.assertRaises(ValueError):
            split_table_name("  ")
        with self.assertRaises(ValueError):
            split_table_name("sales.")
