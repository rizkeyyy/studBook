"""Small, bounded sampling crawl and resumable full-crawl database ingestion."""

from __future__ import annotations

from collections.abc import Iterable
from pathlib import Path
from typing import Protocol

import httpx

from studbook_scraper.client import CircuitBreakerOpenError, StudbookClient
from studbook_scraper.models import HorseRecord, ParentRelationship
from studbook_scraper.parser import parent_relationships, parse_horse_page
from studbook_scraper.storage import write_csv
from studbook_scraper.validation import validate

HORSE_COLUMNS = list(HorseRecord.__dataclass_fields__)
RELATIONSHIP_COLUMNS = [*ParentRelationship.__dataclass_fields__, "parent_in_sample"]
ISSUE_COLUMNS = ["severity", "entity_type", "entity_id", "field", "message"]
ERROR_COLUMNS = ["horse_id", "error_type", "message"]


def crawl_sample(client: StudbookClient, horse_ids: range, output_dir: Path) -> dict[str, int]:
    if len(horse_ids) > 20:
        raise ValueError(
            "Sample crawl is limited to 20 IDs. Implement a reviewed full-crawl mode first."
        )

    records: list[HorseRecord] = []
    errors: list[dict[str, str | int]] = []
    for horse_id in horse_ids:
        try:
            record = parse_horse_page(client.fetch_horse_page(horse_id), horse_id)
        except httpx.HTTPError as error:
            errors.append(
                {"horse_id": horse_id, "error_type": type(error).__name__, "message": str(error)}
            )
            continue
        if record is None:
            errors.append(
                {
                    "horse_id": horse_id,
                    "error_type": "InvalidHorsePage",
                    "message": "No horse identity block was found",
                }
            )
            continue
        records.append(record)

    relationships = [
        relationship for record in records for relationship in parent_relationships(record)
    ]
    record_ids = {record.horse_id for record in records}
    issues = validate(records, relationships)

    write_csv(output_dir / "horses.csv", HORSE_COLUMNS, (record.as_row() for record in records))
    write_csv(
        output_dir / "relationships.csv",
        RELATIONSHIP_COLUMNS,
        (
            relationship.as_row(parent_in_sample=relationship.parent_id in record_ids)
            for relationship in relationships
        ),
    )
    write_csv(
        output_dir / "validation_issues.csv", ISSUE_COLUMNS, (issue.as_row() for issue in issues)
    )
    write_csv(output_dir / "errors.csv", ERROR_COLUMNS, errors)
    return {
        "records": len(records),
        "relationships": len(relationships),
        "issues": len(issues),
        "errors": len(errors),
    }


class DatabaseWriter(Protocol):
    def fetch_existing_source_ids(self) -> set[int]: ...

    def upsert_horse(
        self,
        record: HorseRecord,
        relationships: Iterable[ParentRelationship],
        *,
        import_batch_id: str,
    ) -> int: ...


def crawl_to_database(
    client: StudbookClient,
    db_writer: DatabaseWriter,
    horse_ids: range,
    *,
    import_batch_id: str,
    log_dir: Path,
    resume: bool = True,
    progress_every: int = 50,
) -> dict[str, int | bool | None]:
    """Resumable sequential crawl that upserts records directly into PostgreSQL staging."""
    existing_ids = db_writer.fetch_existing_source_ids() if resume else set()
    errors: list[dict[str, str | int]] = []
    saved = 0
    skipped_existing = 0
    missing_or_invalid = 0
    stopped_early = False
    last_id: int | None = None
    total = len(horse_ids)

    try:
        for index, horse_id in enumerate(horse_ids, start=1):
            last_id = horse_id
            if horse_id in existing_ids:
                skipped_existing += 1
                continue

            try:
                html = client.fetch_horse_page(horse_id)
            except CircuitBreakerOpenError as error:
                stopped_early = True
                errors.append(
                    {
                        "horse_id": horse_id,
                        "error_type": type(error).__name__,
                        "message": str(error),
                    }
                )
                print(
                    f"[STOP] Circuit breaker triggered at horse_id={horse_id}: {error}"
                )
                break
            except httpx.HTTPStatusError as error:
                status = error.response.status_code
                if status == 404:
                    missing_or_invalid += 1
                errors.append(
                    {
                        "horse_id": horse_id,
                        "error_type": f"HTTP_{status}",
                        "message": str(error),
                    }
                )
                continue
            except httpx.HTTPError as error:
                errors.append(
                    {
                        "horse_id": horse_id,
                        "error_type": type(error).__name__,
                        "message": str(error),
                    }
                )
                continue

            record = parse_horse_page(html, horse_id)
            if record is None:
                missing_or_invalid += 1
                errors.append(
                    {
                        "horse_id": horse_id,
                        "error_type": "InvalidHorsePage",
                        "message": "No horse identity block was found",
                    }
                )
                continue

            relationships = list(parent_relationships(record))
            db_writer.upsert_horse(record, relationships, import_batch_id=import_batch_id)
            saved += 1
            existing_ids.add(horse_id)

            if progress_every > 0 and index % progress_every == 0:
                print(
                    f"Progress {index}/{total} (last_id={horse_id}): "
                    f"saved={saved}, skipped={skipped_existing}, "
                    f"missing={missing_or_invalid}, errors={len(errors)}"
                )
    except KeyboardInterrupt:
        stopped_early = True
        print(f"\n[INTERRUPTED] Stopped cleanly at horse_id={last_id}.")
    finally:
        if errors:
            write_csv(log_dir / f"crawl_{import_batch_id}_errors.csv", ERROR_COLUMNS, errors)

    return {
        "saved": saved,
        "skipped_existing": skipped_existing,
        "missing_or_invalid": missing_or_invalid,
        "errors": len(errors),
        "stopped_early": stopped_early,
        "last_id": last_id,
    }
