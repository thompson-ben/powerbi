"""Generate the PBIR report pages and visuals from a concise Python spec.

The PBIR format is verbose (one JSON file per visual, each ~50-80 lines), so we
build them from a declarative spec instead of hand-editing.

Run from any CWD: `python3 sandbox-github/scripts/build_report.py`.
Output:           sandbox-github/SpaceLaunches.Report/definition/pages/...
"""
from __future__ import annotations

import json
import shutil
import uuid
from pathlib import Path
from typing import Any

_ROOT = Path(__file__).resolve().parent.parent
REPORT_DIR = _ROOT / "SpaceLaunches.Report" / "definition"
PAGES_DIR = REPORT_DIR / "pages"

CANVAS_W = 1280
CANVAS_H = 720

VISUAL_SCHEMA = "https://developer.microsoft.com/json-schemas/fabric/item/report/definition/visualContainer/1.4.0/schema.json"
PAGE_SCHEMA = "https://developer.microsoft.com/json-schemas/fabric/item/report/definition/page/1.0.0/schema.json"
PAGES_SCHEMA = "https://developer.microsoft.com/json-schemas/fabric/item/report/definition/pagesMetadata/1.0.0/schema.json"
REPORT_SCHEMA = "https://developer.microsoft.com/json-schemas/fabric/item/report/definition/report/1.0.0/schema.json"

_NAMESPACE = uuid.UUID("5f2c0e7b-6c41-4f51-9c2f-3d3c8f6d2c00")  # arbitrary, fixed


# ---------------------------------------------------------------------------
# Field helpers
# ---------------------------------------------------------------------------

def measure(name: str, table: str = "_Measures") -> dict[str, Any]:
    return {
        "field": {
            "Measure": {
                "Expression": {"SourceRef": {"Entity": table}},
                "Property": name,
            },
            "NativeReferenceName": name,
        },
        "queryRef": f"{table}.{name}",
        "nativeQueryRef": name,
        "active": True,
    }


def column(table: str, name: str) -> dict[str, Any]:
    return {
        "field": {
            "Column": {
                "Expression": {"SourceRef": {"Entity": table}},
                "Property": name,
            },
            "NativeReferenceName": name,
        },
        "queryRef": f"{table}.{name}",
        "nativeQueryRef": name,
        "active": True,
    }


# ---------------------------------------------------------------------------
# Visual factories
# ---------------------------------------------------------------------------

def _visual(
    viz_type: str,
    x: float,
    y: float,
    w: float,
    h: float,
    query_state: dict[str, Any],
    *,
    objects: dict[str, Any] | None = None,
    tab_order: int = 0,
) -> dict[str, Any]:
    # Deterministic GUIDs so re-running the builder doesn't churn diffs.
    key = f"{viz_type}|{x}|{y}|{w}|{h}|{json.dumps(query_state, sort_keys=True)}"
    name = str(uuid.uuid5(_NAMESPACE, key))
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
                "queryState": query_state,
                "sortDefinition": {"sort": [], "isDefaultSort": True},
            },
            "drillFilterOtherVisuals": True,
            **({"objects": objects} if objects else {}),
        },
    }


def card(x, y, w, h, measure_name, *, label: str | None = None) -> dict[str, Any]:
    objects = None
    if label:
        objects = {
            "labels": [
                {"properties": {"labelDisplayUnits": {"expr": {"Literal": {"Value": "0D"}}}}}
            ]
        }
    return _visual(
        "card",
        x, y, w, h,
        {"Values": {"projections": [measure(measure_name)]}},
        objects=objects,
    )


def line_chart(x, y, w, h, *, x_field, y_measure, legend_field=None, title: str | None = None) -> dict[str, Any]:
    state = {
        "Category": {"projections": [x_field]},
        "Y": {"projections": [y_measure]},
    }
    if legend_field is not None:
        state["Series"] = {"projections": [legend_field]}
    return _visual("lineChart", x, y, w, h, state, objects=_title(title))


def column_chart(x, y, w, h, *, category, value, title: str | None = None) -> dict[str, Any]:
    state = {
        "Category": {"projections": [category]},
        "Y": {"projections": [value]},
    }
    return _visual("columnChart", x, y, w, h, state, objects=_title(title))


def bar_chart(x, y, w, h, *, category, value, title: str | None = None) -> dict[str, Any]:
    state = {
        "Category": {"projections": [category]},
        "Y": {"projections": [value]},
    }
    return _visual("barChart", x, y, w, h, state, objects=_title(title))


