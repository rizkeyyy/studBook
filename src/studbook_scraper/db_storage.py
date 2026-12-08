"""PostgreSQL staging writer and Indonesian date parsing for horse records."""

from __future__ import annotations

import re
from collections.abc import Iterable
from datetime import date
from typing import Any

import psycopg
from psycopg import sql
from psycopg.types.json import Jsonb

from studbook_scraper.config import Settings
from studbook_scraper.models import HorseRecord, ParentRelationship
from studbook_scraper.reconciliation import normalize_owner_name

SOURCE_NAME = "studbook_or_id"

_INDONESIAN_MONTHS = {
    "januari": 1,
    "jan": 1,
    "februari": 2,
    "pebruari": 2,
    "feb": 2,
    "maret": 3,
    "mar": 3,
    "april": 4,
    "apr": 4,
    "mei": 5,
    "juni": 6,
    "jun": 6,
    "juli": 7,
    "jul": 7,
    "agustus": 8,
    "agu": 8,
    "ags": 8,
    "september": 9,
    "sep": 9,
    "oktober": 10,
    "okt": 10,
    "november": 11,
    "nopember": 11,
    "nov": 11,
    "desember": 12,
    "des": 12,
}

_DMY_TEXT_RE = re.compile(r"^(\d{1,2})\s+([A-Za-z]+)\s+(\d{4})$")
_ISO_DATE_RE = re.compile(r"^(\d{4})-(\d{1,2})-(\d{1,2})$")
_DMY_NUMERIC_RE = re.compile(r"^(\d{1,2})[-/](\d{1,2})[-/](\d{4})$")


def parse_indonesian_date(raw: str | None) -> date | None:
    """Parse full dates like '4 Desember 2013' into a date; return None for year-only/unknown."""
    if not raw:
        return None
    text = " ".join(raw.strip().split())
    if not text:
        return None

    match = _DMY_TEXT_RE.match(text)
    if match:
        day_str, month_name, year_str = match.groups()
        month = _INDONESIAN_MONTHS.get(month_name.casefold())
        if month is None:
            return None
        return _safe_date(int(year_str), month, int(day_str))

    match = _ISO_DATE_RE.match(text)
    if match:
        year_str, month_str, day_str = match.groups()
        return _safe_date(int(year_str), int(month_str), int(day_str))

    match = _DMY_NUMERIC_RE.match(text)
    if match:
        day_str, month_str, year_str = match.groups()
        return _safe_date(int(year_str), int(month_str), int(day_str))

    return None


def _safe_date(year: int, month: int, day: int) -> date | None:
    try:
        return date(year, month, day)
    except ValueError:
        return None


