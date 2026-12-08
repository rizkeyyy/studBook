import argparse

import psycopg
from dotenv import load_dotenv
from psycopg import sql

from studbook_scraper.config import Settings

DDL = """
CREATE TABLE IF NOT EXISTS scraped_horses_staging (
    id BIGSERIAL PRIMARY KEY,

    import_batch_id VARCHAR(64) NOT NULL,
    source_name VARCHAR(64) NOT NULL DEFAULT 'studbook_or_id',
    source_horse_id BIGINT NOT NULL,
    source_url TEXT NOT NULL,

    name VARCHAR(255) NOT NULL,
    birth_date DATE NULL,
    birth_date_raw VARCHAR(100) NULL,
    sex VARCHAR(50) NULL,
    breed_raw VARCHAR(100) NULL,
    coat_color_raw VARCHAR(100) NULL,
    brk_number VARCHAR(100) NULL,
    owner_name_raw VARCHAR(255) NULL,
    birth_country_raw VARCHAR(100) NULL,

    sire_source_id BIGINT NULL,
    sire_name_raw VARCHAR(255) NULL,
    dam_source_id BIGINT NULL,
    dam_name_raw VARCHAR(255) NULL,
    recorded_children_count INTEGER NULL,

    matched_horse_id INTEGER NULL
        REFERENCES horses(id)
        ON DELETE SET NULL,

    match_method VARCHAR(50) NULL,
    match_score NUMERIC(5, 2) NULL,

    match_status VARCHAR(30) NOT NULL DEFAULT 'PENDING_MATCH'
        CHECK (
            match_status IN (
                'PENDING_MATCH',
                'MATCHED',
                'NEEDS_REVIEW',
                'NO_MATCH'
            )
        ),

    merge_status VARCHAR(30) NOT NULL DEFAULT 'PENDING'
        CHECK (
            merge_status IN (
                'PENDING',
                'MERGED',
                'CREATED_NEW',
                'IGNORED'
            )
        ),

    raw_payload JSONB NULL,
    merge_payload JSONB NULL,

    merged_at TIMESTAMP NULL,
    merged_by_user_id INTEGER NULL,

    created_at TIMESTAMP NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMP NOT NULL DEFAULT NOW(),

    CONSTRAINT scraped_horses_staging_source_unique
        UNIQUE (source_name, source_horse_id)
);

CREATE INDEX IF NOT EXISTS idx_scraped_horses_staging_name
    ON scraped_horses_staging (name);

CREATE INDEX IF NOT EXISTS idx_scraped_horses_staging_match_status
    ON scraped_horses_staging (match_status);

CREATE INDEX IF NOT EXISTS idx_scraped_horses_staging_matched_horse
    ON scraped_horses_staging (matched_horse_id);


CREATE TABLE IF NOT EXISTS scraped_horse_relationships_staging (
    id BIGSERIAL PRIMARY KEY,

    scraped_horse_id BIGINT NOT NULL
        REFERENCES scraped_horses_staging(id)
        ON DELETE CASCADE,

    parent_source_id BIGINT NULL,
    parent_name_raw VARCHAR(255) NOT NULL,

    parent_horse_id INTEGER NULL
        REFERENCES horses(id)
        ON DELETE SET NULL,

    relationship_type VARCHAR(10) NOT NULL
        CHECK (relationship_type IN ('sire', 'dam')),

    source_url TEXT NULL,
    parent_in_sample BOOLEAN NOT NULL DEFAULT FALSE,

    created_at TIMESTAMP NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMP NOT NULL DEFAULT NOW(),

    CONSTRAINT scraped_horse_relationship_unique
        UNIQUE (scraped_horse_id, relationship_type)
);

CREATE INDEX IF NOT EXISTS idx_scraped_relationships_parent_source
    ON scraped_horse_relationships_staging (parent_source_id);

-- This column links only to another real scraped record. It never uses the
-- existing dummy horses table in the staging database.
ALTER TABLE scraped_horse_relationships_staging
    ADD COLUMN IF NOT EXISTS parent_scraped_horse_id BIGINT NULL
        REFERENCES scraped_horses_staging(id)
        ON DELETE SET NULL;

CREATE INDEX IF NOT EXISTS idx_scraped_relationships_parent_scraped
    ON scraped_horse_relationships_staging (parent_scraped_horse_id);


-- Owner entities are generated exclusively from owner_name_raw in the real
-- Stud Book scrape; no existing/dummy owner data is consulted.
CREATE TABLE IF NOT EXISTS scraped_source_owners (
    id BIGSERIAL PRIMARY KEY,

    source_name VARCHAR(64) NOT NULL DEFAULT 'studbook_or_id',
    normalized_name VARCHAR(255) NOT NULL,
    display_name VARCHAR(255) NOT NULL,

    created_at TIMESTAMP NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMP NOT NULL DEFAULT NOW(),

    CONSTRAINT scraped_source_owners_unique
        UNIQUE (source_name, normalized_name)
);

CREATE TABLE IF NOT EXISTS scraped_source_horse_owner_links (
    id BIGSERIAL PRIMARY KEY,

    scraped_horse_id BIGINT NOT NULL
        REFERENCES scraped_horses_staging(id)
        ON DELETE CASCADE,

    scraped_owner_id BIGINT NOT NULL
        REFERENCES scraped_source_owners(id)
        ON DELETE RESTRICT,

    owner_name_raw VARCHAR(255) NOT NULL,
    source_url TEXT NOT NULL,

    created_at TIMESTAMP NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMP NOT NULL DEFAULT NOW(),

    CONSTRAINT scraped_source_horse_owner_unique
        UNIQUE (scraped_horse_id)
);

CREATE INDEX IF NOT EXISTS idx_scraped_source_horse_owner_owner
    ON scraped_source_horse_owner_links (scraped_owner_id);


CREATE TABLE IF NOT EXISTS horse_merge_audits (
    id BIGSERIAL PRIMARY KEY,

    scraped_horse_id BIGINT NOT NULL
        REFERENCES scraped_horses_staging(id)
        ON DELETE RESTRICT,

    target_horse_id INTEGER NOT NULL
        REFERENCES horses(id)
        ON DELETE RESTRICT,

    action VARCHAR(30) NOT NULL
        CHECK (action IN ('MERGED', 'CREATED_NEW')),

    selected_fields JSONB NOT NULL,
    before_data JSONB NOT NULL,
    after_data JSONB NOT NULL,

    merged_by_user_id INTEGER NULL,
    created_at TIMESTAMP NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_horse_merge_audits_target
    ON horse_merge_audits (target_horse_id);
"""


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Create horse scraping staging tables."
    )

    parser.add_argument(
        "--commit",
        action="store_true",
        help="Commit table creation. Without this, all changes rollback.",
    )

    return parser.parse_args()