def stacked_area(x, y, w, h, *, x_field, y_measure, legend_field, title: str | None = None) -> dict[str, Any]:
    state = {
        "Category": {"projections": [x_field]},
        "Y": {"projections": [y_measure]},
        "Series": {"projections": [legend_field]},
    }
    return _visual("areaChart", x, y, w, h, state, objects=_title(title))


def donut(x, y, w, h, *, category, value, title: str | None = None) -> dict[str, Any]:
    state = {
        "Category": {"projections": [category]},
        "Y": {"projections": [value]},
    }
    return _visual("donutChart", x, y, w, h, state, objects=_title(title))


def table(x, y, w, h, *, columns, title: str | None = None) -> dict[str, Any]:
    state = {"Values": {"projections": list(columns)}}
    return _visual("tableEx", x, y, w, h, state, objects=_title(title))


def matrix(x, y, w, h, *, rows, cols, values, title: str | None = None) -> dict[str, Any]:
    state = {
        "Rows": {"projections": rows},
        "Columns": {"projections": cols},
        "Values": {"projections": values},
    }
    return _visual("pivotTable", x, y, w, h, state, objects=_title(title))


def slicer(x, y, w, h, *, field, title: str | None = None) -> dict[str, Any]:
    state = {"Values": {"projections": [field]}}
    return _visual("slicer", x, y, w, h, state, objects=_title(title))


def textbox(x, y, w, h, *, text: str) -> dict[str, Any]:
    return _visual(
        "textbox",
        x, y, w, h,
        {},
        objects={
            "general": [
                {
                    "properties": {
                        "paragraphs": [
                            {
                                "textRuns": [
                                    {"value": text}
                                ]
                            }
                        ]
                    }
                }
            ]
        },
    )


def _title(text: str | None) -> dict[str, Any] | None:
    if text is None:
        return None
    return {
        "title": [
            {
                "properties": {
                    "text": {"expr": {"Literal": {"Value": f"'{text}'"}}},
                    "show": {"expr": {"Literal": {"Value": "true"}}},
                }
            }
        ]
    }


# ---------------------------------------------------------------------------
# Page assembly
# ---------------------------------------------------------------------------

def write_page(name: str, display_name: str, visuals: list[dict[str, Any]]) -> None:
    page_dir = PAGES_DIR / name
    visuals_dir = page_dir / "visuals"
    if page_dir.exists():
        shutil.rmtree(page_dir)
    visuals_dir.mkdir(parents=True)

    page_json = {
        "$schema": PAGE_SCHEMA,
        "name": name,
        "displayName": display_name,
        "displayOption": "FitToPage",
        "height": float(CANVAS_H),
        "width": float(CANVAS_W),
    }
    (page_dir / "page.json").write_text(json.dumps(page_json, indent=2))

    for v in visuals:
        vdir = visuals_dir / v["name"]
        vdir.mkdir()
        (vdir / "visual.json").write_text(json.dumps(v, indent=2))


def write_pages_metadata(page_names: list[str]) -> None:
    meta = {
        "$schema": PAGES_SCHEMA,
        "pageOrder": page_names,
        "activePageName": page_names[0],
    }
    (PAGES_DIR / "pages.json").write_text(json.dumps(meta, indent=2))


def write_report() -> None:
    rep = {
        "$schema": REPORT_SCHEMA,
        "themeCollection": {"baseTheme": {"name": "CY24SU10"}},
    }
    (REPORT_DIR / "report.json").write_text(json.dumps(rep, indent=2))


# ---------------------------------------------------------------------------
# Layout helpers — canvas is 1280 x 720, gutter 12
# ---------------------------------------------------------------------------

GUTTER = 12
HEADER_H = 40
SLICER_H = 56
KPI_H = 96
CARD_TOP = HEADER_H + SLICER_H + GUTTER  # y=108
HERO_TOP = CARD_TOP + KPI_H + GUTTER     # y=216


def kpi_strip(*measures: tuple[str, str]) -> list[dict[str, Any]]:
    """Four-card KPI row. measures is list of (measure_name, label)."""
    n = len(measures)
    inner = CANVAS_W - 2 * GUTTER
    card_w = (inner - (n - 1) * GUTTER) / n
    out = []
    for i, (m, _label) in enumerate(measures):
        x = GUTTER + i * (card_w + GUTTER)
        out.append(card(x, CARD_TOP, card_w, KPI_H, m))
    return out


def slicer_ribbon(slicers: list[tuple[str, str, str]]) -> list[dict[str, Any]]:
    """slicers is list of (entity, property, title)."""
    n = len(slicers)
    inner = CANVAS_W - 2 * GUTTER
    s_w = (inner - (n - 1) * GUTTER) / n
    out = []
    for i, (entity, prop, title) in enumerate(slicers):
        x = GUTTER + i * (s_w + GUTTER)
        out.append(slicer(x, HEADER_H, s_w, SLICER_H, field=column(entity, prop), title=title))
    return out


