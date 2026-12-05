"""Domain models for horse records and their parent relationships."""

from __future__ import annotations

from dataclasses import asdict, dataclass


@dataclass(frozen=True, slots=True)
class HorseRecord:
    horse_id: int
    name: str
    birth_date: str | None
    sex: str | None
    breed: str | None
    coat_color: str | None
    brk_number: str | None
    owner_name: str | None
    birth_country: str | None
    sire_id: int | None
    sire_name: str | None
    dam_id: int | None
    dam_name: str | None
    recorded_children_count: int | None
    source_url: str

    def as_row(self) -> dict[str, str | int | None]:
        return asdict(self)


@dataclass(frozen=True, slots=True)
class ParentRelationship:
    child_id: int
    child_name: str
    parent_id: int
    parent_name: str
    relationship_type: str
    source_url: str

    def as_row(self, *, parent_in_sample: bool) -> dict[str, str | int | bool]:
        row = asdict(self)
        row["parent_in_sample"] = parent_in_sample
        return row


@dataclass(frozen=True, slots=True)
class ValidationIssue:
    severity: str
    entity_type: str
    entity_id: int
    field: str
    message: str

    def as_row(self) -> dict[str, str | int]:
        return asdict(self)
