"""Tests for reading a SOQL query: its table and its field list."""

import unittest

from soqlrunner.soql import (
    add_fields,
    field_names,
    find_select,
    remove_fields,
    set_table,
    table_name,
    table_problem,
)


class TableNameTest(unittest.TestCase):
    def test_the_table_is_the_word_after_from(self):
        self.assertEqual(table_name("SELECT Id FROM Account"), "Account")

    def test_the_keywords_are_found_in_any_case(self):
        self.assertEqual(table_name("select Id from Opportunity"), "Opportunity")

    def test_a_custom_object_name_is_kept_whole(self):
        self.assertEqual(table_name("SELECT Id FROM Custom_Object__c"), "Custom_Object__c")

    def test_a_where_clause_after_the_table_is_ignored(self):
        self.assertEqual(
            table_name("SELECT Id FROM Account WHERE Name = 'Bob'"), "Account"
        )

    def test_an_alias_after_the_table_is_ignored(self):
        self.assertEqual(table_name("SELECT Id FROM Account a"), "Account")

    def test_a_string_holding_the_word_from_is_ignored(self):
        self.assertEqual(
            table_name("SELECT Id FROM Account WHERE Name = 'from here'"), "Account"
        )

    def test_a_field_whose_name_starts_with_from_is_not_the_keyword(self):
        self.assertEqual(table_name("SELECT fromage FROM Account"), "Account")

    def test_a_subquery_in_the_field_list_is_skipped(self):
        self.assertEqual(
            table_name("SELECT Id, (SELECT Name FROM Contacts) FROM Account"), "Account"
        )

    def test_a_subquery_after_from_means_no_table(self):
        self.assertIsNone(table_name("SELECT Id FROM (SELECT Name FROM Contact)"))

    def test_no_from_means_no_table(self):
        self.assertIsNone(table_name("SELECT Id"))

    def test_from_with_nothing_after_it_means_no_table(self):
        self.assertIsNone(table_name("SELECT Id FROM"))

    def test_no_select_means_no_table(self):
        self.assertIsNone(table_name("FROM Account"))

    def test_an_empty_query_means_no_table(self):
        self.assertIsNone(table_name(""))


class FindSelectTest(unittest.TestCase):
    def test_the_span_is_the_text_between_select_and_from(self):
        query = "SELECT Id, Name FROM Account"

        found = find_select(query)

        self.assertEqual(query[found.start : found.end], " Id, Name ")
        self.assertEqual(found.table, "Account")

    def test_a_query_with_no_select_has_no_span(self):
        self.assertIsNone(find_select("FROM Account"))


class FieldNamesTest(unittest.TestCase):
    def test_the_names_are_the_comma_separated_parts(self):
        self.assertEqual(
            field_names("SELECT Id, Name,Amount FROM Account"),
            ("Id", "Name", "Amount"),
        )

    def test_a_subquery_stays_one_part(self):
        self.assertEqual(
            field_names("SELECT Id, (SELECT Name FROM Contacts) FROM Account"),
            ("Id", "(SELECT Name FROM Contacts)"),
        )

    def test_a_comma_inside_a_string_does_not_split(self):
        self.assertEqual(
            field_names("SELECT Id, 'a,b' FROM Account"), ("Id", "'a,b'")
        )

    def test_a_query_with_no_select_has_no_names(self):
        self.assertEqual(field_names("FROM Account"), ())


class AddFieldsTest(unittest.TestCase):
    def test_a_name_is_added_to_the_end_of_the_field_list(self):
        text, cursor = add_fields("SELECT Id FROM Account", ["Name"])

        self.assertEqual(text, "SELECT Id, Name FROM Account")
        self.assertEqual(cursor, len("SELECT Id, Name"))

    def test_several_names_keep_the_order_they_are_given_in(self):
        text, _cursor = add_fields("SELECT Id FROM Account", ["Name", "Amount"])

        self.assertEqual(text, "SELECT Id, Name, Amount FROM Account")

    def test_the_whitespace_before_from_is_kept(self):
        text, _cursor = add_fields("SELECT Id\nFROM Account", ["Name"])

        self.assertEqual(text, "SELECT Id, Name\nFROM Account")

    def test_a_list_that_already_ends_in_a_comma_gets_no_second_one(self):
        text, _cursor = add_fields("SELECT Id, FROM Account", ["Name"])

        self.assertEqual(text, "SELECT Id, Name FROM Account")

    def test_an_empty_list_is_filled(self):
        text, _cursor = add_fields("SELECT FROM Account", ["Id", "Name"])

        self.assertEqual(text, "SELECT Id, Name FROM Account")

    def test_an_empty_list_with_two_spaces_gets_one_on_each_side(self):
        text, cursor = add_fields("SELECT  FROM Account", ["Name"])

        self.assertEqual(text, "SELECT Name FROM Account")
        self.assertEqual(cursor, len("SELECT Name"))

    def test_a_list_of_only_a_star_is_replaced(self):
        text, _cursor = add_fields("SELECT * FROM Account", ["Id", "Name"])

        self.assertEqual(text, "SELECT Id, Name FROM Account")

    def test_a_name_already_in_the_list_is_skipped(self):
        text, _cursor = add_fields("SELECT Id, Name FROM Account", ["Name", "Amount"])

        self.assertEqual(text, "SELECT Id, Name, Amount FROM Account")

    def test_a_name_already_in_the_list_in_another_case_is_skipped(self):
        text, _cursor = add_fields(
            "SELECT id, NAME FROM Account", ["Id", "name", "Amount"]
        )

        self.assertEqual(text, "SELECT id, NAME, Amount FROM Account")

    def test_a_name_given_twice_is_added_once(self):
        text, _cursor = add_fields("SELECT Id FROM Account", ["Name", "Name"])

        self.assertEqual(text, "SELECT Id, Name FROM Account")

    def test_the_cursor_sits_after_the_last_name_added(self):
        text, cursor = add_fields("SELECT Id\n  FROM Account", ["Name", "Amount"])

        self.assertEqual(text, "SELECT Id, Name, Amount\n  FROM Account")
        self.assertEqual(text[cursor - len("Amount") : cursor], "Amount")

    def test_nothing_to_add_leaves_the_query_alone(self):
        self.assertIsNone(add_fields("SELECT Id FROM Account", ["Id"]))

    def test_an_empty_request_leaves_the_query_alone(self):
        self.assertIsNone(add_fields("SELECT Id FROM Account", []))

    def test_a_query_with_no_table_is_left_alone(self):
        self.assertIsNone(add_fields("SELECT Id", ["Name"]))