class StagingDatabaseWriter:
    """Upserts scraped horse and relationship records into PostgreSQL staging tables."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._connection: psycopg.Connection | None = None

    def __enter__(self) -> StagingDatabaseWriter:
        missing = [
            name
            for name, value in (
                ("DB_HOST", self._settings.db_host),
                ("DB_USER", self._settings.db_user),
                ("DB_NAME", self._settings.db_name),
            )
            if not value
        ]
        if missing:
            raise ValueError(
                f"Missing required database settings: {', '.join(missing)}"
            )

        self._connection = psycopg.connect(
            host=self._settings.db_host,
            port=self._settings.db_port,
            user=self._settings.db_user,
            password=self._settings.db_password,
            dbname=self._settings.db_name,
            connect_timeout=self._settings.database_connect_timeout_seconds,
            application_name="studbook-scraper",
        )
        with self._connection.cursor() as cursor:
            cursor.execute(
                sql.SQL("SET search_path TO {}, public").format(
                    sql.Identifier(self._settings.database_schema)
                )
            )
        self._connection.commit()
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def close(self) -> None:
        if self._connection is not None:
            self._connection.close()
            self._connection = None

    @property
    def _conn(self) -> psycopg.Connection:
        if self._connection is None:
            raise RuntimeError("StagingDatabaseWriter must be used as a context manager")
        return self._connection

    def fetch_existing_source_ids(self, source_name: str = SOURCE_NAME) -> set[int]:
        with self._conn.cursor() as cursor:
            cursor.execute(
                """
                SELECT source_horse_id
                FROM scraped_horses_staging
                WHERE source_name = %s
                """,
                (source_name,),
            )
            return {int(row[0]) for row in cursor.fetchall()}

    def preview_staging(self, limit: int = 5) -> dict[str, object]:
        if limit < 1:
            raise ValueError("limit must be at least 1")
        columns = [
            "id",
            "source_horse_id",
            "name",
            "birth_date",
            "birth_date_raw",
            "sex",
            "sire_source_id",
            "dam_source_id",
            "import_batch_id",
        ]
        select_cols = ", ".join(columns)
        with self._conn.cursor() as cursor:
            cursor.execute(
                """
                SELECT COUNT(*), MIN(source_horse_id), MAX(source_horse_id)
                FROM scraped_horses_staging
                """
            )
            horses_count, min_id, max_id = cursor.fetchone() or (0, None, None)

            cursor.execute("SELECT COUNT(*) FROM scraped_horse_relationships_staging")
            rel_count = (cursor.fetchone() or (0,))[0]

            cursor.execute(
                f"""
                SELECT {select_cols}
                FROM scraped_horses_staging
                ORDER BY source_horse_id ASC
                LIMIT %s
                """,
                (limit,),
            )
            head_rows = [dict(zip(columns, row)) for row in cursor.fetchall()]

            cursor.execute(
                f"""
                SELECT {select_cols}
                FROM scraped_horses_staging
                ORDER BY source_horse_id DESC
                LIMIT %s
                """,
                (limit,),
            )
            tail_rows = [dict(zip(columns, row)) for row in reversed(cursor.fetchall())]

        return {
            "horses_count": int(horses_count),
            "relationships_count": int(rel_count),
            "min_source_horse_id": min_id,
            "max_source_horse_id": max_id,
            "head": head_rows,
            "tail": tail_rows,
        }

    def upsert_horse(
        self,
        record: HorseRecord,
        relationships: Iterable[ParentRelationship],
        *,
        import_batch_id: str,
        source_name: str = SOURCE_NAME,
    ) -> int:
        parsed_birth_date = parse_indonesian_date(record.birth_date)
        with self._conn.cursor() as cursor:
            cursor.execute(
                """
                INSERT INTO scraped_horses_staging (
                    import_batch_id,
                    source_name,
                    source_horse_id,
                    source_url,
                    name,
                    birth_date,
                    birth_date_raw,
                    sex,
                    breed_raw,
                    coat_color_raw,
                    brk_number,
                    owner_name_raw,
                    birth_country_raw,
                    sire_source_id,
                    sire_name_raw,
                    dam_source_id,
                    dam_name_raw,
                    recorded_children_count,
                    raw_payload,
                    updated_at
                )
                VALUES (
                    %s, %s, %s, %s, %s, %s, %s, %s, %s, %s,
                    %s, %s, %s, %s, %s, %s, %s, %s, %s, NOW()
                )
                ON CONFLICT (source_name, source_horse_id)
                DO UPDATE SET
                    import_batch_id = EXCLUDED.import_batch_id,
                    source_url = EXCLUDED.source_url,
                    name = EXCLUDED.name,
                    birth_date = EXCLUDED.birth_date,
                    birth_date_raw = EXCLUDED.birth_date_raw,
                    sex = EXCLUDED.sex,
                    breed_raw = EXCLUDED.breed_raw,
                    coat_color_raw = EXCLUDED.coat_color_raw,
                    brk_number = EXCLUDED.brk_number,
                    owner_name_raw = EXCLUDED.owner_name_raw,
                    birth_country_raw = EXCLUDED.birth_country_raw,
                    sire_source_id = EXCLUDED.sire_source_id,
                    sire_name_raw = EXCLUDED.sire_name_raw,
                    dam_source_id = EXCLUDED.dam_source_id,
                    dam_name_raw = EXCLUDED.dam_name_raw,
                    recorded_children_count = EXCLUDED.recorded_children_count,
                    raw_payload = EXCLUDED.raw_payload,
                    updated_at = NOW()
                RETURNING id
                """,
                (
                    import_batch_id,
                    source_name,
                    record.horse_id,
                    record.source_url,
                    record.name,
                    parsed_birth_date,
                    record.birth_date,
                    record.sex,
                    record.breed,
                    record.coat_color,
                    record.brk_number,
                    record.owner_name,
                    record.birth_country,
                    record.sire_id,
                    record.sire_name,
                    record.dam_id,
                    record.dam_name,
                    record.recorded_children_count,
                    Jsonb(record.as_row()),
                ),
            )
            row = cursor.fetchone()
            assert row is not None
            scraped_horse_id = int(row[0])

            for rel in relationships:
                cursor.execute(
                    """
                    INSERT INTO scraped_horse_relationships_staging (
                        scraped_horse_id,
                        parent_source_id,
                        parent_name_raw,
                        relationship_type,
                        source_url,
                        parent_in_sample,
                        updated_at
                    )
                    VALUES (%s, %s, %s, %s, %s, FALSE, NOW())
                    ON CONFLICT (scraped_horse_id, relationship_type)
                    DO UPDATE SET
                        parent_source_id = EXCLUDED.parent_source_id,
                        parent_name_raw = EXCLUDED.parent_name_raw,
                        source_url = EXCLUDED.source_url,
                        updated_at = NOW()
                    """,
                    (
                        scraped_horse_id,
                        rel.parent_id,
                        rel.parent_name,
                        rel.relationship_type,
                        rel.source_url,
                    ),
                )
        self._conn.commit()
        return scraped_horse_id

    def sync_scraped_source_links(self) -> dict[str, int]:
        """Create links using only actual Stud Book scrape records.

        The existing staging database's dummy `horses` and owner data are never
        queried or updated here.
        """
        with self._conn.cursor() as cursor:
            cursor.execute(
                """
                UPDATE scraped_horse_relationships_staging
                SET parent_scraped_horse_id = NULL,
                    parent_in_sample = FALSE,
                    updated_at = NOW()
                """
            )
            cursor.execute(
                """
                UPDATE scraped_horse_relationships_staging AS relation
                SET parent_scraped_horse_id = parent.id,
                    parent_in_sample = TRUE,
                    updated_at = NOW()
                FROM scraped_horses_staging AS child,
                     scraped_horses_staging AS parent
                WHERE relation.scraped_horse_id = child.id
                  AND parent.source_name = child.source_name
                  AND parent.source_horse_id = relation.parent_source_id
                  AND relation.parent_source_id IS NOT NULL
                """
            )
            pedigree_links = cursor.rowcount

            cursor.execute(
                """
                SELECT id, owner_name_raw, source_url
                FROM scraped_horses_staging
                WHERE NULLIF(BTRIM(owner_name_raw), '') IS NOT NULL
                """
            )
            source_horses = cursor.fetchall()

            owner_display_names: dict[str, str] = {}
            source_owner_links: list[tuple[int, str, str, str]] = []
            for horse_id, owner_name_raw, source_url in source_horses:
                raw_name = str(owner_name_raw).strip()
                normalized_name = normalize_owner_name(raw_name)
                if not normalized_name:
                    continue
                owner_display_names.setdefault(normalized_name, raw_name)
                source_owner_links.append(
                    (int(horse_id), normalized_name, raw_name, str(source_url))
                )

            cursor.executemany(
                """
                INSERT INTO scraped_source_owners (
                    source_name, normalized_name, display_name, updated_at
                ) VALUES (%s, %s, %s, NOW())
                ON CONFLICT (source_name, normalized_name)
                DO UPDATE SET updated_at = NOW()
                """,
                [
                    (SOURCE_NAME, normalized_name, display_name)
                    for normalized_name, display_name in owner_display_names.items()
                ],
            )
            cursor.execute(
                """
                SELECT id, normalized_name
                FROM scraped_source_owners
                WHERE source_name = %s
                """,
                (SOURCE_NAME,),
            )
            owner_ids = {str(name): int(owner_id) for owner_id, name in cursor.fetchall()}

            cursor.executemany(
                """
                INSERT INTO scraped_source_horse_owner_links (
                    scraped_horse_id, scraped_owner_id, owner_name_raw, source_url, updated_at
                ) VALUES (%s, %s, %s, %s, NOW())
                ON CONFLICT (scraped_horse_id)
                DO UPDATE SET
                    scraped_owner_id = EXCLUDED.scraped_owner_id,
                    owner_name_raw = EXCLUDED.owner_name_raw,
                    source_url = EXCLUDED.source_url,
                    updated_at = NOW()
                """,
                [
                    (horse_id, owner_ids[normalized_name], raw_name, source_url)
                    for horse_id, normalized_name, raw_name, source_url in source_owner_links
                ],
            )
        self._conn.commit()
        return {
            "pedigree_links": pedigree_links,
            "local_owners": len(owner_display_names),
            "owner_links": len(source_owner_links),
        }

    def scraped_source_summary(self) -> dict[str, Any]:
        """Return report metrics from real scrape tables only."""
        with self._conn.cursor() as cursor:
            cursor.execute(
                """
                SELECT
                    COUNT(*),
                    COUNT(*) FILTER (WHERE NULLIF(BTRIM(owner_name_raw), '') IS NOT NULL),
                    COUNT(*) FILTER (WHERE NULLIF(BTRIM(owner_name_raw), '') IS NULL)
                FROM scraped_horses_staging
                """
            )
            horses_total, owners_reported, owners_missing = cursor.fetchone()
            cursor.execute(
                """
                SELECT relationship_type, COUNT(*),
                       COUNT(*) FILTER (WHERE parent_scraped_horse_id IS NOT NULL)
                FROM scraped_horse_relationships_staging
                GROUP BY relationship_type
                """
            )
            relationship_counts = {row[0]: (int(row[1]), int(row[2])) for row in cursor.fetchall()}
            cursor.execute("SELECT COUNT(*) FROM scraped_source_owners")
            local_owners = int((cursor.fetchone() or (0,))[0])

        sire_total, sire_linked = relationship_counts.get("sire", (0, 0))
        dam_total, dam_linked = relationship_counts.get("dam", (0, 0))
        relationships_total = sire_total + dam_total
        relationships_linked = sire_linked + dam_linked
        return {
            "horses_total": int(horses_total),
            "owners_reported": int(owners_reported),
            "owners_missing": int(owners_missing),
            "local_owners": local_owners,
            "sire_total": sire_total,
            "sire_linked": sire_linked,
            "dam_total": dam_total,
            "dam_linked": dam_linked,
            "relationships_total": relationships_total,
            "relationships_linked": relationships_linked,
            "relationships_unresolved": relationships_total - relationships_linked,
        }