def page_title(text: str) -> dict[str, Any]:
    return textbox(GUTTER, 4, CANVAS_W - 2 * GUTTER, HEADER_H - 8, text=text)


# ---------------------------------------------------------------------------
# Page specs
# ---------------------------------------------------------------------------

def overview() -> list[dict[str, Any]]:
    visuals = [page_title("Space Launches — Overview")]
    visuals += slicer_ribbon([
        ("Launches", "Era", "Era"),
        ("Date", "Year", "Year"),
        ("Launches", "Country", "Country"),
    ])
    visuals += kpi_strip(
        ("Total Launches", "Total Launches"),
        ("Success Rate", "Success Rate"),
        ("Cumulative Launches", "Cumulative Launches"),
        ("Launches Rolling 12M", "Rolling 12M"),
    )
    # Hero: launches per year, coloured by Era
    visuals.append(
        line_chart(
            GUTTER, HERO_TOP, CANVAS_W - 2 * GUTTER, 240,
            x_field=column("Date", "Year"),
            y_measure=measure("Total Launches"),
            legend_field=column("Launches", "Era"),
            title="Launches per year, by era",
        )
    )
    # Bottom row: three visuals
    bottom_y = HERO_TOP + 240 + GUTTER  # y=468
    bottom_h = CANVAS_H - bottom_y - GUTTER  # 240
    inner = CANVAS_W - 2 * GUTTER
    third = (inner - 2 * GUTTER) / 3
    visuals.append(
        bar_chart(
            GUTTER, bottom_y, third, bottom_h,
            category=column("Launches", "Company"),
            value=measure("Total Launches"),
            title="Top companies",
        )
    )
    visuals.append(
        donut(
            GUTTER + third + GUTTER, bottom_y, third, bottom_h,
            category=column("Launches", "Era"),
            value=measure("Total Launches"),
            title="Share by era",
        )
    )
    visuals.append(
        bar_chart(
            GUTTER + 2 * (third + GUTTER), bottom_y, third, bottom_h,
            category=column("Launches", "Country"),
            value=measure("Total Launches"),
            title="Launches by country",
        )
    )
    return visuals


def timeline() -> list[dict[str, Any]]:
    visuals = [page_title("Timeline — how launch cadence evolved")]
    visuals += slicer_ribbon([
        ("Launches", "Era", "Era"),
        ("Date", "Decade", "Decade"),
        ("Launches", "Country", "Country"),
    ])
    visuals += kpi_strip(
        ("Total Launches", "Total"),
        ("Launches Rolling 12M", "Rolling 12M"),
        ("Cumulative Launches", "Cumulative"),
        ("YoY %", "YoY %"),
    )
    # Hero: stacked area, launches per year by country
    visuals.append(
        stacked_area(
            GUTTER, HERO_TOP, CANVAS_W - 2 * GUTTER, 240,
            x_field=column("Date", "Year"),
            y_measure=measure("Total Launches"),
            legend_field=column("Launches", "Country"),
            title="Launches per year, stacked by country",
        )
    )
    bottom_y = HERO_TOP + 240 + GUTTER
    bottom_h = CANVAS_H - bottom_y - GUTTER
    half = (CANVAS_W - 3 * GUTTER) / 2
    visuals.append(
        column_chart(
            GUTTER, bottom_y, half, bottom_h,
            category=column("Date", "Year"),
            value=measure("YoY Change"),
            title="Year-over-year change",
        )
    )
    visuals.append(
        line_chart(
            GUTTER + half + GUTTER, bottom_y, half, bottom_h,
            x_field=column("Date", "Year"),
            y_measure=measure("Cumulative Launches"),
            title="Cumulative launches",
        )
    )
    return visuals


