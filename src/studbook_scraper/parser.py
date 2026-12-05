"""Parse public horse pages into structured records without browser automation."""

from __future__ import annotations

import re
from collections.abc import Iterable
from urllib.parse import parse_qs, urlparse

from bs4 import BeautifulSoup

from studbook_scraper.client import BASE_URL
from studbook_scraper.models import HorseRecord, ParentRelationship


def _clean(value: str | None) -> str | None:
    if value is None:
        return None
    normalized = " ".join(value.split())
    return normalized or None


def _horse_id_from_href(href: str | None) -> int | None:
    if not href:
        return None
    parsed = urlparse(href)
    value = parse_qs(parsed.query).get("hid", [None])[0]
    if value is None or not value.isdigit():
        return None
    return int(value)


def _meta_values(soup: BeautifulSoup) -> dict[str, str]:
    values: dict[str, str] = {}
    for row in soup.select(".meta-group-identity .meta-row, .horse-meta .meta-row"):
        label = _clean(row.select_one(".meta-label").get_text(" ", strip=True)) if row.select_one(
            ".meta-label"
        ) else None
        if not label:
            continue
        value_node = row.select_one(".meta-value")
        if value_node is not None:
            value = _clean(value_node.get_text(" ", strip=True))
        else:
            text = _clean(row.get_text(" ", strip=True)) or ""
            value = _clean(text.removeprefix(label))
        if value:
            values[label] = value
    return values


def _summary_link(soup: BeautifulSoup, label: str) -> tuple[int | None, str | None]:
    for item in soup.select(".summary-item"):
        text = _clean(item.get_text(" ", strip=True)) or ""
        if not text.startswith(f"{label}:"):
            continue
        link = item.find("a", href=True)
        if link is None:
            return None, None
        return _horse_id_from_href(link.get("href")), _clean(link.get_text(" ", strip=True))
    return None, None


def _recorded_children_count(soup: BeautifulSoup) -> int | None:
    for item in soup.select(".summary-item"):
        text = _clean(item.get_text(" ", strip=True)) or ""
        match = re.match(r"Anak tercatat:\s*(\d+)$", text)
        if match:
            return int(match.group(1))
    return None


def source_url_for(horse_id: int) -> str:
    return f"{BASE_URL}?hid={horse_id}"


def parse_horse_page(html: str, horse_id: int) -> HorseRecord | None:
    """Return None for pages that do not contain a valid horse identity block."""
    soup = BeautifulSoup(html, "lxml")
    values = _meta_values(soup)
    name = values.get("Nama Kuda")
    if not name:
        return None

    sire_id, sire_name = _summary_link(soup, "Pejantan")
    dam_id, dam_name = _summary_link(soup, "Induk")
    return HorseRecord(
        horse_id=horse_id,
        name=name,
        birth_date=values.get("Tanggal Lahir"),
        sex=values.get("Jenis Kelamin"),
        breed=values.get("Trah"),
        coat_color=values.get("Warna"),
        brk_number=values.get("No. BRK"),
        owner_name=values.get("Nama Pemilik"),
        birth_country=values.get("Negara Kelahiran"),
        sire_id=sire_id,
        sire_name=sire_name,
        dam_id=dam_id,
        dam_name=dam_name,
        recorded_children_count=_recorded_children_count(soup),
        source_url=source_url_for(horse_id),
    )


def parent_relationships(record: HorseRecord) -> Iterable[ParentRelationship]:
    for relationship_type, parent_id, parent_name in (
        ("sire", record.sire_id, record.sire_name),
        ("dam", record.dam_id, record.dam_name),
    ):
        if parent_id is not None and parent_name is not None:
            yield ParentRelationship(
                child_id=record.horse_id,
                child_name=record.name,
                parent_id=parent_id,
                parent_name=parent_name,
                relationship_type=relationship_type,
                source_url=record.source_url,
            )
