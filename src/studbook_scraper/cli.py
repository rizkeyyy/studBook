"""Command-line entry point.

The crawl command will be added after the site's response structure has been
validated on a small sample. Keeping the initial command read-only prevents an
accidental large crawl during environment setup.
"""

from __future__ import annotations

import argparse
from datetime import datetime
from pathlib import Path

from dotenv import load_dotenv

from studbook_scraper import __version__
from studbook_scraper.client import StudbookClient
from studbook_scraper.config import Settings
from studbook_scraper.crawler import crawl_sample, crawl_to_database
from studbook_scraper.db_storage import StagingDatabaseWriter
from studbook_scraper.reporting import build_scraped_source_report


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Stud Book Indonesia scraper")
    parser.add_argument("--version", action="version", version=__version__)
    parser.add_argument(
        "--show-config", action="store_true", help="Print non-sensitive runtime configuration."
    )
    subparsers = parser.add_subparsers(dest="command")
    sample_parser = subparsers.add_parser(
        "sample", help="Crawl and validate a bounded sample of horse IDs."
    )
    sample_parser.add_argument("--start-id", type=int, default=1)
    sample_parser.add_argument("--end-id", type=int, default=10)
    sample_parser.add_argument(
        "--output-dir", type=Path, default=Path("data/processed/sample_1_10")
    )

    crawl_parser = subparsers.add_parser(
        "crawl", help="Resumable crawl that upserts records directly into PostgreSQL staging."
    )
    crawl_parser.add_argument("--start-id", type=int, default=1)
    crawl_parser.add_argument("--end-id", type=int, required=True)
    crawl_parser.add_argument(
        "--batch-id",
        type=str,
        default=None,
        help="Optional import_batch_id (defaults to UTC/local timestamp).",
    )
    crawl_parser.add_argument(
        "--resume",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="Skip horse IDs already present in scraped_horses_staging (default: enabled).",
    )
    crawl_parser.add_argument(
        "--jitter",
        type=float,
        default=0.5,
        help="Max random extra delay in seconds between requests (default: 0.5).",
    )
    crawl_parser.add_argument(
        "--max-consecutive-errors",
        type=int,
        default=5,
        help="Auto-stop after N consecutive blocking/network errors (default: 5).",
    )
    crawl_parser.add_argument(
        "--progress-every",
        type=int,
        default=50,
        help="Print progress summary every N IDs (default: 50).",
    )

    preview_parser = subparsers.add_parser(
        "preview", help="Show total counts plus head and tail rows from staging DB."
    )
    preview_parser.add_argument(
        "--limit",
        type=int,
        default=5,
        help="Number of head and tail rows to display (default: 5).",
    )

    sync_parser = subparsers.add_parser(
        "sync-scraped-source",
        help="Link only records produced by the real Stud Book scrape.",
    )
    sync_parser.add_argument(
        "--apply",
        action="store_true",
        help="Apply the internal scrape-only links. Required for writes.",
    )

    report_parser = subparsers.add_parser(
        "report",
        help="Create a PDF from real scrape-only staging metrics.",
    )
    report_parser.add_argument(
        "--output",
        type=Path,
        default=Path("output/pdf/studbook_scraped_data_report.pdf"),
        help="Destination PDF path.",
    )
    return parser


def main() -> int:
    load_dotenv()
    args = build_parser().parse_args()
    if args.show_config:
        settings = Settings.from_env()
        print(f"requests_per_second={settings.requests_per_second}")
        print(f"data_dir={settings.data_dir}")
        print(f"log_dir={settings.log_dir}")
        print(f"database_enabled={settings.database_enabled}")
        print(f"database_schema={settings.database_schema}")
        return 0
    if args.command == "sample":
        if args.start_id < 1 or args.end_id < args.start_id:
            raise SystemExit(
                "ID range must be positive and end ID must not be lower than start ID."
            )
        settings = Settings.from_env()
        with StudbookClient(settings) as client:
            result = crawl_sample(client, range(args.start_id, args.end_id + 1), args.output_dir)
        print(
            "Sample finished: "
            f"records={result['records']}, relationships={result['relationships']}, "
            f"issues={result['issues']}, errors={result['errors']}"
        )
    elif args.command == "crawl":
        if args.start_id < 1 or args.end_id < args.start_id:
            raise SystemExit(
                "ID range must be positive and end ID must not be lower than start ID."
            )
        settings = Settings.from_env()
        if not settings.database_enabled:
            raise SystemExit(
                "DATABASE_ENABLED is false. Set DATABASE_ENABLED=true in .env before running crawl."
            )
        batch_id = args.batch_id or f"studbook_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
        with (
            StagingDatabaseWriter(settings) as db_writer,
            StudbookClient(
                settings,
                jitter_seconds=args.jitter,
                max_consecutive_errors=args.max_consecutive_errors,
            ) as client,
        ):
            result = crawl_to_database(
                client,
                db_writer,
                range(args.start_id, args.end_id + 1),
                import_batch_id=batch_id,
                log_dir=settings.log_dir,
                resume=args.resume,
                progress_every=args.progress_every,
            )
        print(
            "Crawl finished: "
            f"batch_id={batch_id}, saved={result['saved']}, "
            f"skipped_existing={result['skipped_existing']}, "
            f"missing_or_invalid={result['missing_or_invalid']}, "
            f"errors={result['errors']}, stopped_early={result['stopped_early']}, "
            f"last_id={result['last_id']}"
        )
        if result["stopped_early"]:
            return 1
    elif args.command == "preview":
        settings = Settings.from_env()
        with StagingDatabaseWriter(settings) as db_writer:
            summary = db_writer.preview_staging(limit=args.limit)
        print(
            f"Total horses: {summary['horses_count']} | "
            f"Total relationships: {summary['relationships_count']} | "
            f"source_horse_id range: "
            f"{summary['min_source_horse_id']}..{summary['max_source_horse_id']}"
        )
        print(f"\n=== HEAD ({len(summary['head'])}) ===")
        for row in summary["head"]:
            print(row)
        print(f"\n=== TAIL ({len(summary['tail'])}) ===")
        for row in summary["tail"]:
            print(row)
    elif args.command == "sync-scraped-source":
        if not args.apply:
            raise SystemExit("No changes made. Re-run with --apply to create scrape-only links.")
        settings = Settings.from_env()
        with StagingDatabaseWriter(settings) as db_writer:
            result = db_writer.sync_scraped_source_links()
        print(
            "Scrape-only links updated: "
            f"pedigree_links={result['pedigree_links']}, "
            f"local_owners={result['local_owners']}, owner_links={result['owner_links']}"
        )
    elif args.command == "report":
        settings = Settings.from_env()
        with StagingDatabaseWriter(settings) as db_writer:
            summary = db_writer.scraped_source_summary()
        build_scraped_source_report(summary, args.output)
        print(f"PDF report created: {args.output}")
    return 0