class SetTableTest(unittest.TestCase):
    def test_the_table_is_replaced(self):
        text, cursor = set_table("SELECT Id FROM Account", "Contact")

        self.assertEqual(text, "SELECT Id FROM Contact")
        self.assertEqual(cursor, len("SELECT Id FROM Contact"))

    def test_the_rest_of_the_query_is_kept(self):
        text, _cursor = set_table(
            "SELECT Id FROM Account WHERE Name = 'Bob'", "Contact"
        )

        self.assertEqual(text, "SELECT Id FROM Contact WHERE Name = 'Bob'")

    def test_the_keywords_are_found_in_any_case(self):
        text, _cursor = set_table("select Id from Account", "Contact")

        self.assertEqual(text, "select Id from Contact")

    def test_a_query_with_no_from_gets_one(self):
        text, cursor = set_table("SELECT Id", "Contact")

        self.assertEqual(text, "SELECT Id FROM Contact")
        self.assertEqual(cursor, len("SELECT Id FROM Contact"))

    def test_the_whitespace_at_the_end_is_dropped_before_the_from(self):
        text, _cursor = set_table("SELECT Id\n", "Contact")

        self.assertEqual(text, "SELECT Id FROM Contact")

    def test_a_query_with_no_select_is_left_alone(self):
        self.assertIsNone(set_table("FROM Account", "Contact"))

    def test_an_empty_query_is_left_alone(self):
        self.assertIsNone(set_table("", "Contact"))

    def test_a_from_that_names_no_table_is_left_alone(self):
        self.assertIsNone(
            set_table("SELECT Id FROM (SELECT Name FROM Contact)", "Account")
        )

    def test_a_from_with_nothing_after_it_gets_the_name(self):
        text, cursor = set_table("SELECT Id FROM", "Contact")

        self.assertEqual(text, "SELECT Id FROM Contact")
        self.assertEqual(cursor, len("SELECT Id FROM Contact"))

    def test_the_whitespace_after_a_bare_from_is_dropped(self):
        text, _cursor = set_table("SELECT id, name from ", "Contact")

        self.assertEqual(text, "SELECT id, name from Contact")

    def test_a_from_that_holds_something_else_is_left_alone(self):
        self.assertIsNone(set_table("SELECT Id FROM 'x'", "Contact"))


class TableProblemTest(unittest.TestCase):
    def test_a_query_that_names_a_table_has_no_problem(self):
        self.assertIsNone(table_problem("SELECT Id FROM Account"))

    def test_a_query_with_no_from_has_no_problem(self):
        self.assertIsNone(table_problem("SELECT Id"))

    def test_a_bare_from_has_no_problem(self):
        self.assertIsNone(table_problem("SELECT id, name from"))

    def test_a_query_with_no_select_says_so(self):
        self.assertEqual(
            table_problem("FROM Account"),
            "The query has no SELECT to put a table in.",
        )

    def test_a_from_that_holds_something_else_says_so(self):
        self.assertEqual(
            table_problem("SELECT Id FROM (SELECT Name FROM Contact)"),
            "The query's FROM already holds something a table name cannot replace.",
        )


class RemoveFieldsTest(unittest.TestCase):
    def test_a_name_is_taken_out_of_the_field_list(self):
        text, cursor = remove_fields("SELECT Id, Name FROM Account", ["Name"])

        self.assertEqual(text, "SELECT Id FROM Account")
        self.assertEqual(cursor, len("SELECT Id"))

    def test_a_name_is_matched_whatever_its_case(self):
        text, _cursor = remove_fields("SELECT Id, NAME FROM Account", ["name"])

        self.assertEqual(text, "SELECT Id FROM Account")

    def test_several_names_go_at_once_and_the_rest_keeps_its_order(self):
        text, _cursor = remove_fields(
            "SELECT Id, Name, Amount, Region__c FROM Account", ["Amount", "Id"]
        )

        self.assertEqual(text, "SELECT Name, Region__c FROM Account")

    def test_the_whitespace_around_the_list_is_kept(self):
        text, _cursor = remove_fields("SELECT Id, Name\nFROM Account", ["Name"])

        self.assertEqual(text, "SELECT Id\nFROM Account")

    def test_removing_everything_leaves_an_empty_list(self):
        text, cursor = remove_fields("SELECT Id, Name FROM Account", ["Id", "Name"])

        self.assertEqual(text, "SELECT  FROM Account")
        self.assertEqual(cursor, len("SELECT "))

    def test_a_name_that_is_not_there_changes_nothing(self):
        self.assertIsNone(remove_fields("SELECT Id FROM Account", ["Name"]))

    def test_an_empty_request_changes_nothing(self):
        self.assertIsNone(remove_fields("SELECT Id FROM Account", []))

    def test_a_query_with_no_table_is_left_alone(self):
        self.assertIsNone(remove_fields("SELECT Id", ["Id"]))


if __name__ == "__main__":
    unittest.main()
