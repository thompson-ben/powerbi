"""Generate the Overview page inside Claude_Demo_Report.Report.

Authored carefully to match the PBIR format that the existing
Claude_Demo_Report uses (schema URLs, name format, query shape).

Run from any CWD:  python3 sandbox-github/scripts/build_overview.py
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

_ROOT = Path(__file__).resolve().parent.parent
REPORT_DIR = _ROOT / "Claude_Demo_Report.Report" / "definition"
PAGES_DIR = REPORT_DIR / "pages"

VISUAL_SCHEMA = "https://developer.microsoft.com/json-schemas/fabric/item/report/definition/visualContainer/2.9.0/schema.json"
PAGE_SCHEMA = "https://developer.microsoft.com/json-schemas/fabric/item/report/definition/page/2.1.0/schema.json"
PAGES_SCHEMA = "https://developer.microsoft.com/json-schemas/fabric/item/report/definition/pagesMetadata/1.1.0/schema.json"


def short_hex(key: str) -> str:
    """Deterministic 20-char hex name in the same shape Desktop emits."""
    return hashlib.sha1(key.encode()).hexdigest()[:20]


# ---------- field projection helpers ----------

def measure(name: str, table: str = "_Measures") -> dict[str, Any]:
    return {
        "field": {
            "Measure": {
                "Expression": {"SourceRef": {"Entity": table}},
                "Property": name,
            }
        },
        "queryRef": f"{table}.{name}",
        "nativeQueryRef": name,
    }


def column(table: str, name: str) -> dict[str, Any]:
    return {
        "field": {
            "Column": {
                "Expression": {"SourceRef": {"Entity": table}},
                "Property": name,
            }
        },
        "queryRef": f"{table}.{name}",
        "nativeQueryRef": name,
    }


# ---------- visual factory ----------

def visual(viz_type: str, x: float, y: float, w: float, h: float,
           buckets: dict[str, list[dict[str, Any]]], *, key: str,
           tab_order: int = 0) -> dict[str, Any]:
    name = short_hex(key)
    return {
        "$schema": VISUAL_SCHEMA,
        "name": name,
        "position": {
            "x": float(x),
            "y": float(y),
            "z": tab_order,
            "height": float(h),
            "width": float(w),
            "tabOrder": tab_order,
        },
        "visual": {
            "visualType": viz_type,
            "query": {
                "queryState": {
                    bucket: {"projections": projections}
                    for bucket, projections in buckets.items()
                }
            },
            "drillFilterOtherVisuals": True,
        },
    }


# ---------- the Overview page ----------

PAGE_NAME = short_hex("Overview")  # stable across re-runs
GUTTER = 12
KPI_H = 96


def build_overview() -> list[dict[str, Any]]:
    inner = 1280 - 2 * GUTTER
    card_w = (inner - 3 * GUTTER) / 4

    visuals = []

    # KPI strip: 4 cards across the top
    kpi_measures = [
        "Total Launches",
        "Success Rate",
        "Cumulative Launches",
        "Launches Rolling 12M",
    ]
    for i, m in enumerate(kpi_measures):
        x = GUTTER + i * (card_w + GUTTER)
        visuals.append(
            visual(
                "card", x, GUTTER, card_w, KPI_H,
                {"Values": [measure(m)]},
                key=f"overview-card-{m}",
            )
        )

    # Hero: launches per year, by era
    hero_y = GUTTER + KPI_H + GUTTER
    visuals.append(
        visual(
            "lineChart", GUTTER, hero_y, inner, 280,
            {
                "Category": [column("Date", "Year")],
                "Y": [measure("Total Launches")],
                "Series": [column("Launches", "Era")],
            },
            key="overview-hero-line",
        )
    )

    # Bottom row: bar, donut, bar (countries)
    bottom_y = hero_y + 280 + GUTTER
    bottom_h = 720 - bottom_y - GUTTER
    third = (inner - 2 * GUTTER) / 3

    visuals.append(
        visual(
            "barChart", GUTTER, bottom_y, third, bottom_h,
            {
                "Category": [column("Launches", "Company")],
                "Y": [measure("Total Launches")],
            },
            key="overview-bar-company",
        )
    )
    visuals.append(
        visual(
            "donutChart", GUTTER + third + GUTTER, bottom_y, third, bottom_h,
            {
                "Category": [column("Launches", "Era")],
                "Y": [measure("Total Launches")],
            },
            key="overview-donut-era",
        )
    )
    visuals.append(
        visual(
            "barChart", GUTTER + 2 * (third + GUTTER), bottom_y, third, bottom_h,
            {
                "Category": [column("Launches", "Country")],
                "Y": [measure("Total Launches")],
            },
            key="overview-bar-country",
        )
    )

    return visuals


def write_page() -> None:
    page_dir = PAGES_DIR / PAGE_NAME
    visuals_dir = page_dir / "visuals"
    visuals_dir.mkdir(parents=True, exist_ok=True)

    page_json = {
        "$schema": PAGE_SCHEMA,
        "name": PAGE_NAME,
        "displayName": "Overview",
        "displayOption": "FitToPage",
        "height": 720,
        "width": 1280,
    }
    (page_dir / "page.json").write_text(json.dumps(page_json, indent=2))

    for v in build_overview():
        vdir = visuals_dir / v["name"]
        vdir.mkdir(exist_ok=True)
        (vdir / "visual.json").write_text(json.dumps(v, indent=2))


def update_pages_metadata() -> None:
    meta_path = PAGES_DIR / "pages.json"
    meta = json.loads(meta_path.read_text())
    if PAGE_NAME not in meta["pageOrder"]:
        meta["pageOrder"].insert(0, PAGE_NAME)
    meta["activePageName"] = PAGE_NAME
    meta_path.write_text(json.dumps(meta, indent=2))


if __name__ == "__main__":
    write_page()
    update_pages_metadata()
    print(f"Built Overview page ({PAGE_NAME}) with 7 visuals.")
