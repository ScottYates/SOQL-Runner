"""Example schema tool for the SOQL Runner.

It prints the schema of the table it is asked for, in the format the runner
reads: a header line, a rule of dashes, then one row per field with the API
name, the type, the length, whether it is required, whether it is custom, and
the label.

This is a stand-in so the field picker can be tried before a real tool is
pointed at. Point the [schema] section of the configuration at your own script
to replace it. A real tool would look the table up; this one prints the same
few fields whatever it is asked for.
"""

from __future__ import annotations

import argparse
import sys

HEADER = f"{'API Name':<50}{'Type':<16}{'Length':<9}{'Required':<11}{'Custom':<9}Label"
RULE = "-" * 140

# API name, type, length, required, custom, label
FIELDS = (
    ("Id", "id", 18, False, False, "Record ID"),
    ("Name", "string", 255, True, False, "Name"),
    ("CreatedDate", "datetime", 0, False, False, "Created Date"),
    ("LastModifiedDate", "datetime", 0, False, False, "Last Modified Date"),
    ("OwnerId", "reference", 18, False, False, "Owner ID"),
    ("Description", "textarea", 32000, False, False, "Description"),
    ("External_Id__c", "string", 80, False, True, "External Id"),
    ("Region__c", "picklist", 255, False, True, "Region"),
    ("Amount__c", "currency", 0, False, True, "Amount"),
    ("Active__c", "boolean", 0, True, True, "Active"),
)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Example schema tool.")
    parser.add_argument("--login", required=True, help="the login that was selected")
    parser.add_argument("--table", required=True, help="the table to describe")
    args = parser.parse_args(argv)

    print(f"login: {args.login}")
    print(f"table: {args.table}")
    print()
    print(HEADER)
    print(RULE)
    for name, kind, length, required, custom, label in FIELDS:
        print(
            f"{name:<50}{kind:<16}{length:<9}{str(required):<11}"
            f"{str(custom):<9}{label}"
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
