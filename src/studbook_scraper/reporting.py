"""Management PDF report for real Stud Book scrape data."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Any

from reportlab.graphics.charts.barcharts import VerticalBarChart
from reportlab.graphics.shapes import Drawing, String
from reportlab.lib import colors
from reportlab.lib.colors import HexColor
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import cm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle


def _summary_table(summary: dict[str, Any]) -> Table:
    rows = [
        ["Metric", "Count"],
        ["Scraped horses", f"{summary['horses_total']:,}"],
        ["Sire relationships", f"{summary['sire_total']:,}"],
        ["Dam relationships", f"{summary['dam_total']:,}"],
        ["Pedigree links within scraped data", f"{summary['relationships_linked']:,}"],
        ["Pedigree links not yet in scraped data", f"{summary['relationships_unresolved']:,}"],
        ["Reported owners", f"{summary['owners_reported']:,}"],
        ["Missing owners in source", f"{summary['owners_missing']:,}"],
        ["Local owner entities", f"{summary['local_owners']:,}"],
    ]
    table = Table(rows, colWidths=[12 * cm, 5 * cm])
    table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), HexColor("#1E3A5F")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("GRID", (0, 0), (-1, -1), 0.25, HexColor("#CBD5E1")),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, HexColor("#F8FAFC")]),
                ("ALIGN", (1, 1), (1, -1), "RIGHT"),
                ("TOPPADDING", (0, 0), (-1, -1), 7),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
            ]
        )
    )
    return table


def _pedigree_chart(summary: dict[str, Any]) -> Drawing:
    sire_unresolved = summary["sire_total"] - summary["sire_linked"]
    dam_unresolved = summary["dam_total"] - summary["dam_linked"]
    drawing = Drawing(480, 240)
    chart = VerticalBarChart()
    chart.x = 60
    chart.y = 35
    chart.height = 165
    chart.width = 330
    chart.data = [
        [summary["sire_linked"], summary["dam_linked"]],
        [sire_unresolved, dam_unresolved],
    ]
    chart.categoryAxis.categoryNames = ["Sire", "Dam"]
    chart.categoryAxis.labels.fontName = "Helvetica"
    chart.categoryAxis.labels.fontSize = 9
    chart.valueAxis.labels.fontName = "Helvetica"
    chart.valueAxis.labels.fontSize = 8
    chart.valueAxis.valueMin = 0
    maximum = max(chart.data[0] + chart.data[1], default=0)
    chart.valueAxis.valueStep = max(1, int(maximum / 5))
    chart.bars[0].fillColor = HexColor("#16A34A")
    chart.bars[1].fillColor = HexColor("#F59E0B")
    drawing.add(chart)
    drawing.add(String(60, 218, "Pedigree link coverage", fontName="Helvetica-Bold", fontSize=12))
    drawing.add(String(300, 216, "Green: linked", fontSize=8, fillColor=HexColor("#166534")))
    drawing.add(String(380, 216, "Amber: unresolved", fontSize=8, fillColor=HexColor("#92400E")))
    return drawing


def _owner_chart(summary: dict[str, Any]) -> Drawing:
    drawing = Drawing(480, 220)
    chart = VerticalBarChart()
    chart.x = 100
    chart.y = 35
    chart.height = 145
    chart.width = 260
    chart.data = [[summary["owners_reported"], summary["owners_missing"]]]
    chart.categoryAxis.categoryNames = ["Owner reported", "Owner missing"]
    chart.categoryAxis.labels.fontName = "Helvetica"
    chart.categoryAxis.labels.fontSize = 9
    chart.valueAxis.labels.fontName = "Helvetica"
    chart.valueAxis.labels.fontSize = 8
    chart.valueAxis.valueMin = 0
    chart.valueAxis.valueStep = max(1, int(max(chart.data[0]) / 5))
    chart.bars[0].fillColor = HexColor("#2563EB")
    drawing.add(chart)
    drawing.add(
        String(100, 195, "Owner coverage from the source", fontName="Helvetica-Bold", fontSize=12)
    )
    return drawing


def build_scraped_source_report(summary: dict[str, Any], output_path: Path) -> None:
    """Build a static PDF without reading or writing any non-scraped data."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    document = SimpleDocTemplate(
        str(output_path),
        pagesize=A4,
        leftMargin=1.7 * cm,
        rightMargin=1.7 * cm,
        topMargin=1.6 * cm,
        bottomMargin=1.6 * cm,
        title="Stud Book Scraped Data Report",
    )
    styles = getSampleStyleSheet()
    story = [
        Paragraph("Stud Book Scraped Data Report", styles["Title"]),
        Spacer(1, 0.2 * cm),
        Paragraph(
            "Scope: real Stud Book scraping results only. "
            "Existing staging and main database records "
            "are excluded from matching and reporting.",
            styles["BodyText"],
        ),
        Spacer(1, 0.4 * cm),
        _summary_table(summary),
        Spacer(1, 0.4 * cm),
        _pedigree_chart(summary),
        Spacer(1, 0.25 * cm),
        _owner_chart(summary),
        Spacer(1, 0.25 * cm),
        Paragraph(
            "Owner grouping uses conservative name cleanup only. Similar names are kept separate "
            "unless they match after capitalization, punctuation, and spacing normalization.",
            styles["BodyText"],
        ),
        Spacer(1, 0.25 * cm),
        Paragraph(
            "Generated from the current scrape snapshot on "
            f"{datetime.now().strftime('%Y-%m-%d %H:%M')}.",
            styles["Italic"],
        ),
    ]
    document.build(story)
