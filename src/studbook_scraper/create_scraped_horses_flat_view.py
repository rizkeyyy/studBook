"""Create a one-row-per-scraped-horse view with SBI sire and dam IDs.

The view reads only the scraper-owned staging tables. It does not use the
existing `horses` table, modify scraped records, or copy data.
"""

from __future__ import annotations

import argparse

import psycopg
from dotenv import load_dotenv
from psycopg import sql

from studbook_scraper.config import Settings


VIEW_NAME = "scraped_horses_linked_v"

DDL = sql.SQL(
    """
    CREATE OR REPLACE VIEW {} AS
    SELECT
        horse.id AS scraped_horse_id,
        horse.source_name,
        horse.source_horse_id,
        horse.name,
        horse.birth_date,
        horse.birth_date_raw,
        horse.sex,
        horse.breed_raw,
        horse.coat_color_raw,
        horse.brk_number,
        horse.owner_name_raw,
        horse.birth_country_raw,
        sire.parent_source_id AS stallion_id,
        sire.parent_name_raw AS stallion_name,
        sire.parent_scraped_horse_id AS stallion_scraped_horse_id,
        dam.parent_source_id AS broodmare_id,
        dam.parent_name_raw AS broodmare_name,
        dam.parent_scraped_horse_id AS broodmare_scraped_horse_id,
        horse.recorded_children_count,
        horse.source_url,
        horse.import_batch_id
    FROM scraped_horses_staging AS horse
    LEFT JOIN scraped_horse_relationships_staging AS sire
        ON sire.scraped_horse_id = horse.id
       AND sire.relationship_type = 'sire'
    LEFT JOIN scraped_horse_relationships_staging AS dam
        ON dam.scraped_horse_id = horse.id
       AND dam.relationship_type = 'dam'
    """
)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Create a read-only one-row-per-scraped-horse PostgreSQL view."
    )
    parser.add_argument(
        "--commit",
        action="store_true",
        help="Create or replace the view. Without this flag, only validate the SQL connection.",
    )
    return parser.parse_args()


def main() -> None:
    load_dotenv(".env")
    args = parse_args()
    settings = Settings.from_env()
    missing = [
        name
        for name, value in (
            ("DB_HOST", settings.db_host),
            ("DB_USER", settings.db_user),
            ("DB_NAME", settings.db_name),
        )
        if not value
    ]
    if missing:
        raise SystemExit(f"Missing required DB settings: {', '.join(missing)}")

    with psycopg.connect(
        host=settings.db_host,
        port=settings.db_port,
        user=settings.db_user,
        password=settings.db_password,
        dbname=settings.db_name,
        connect_timeout=settings.database_connect_timeout_seconds,
        application_name="studbook-create-linked-horses-view",
    ) as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                sql.SQL("SET LOCAL search_path TO {}, public").format(
                    sql.Identifier(settings.database_schema)
                )
            )
            if args.commit:
                cursor.execute(DDL.format(sql.Identifier(VIEW_NAME)))
                cursor.execute(
                    sql.SQL("SELECT COUNT(*) FROM {} LIMIT 1").format(
                        sql.Identifier(VIEW_NAME)
                    )
                )
                row_count = int(cursor.fetchone()[0])
                connection.commit()
                print(f"View {VIEW_NAME} created. Rows currently visible: {row_count}")
            else:
                cursor.execute(
                    """
                    SELECT table_name
                    FROM information_schema.tables
                    WHERE table_schema = %s
                      AND table_name IN (
                          'scraped_horses_staging',
                          'scraped_horse_relationships_staging'
                      )
                    ORDER BY table_name
                    """,
                    (settings.database_schema,),
                )
                tables = [row[0] for row in cursor.fetchall()]
                if len(tables) != 2:
                    raise SystemExit(
                        "Required scraper tables not found in configured schema: "
                        + ", ".join(tables)
                    )
                connection.rollback()
                print(
                    f"Pre-check passed for {settings.database_schema}. "
                    f"Run with --commit to create view {VIEW_NAME}."
                )


if __name__ == "__main__":
    main()