def _require_db_settings(settings: Settings) -> None:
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
        raise SystemExit(
            f"Missing required database environment variables: {', '.join(missing)}"
        )


def main() -> None:
    load_dotenv()
    args = parse_args()
    settings = Settings.from_env()
    _require_db_settings(settings)

    with psycopg.connect(
        host=settings.db_host,
        port=settings.db_port,
        user=settings.db_user,
        password=settings.db_password,
        dbname=settings.db_name,
        connect_timeout=settings.database_connect_timeout_seconds,
        application_name="pacu-horse-scraping-migration",
    ) as connection:
        try:
            with connection.cursor() as cursor:
                cursor.execute(
                    sql.SQL("SET LOCAL search_path TO {}, public").format(
                        sql.Identifier(settings.database_schema)
                    )
                )
                cursor.execute(DDL)

                cursor.execute(
                    """
                    SELECT table_name
                    FROM information_schema.tables
                    WHERE table_schema = %s
                      AND table_name IN (
                          'scraped_horses_staging',
                          'scraped_horse_relationships_staging',
                          'scraped_source_owners',
                          'scraped_source_horse_owner_links',
                          'horse_merge_audits'
                      )
                    ORDER BY table_name;
                    """,
                    (settings.database_schema,),
                )

                tables = [
                    row[0]
                    for row in cursor.fetchall()
                ]

            if args.commit:
                connection.commit()
                print("Migration committed.")
            else:
                connection.rollback()
                print("DRY RUN completed. No table was created.")

            print("Tables checked:")
            for table_name in tables:
                print(f"- {table_name}")

        except Exception:
            connection.rollback()
            raise


if __name__ == "__main__":
    main()
