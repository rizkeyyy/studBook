"""Data-quality checks for records and foreign-key-like parent links."""

from __future__ import annotations

from collections.abc import Iterable

from studbook_scraper.models import HorseRecord, ParentRelationship, ValidationIssue


def validate(
    records: Iterable[HorseRecord], relationships: Iterable[ParentRelationship]
) -> list[ValidationIssue]:
    records = list(records)
    relationships = list(relationships)
    issues: list[ValidationIssue] = []
    records_by_id: dict[int, HorseRecord] = {}

    for record in records:
        if record.horse_id in records_by_id:
            issues.append(
                ValidationIssue("error", "horse", record.horse_id, "horse_id", "Duplicate horse ID")
            )
        records_by_id[record.horse_id] = record
        if not record.name:
            issues.append(
                ValidationIssue("error", "horse", record.horse_id, "name", "Name is empty")
            )
        for prefix in ("sire", "dam"):
            parent_id = getattr(record, f"{prefix}_id")
            parent_name = getattr(record, f"{prefix}_name")
            if (parent_id is None) != (parent_name is None):
                issues.append(
                    ValidationIssue(
                        "error",
                        "horse",
                        record.horse_id,
                        prefix,
                        "Parent ID and parent name must either both exist or both be empty",
                    )
                )

    for relationship in relationships:
        parent = records_by_id.get(relationship.parent_id)
        if parent is not None and parent.name.casefold() != relationship.parent_name.casefold():
            issues.append(
                ValidationIssue(
                    "error",
                    "relationship",
                    relationship.child_id,
                    relationship.relationship_type,
                    f"Parent ID {relationship.parent_id} resolves to '{parent.name}', not "
                    f"'{relationship.parent_name}'",
                )
            )
    return issues