def reliability() -> list[dict[str, Any]]:
    visuals = [page_title("Reliability — are launches getting safer?")]
    visuals += slicer_ribbon([
        ("Launches", "Era", "Era"),
        ("Launches", "Country", "Country"),
        ("Launches", "Rocket Family", "Rocket Family"),
    ])
    visuals += kpi_strip(
        ("Successful Launches", "Successes"),
        ("Failed Launches", "Failures"),
        ("Success Rate", "Success Rate"),
        ("Total Launches", "Attempts"),
    )
    # Hero: success rate over time
    visuals.append(
        line_chart(
            GUTTER, HERO_TOP, CANVAS_W - 2 * GUTTER, 240,
            x_field=column("Date", "Year"),
            y_measure=measure("Success Rate"),
            title="Success rate over time",
        )
    )
    bottom_y = HERO_TOP + 240 + GUTTER
    bottom_h = CANVAS_H - bottom_y - GUTTER
    half = (CANVAS_W - 3 * GUTTER) / 2
    visuals.append(
        bar_chart(
            GUTTER, bottom_y, half, bottom_h,
            category=column("Launches", "Rocket Family"),
            value=measure("Failed Launches"),
            title="Failures by rocket family",
        )
    )
    visuals.append(
        bar_chart(
            GUTTER + half + GUTTER, bottom_y, half, bottom_h,
            category=column("Launches", "Country"),
            value=measure("Failed Launches"),
            title="Failures by country",
        )
    )
    return visuals


def vehicles() -> list[dict[str, Any]]:
    visuals = [page_title("Vehicles — who launches what?")]
    visuals += slicer_ribbon([
        ("Launches", "Era", "Era"),
        ("Launches", "Rocket Status", "Status"),
        ("Launches", "Company", "Company"),
    ])
    visuals += kpi_strip(
        ("Total Launches", "Launches"),
        ("Success Rate", "Success Rate"),
        ("Total Launches", "Active"),
        ("Total Launches", "Retired"),
    )
    # Hero: bar of top rocket families
    visuals.append(
        bar_chart(
            GUTTER, HERO_TOP, CANVAS_W - 2 * GUTTER, 240,
            category=column("Launches", "Rocket Family"),
            value=measure("Total Launches"),
            title="Launches by rocket family",
        )
    )
    bottom_y = HERO_TOP + 240 + GUTTER
    bottom_h = CANVAS_H - bottom_y - GUTTER
    half = (CANVAS_W - 3 * GUTTER) / 2
    visuals.append(
        donut(
            GUTTER, bottom_y, half, bottom_h,
            category=column("Launches", "Rocket Status"),
            value=measure("Total Launches"),
            title="Active vs retired",
        )
    )
    visuals.append(
        table(
            GUTTER + half + GUTTER, bottom_y, half, bottom_h,
            columns=[
                column("Launches", "Rocket Name"),
                measure("Total Launches"),
                measure("Success Rate"),
            ],
            title="Rocket detail",
        )
    )
    return visuals


def cost() -> list[dict[str, Any]]:
    visuals = [page_title("Cost — what do we know about launch prices?")]
    visuals += slicer_ribbon([
        ("Launches", "Era", "Era"),
        ("Launches", "Country", "Country"),
        ("Launches", "Rocket Family", "Rocket Family"),
    ])
    visuals += kpi_strip(
        ("Avg Cost per Launch (USD M)", "Avg cost / launch"),
        ("Total Cost (USD M)", "Total cost"),
        ("Cost Coverage %", "Coverage %"),
        ("Launches with Known Cost", "Launches priced"),
    )
    # Hero: avg cost over time
    visuals.append(
        line_chart(
            GUTTER, HERO_TOP, CANVAS_W - 2 * GUTTER, 240,
            x_field=column("Date", "Year"),
            y_measure=measure("Avg Cost per Launch (USD M)"),
            legend_field=column("Launches", "Era"),
            title="Average cost per launch (USD M), where known",
        )
    )
    bottom_y = HERO_TOP + 240 + GUTTER
    bottom_h = CANVAS_H - bottom_y - GUTTER
    half = (CANVAS_W - 3 * GUTTER) / 2
    visuals.append(
        bar_chart(
            GUTTER, bottom_y, half, bottom_h,
            category=column("Launches", "Rocket Family"),
            value=measure("Avg Cost per Launch (USD M)"),
            title="Average cost by rocket family",
        )
    )
    visuals.append(
        matrix(
            GUTTER + half + GUTTER, bottom_y, half, bottom_h,
            rows=[column("Date", "Decade")],
            cols=[column("Launches", "Era")],
            values=[measure("Cost Coverage %")],
            title="Cost data coverage by decade & era",
        )
    )
    return visuals


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

PAGES = [
    ("Overview",    "Overview",   overview),
    ("Timeline",    "Timeline",   timeline),
    ("Reliability", "Reliability", reliability),
    ("Vehicles",    "Vehicles",   vehicles),
    ("Cost",        "Cost",       cost),
]


def main() -> None:
    PAGES_DIR.mkdir(parents=True, exist_ok=True)
    write_report()
    for name, display, fn in PAGES:
        write_page(name, display, fn())
        print(f"  built {name}")
    write_pages_metadata([p[0] for p in PAGES])
    print(f"Built {len(PAGES)} pages.")


if __name__ == "__main__":
    main()
