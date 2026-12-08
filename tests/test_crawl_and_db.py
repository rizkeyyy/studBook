from __future__ import annotations

from datetime import date
from pathlib import Path

import httpx
import pytest

from studbook_scraper.client import CircuitBreakerOpenError, StudbookClient
from studbook_scraper.config import Settings
from studbook_scraper.crawler import crawl_to_database
from studbook_scraper.db_storage import parse_indonesian_date
from studbook_scraper.models import HorseRecord, ParentRelationship
from studbook_scraper.reconciliation import normalize_owner_name

VALID_HTML = """
<div class="meta-group-identity">
  <div class="meta-row">
    <span class="meta-label">Nama Kuda</span>
    <span class="meta-value">Hitam Putih</span>
  </div>
  <div class="meta-row">
    <span class="meta-label">Tanggal Lahir</span>
    <span class="meta-value">4 Desember 2013</span>
  </div>
</div>
<div class="summary-item">Pejantan: <a href="?hid=8587">Azzurri</a></div>
"""


def _test_settings(tmp_path: Path) -> Settings:
    return Settings(
        requests_per_second=1000.0,
        connect_timeout_seconds=1.0,
        read_timeout_seconds=1.0,
        max_retries=1,
        user_agent="test-agent",
        data_dir=tmp_path / "data",
        log_dir=tmp_path / "logs",
        database_enabled=True,
        database_url=None,
        db_host="localhost",
        db_port=5432,
        db_user="postgres",
        db_password="secret",
        db_name="staging",
        database_schema="public",
        database_connect_timeout_seconds=5,
    )


class FakeDatabaseWriter:
    def __init__(self, existing_ids: set[int] | None = None) -> None:
        self.existing_ids = set(existing_ids or ())
        self.saved_records: list[tuple[HorseRecord, list[ParentRelationship], str]] = []

    def fetch_existing_source_ids(self) -> set[int]:
        return set(self.existing_ids)

    def upsert_horse(
        self,
        record: HorseRecord,
        relationships: list[ParentRelationship] | object,
        *,
        import_batch_id: str,
    ) -> int:
        self.saved_records.append((record, list(relationships), import_batch_id))
        return len(self.saved_records)


def test_parse_indonesian_date() -> None:
    assert parse_indonesian_date("4 Desember 2013") == date(2013, 12, 4)
    assert parse_indonesian_date("15 Pebruari 2018") == date(2018, 2, 15)
    assert parse_indonesian_date("2013-12-04") == date(2013, 12, 4)
    assert parse_indonesian_date("2010") is None
    assert parse_indonesian_date("") is None
    assert parse_indonesian_date(None) is None


def test_normalize_owner_name_is_conservative() -> None:
    assert normalize_owner_name(" PT. Kuda-Maju ") == "pt kuda maju"
    assert normalize_owner_name("PT Kuda Maju") == "pt kuda maju"


def test_client_circuit_breaker_stops_after_consecutive_blocks(tmp_path: Path) -> None:
    settings = _test_settings(tmp_path)
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(403, text="Forbidden", request=request)

    with StudbookClient(settings, jitter_seconds=0.0, max_consecutive_errors=3) as client:
        client._client = httpx.Client(transport=httpx.MockTransport(handler))
        with pytest.raises(httpx.HTTPStatusError):
            client.fetch_horse_page(1)
        with pytest.raises(httpx.HTTPStatusError):
            client.fetch_horse_page(2)
        with pytest.raises(CircuitBreakerOpenError):
            client.fetch_horse_page(3)

    assert calls == 3


def test_client_404_does_not_trip_circuit_breaker(tmp_path: Path) -> None:
    settings = _test_settings(tmp_path)

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(404, text="Not Found", request=request)

    with StudbookClient(settings, jitter_seconds=0.0, max_consecutive_errors=2) as client:
        client._client = httpx.Client(transport=httpx.MockTransport(handler))
        for horse_id in (1, 2, 3):
            with pytest.raises(httpx.HTTPStatusError):
                client.fetch_horse_page(horse_id)


def test_crawl_to_database_resumes_and_stops_on_circuit_breaker(tmp_path: Path) -> None:
    settings = _test_settings(tmp_path)
    db_writer = FakeDatabaseWriter(existing_ids={1})
    requested_ids: list[str | None] = []

    def handler(request: httpx.Request) -> httpx.Response:
        hid = request.url.params.get("hid")
        requested_ids.append(hid)
        if hid == "2":
            return httpx.Response(200, text=VALID_HTML, request=request)
        if hid == "3":
            return httpx.Response(404, text="Not found", request=request)
        return httpx.Response(429, text="Too Many Requests", request=request)

    with StudbookClient(settings, jitter_seconds=0.0, max_consecutive_errors=2) as client:
        client._client = httpx.Client(transport=httpx.MockTransport(handler))
        result = crawl_to_database(
            client,
            db_writer,
            range(1, 7),
            import_batch_id="test_batch",
            log_dir=settings.log_dir,
            resume=True,
            progress_every=0,
        )

    assert requested_ids == ["2", "3", "4", "5"]
    assert result["skipped_existing"] == 1
    assert result["saved"] == 1
    assert result["missing_or_invalid"] == 1
    assert result["stopped_early"] is True
    assert result["last_id"] == 5
    assert len(db_writer.saved_records) == 1
    assert db_writer.saved_records[0][0].horse_id == 2
    assert (settings.log_dir / "crawl_test_batch_errors.csv").exists()
