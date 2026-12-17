"""Example objects tool for the SOQL Runner.

It prints the list of objects, in the format the runner reads: a header line,
a rule of dashes, then one row per object with the API name, the label, and
True or False for custom, queryable, createable, updateable and deletable.

This is a stand-in so the objects picker can be tried before a real tool is
pointed at. Point the [objects] section of the configuration at your own script
to replace it. A real tool would ask the org; this one prints the same list
whatever it is asked for.
"""

from __future__ import annotations

import argparse
import sys

HEADER = (
    f"{'API Name':<51}{'Label':<46}{'Custom':<9}{'Queryable':<11}"
    f"{'Createable':<11}{'Updateable':<11}Deletable"
)
RULE = "-" * 150

# API name, label, custom, queryable, createable, updateable, deletable
OBJECTS = (
    ("AIPredictionEvent", "AI Prediction Event", False, False, False, False, False),
    ("AcceptedEventRelation", "Accepted Event Relation", False, True, False, False, False),
    ("Account", "Account", False, True, True, True, True),
    ("AccountChangeEvent", "Account Change Event", False, False, False, False, False),
    ("AccountContactRelation", "Account Contact Relationship", False, True, True, True, True),
    ("AccountContactRole", "Account Contact Role", False, True, True, True, True),
    ("AccountContactRoleChangeEvent", "Account Contact Role Change Event", False, False, False, False, False),
    ("AccountFeed", "Account Feed", False, True, False, False, True),
    ("AccountHistory", "Account History", False, True, False, False, False),
    ("AccountPartner", "Account Partner", False, True, True, False, True),
    ("AccountShare", "Account Share", False, True, True, True, True),
    ("ActionLinkGroupTemplate", "Action Link Group Template", False, True, True, True, True),
    ("ActionLinkTemplate", "Action Link Template", False, True, True, True, True),
    ("ActivityHistory", "Activity History", False, False, False, False, False),
    ("AdditionalNumber", "Additional Directory Number", False, True, True, True, True),
    ("Address", "Address", False, True, True, True, True),
    ("AddressHistory", "Address History", False, True, False, False, False),
    ("AggregateResult", "Aggregate Result", False, False, False, False, False),
    ("Announcement", "Announcement", False, True, True, True, True),
    ("ApexClass", "Apex Class", False, True, True, True, True),
    ("ApexComponent", "Visualforce Component", False, True, True, True, True),
    ("ApexEmailNotification", "Apex Email Notification", False, True, True, True, True),
    ("ApexLog", "Apex Debug Log", False, True, False, False, True),
)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Example objects tool.")
    parser.add_argument("--login", required=True, help="the login that was selected")
    args = parser.parse_args(argv)

    print(f"login: {args.login}")
    print()
    print(HEADER)
    print(RULE)
    for name, label, custom, queryable, createable, updateable, deletable in OBJECTS:
        print(
            f"{name:<51}{label:<46}{str(custom):<9}{str(queryable):<11}"
            f"{str(createable):<11}{str(updateable):<11}{deletable}"
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
