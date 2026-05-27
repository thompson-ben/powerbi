"""Transform raw All-Space-Missions CSV into clean star-schema CSVs.

Source:  sandbox-github/data/raw/space_missions_1957_2020.csv
Outputs: sandbox-github/data/clean/launches.csv  (fact)
         sandbox-github/data/clean/date.csv      (date dim, daily 1957-01-01..2020-12-31)

Run from any CWD: `python3 sandbox-github/scripts/build_model.py`.
"""
from __future__ import annotations

import csv
import datetime as dt
import re
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent
RAW = _ROOT / "data" / "raw" / "space_missions_1957_2020.csv"
OUT = _ROOT / "data" / "clean"

ERAS = [
    (1957, 1972, "Space Race"),
    (1973, 1980, "Post-Apollo"),
    (1981, 2011, "Shuttle Era"),
    (2012, 9999, "Commercial Era"),
]


def era_for(year: int) -> str:
    for lo, hi, name in ERAS:
        if lo <= year <= hi:
            return name
    return "Unknown"


def parse_date(s: str) -> dt.datetime:
    for fmt in ("%a %b %d, %Y %H:%M UTC", "%a %b %d, %Y"):
        try:
            return dt.datetime.strptime(s, fmt)
        except ValueError:
            continue
    raise ValueError(s)


def split_detail(detail: str) -> tuple[str, str]:
    if "|" in detail:
        rocket, mission = detail.split("|", 1)
        return rocket.strip(), mission.strip()
    return detail.strip(), ""


FAMILY_PREFIXES = [
    "Space Shuttle", "Long March", "New Shepard", "Black Arrow",
    "Saturn", "Sputnik", "Vostok", "Voskhod", "Molniya", "Cosmos",
    "Soyuz", "Proton", "Zenit", "Tsyklon", "Energia", "Rokot",
    "Dnepr", "Strela", "Angara", "Volna", "Shtil",
    "Falcon", "Starship", "Atlas", "Delta", "Titan", "Thor",
    "Juno", "Jupiter", "Redstone", "Scout", "Pegasus", "Taurus",
    "Antares", "Minotaur", "Athena", "Conestoga",
    "Ariane", "Vega", "Diamant", "Europa",
    "H-I", "H-II", "H3", "Mu", "M-V", "N-I", "N-II", "Lambda",
    "PSLV", "GSLV", "SLV", "ASLV", "RLV",
    "Kuaizhou", "Kaituozhe", "Hyperbola", "OS-M", "KZ", "Ceres",
    "Safir", "Simorgh", "Qased",
    "Naro", "KSLV",
    "Shavit",
    "Unha", "Paektusan",
    "VLS", "VLM",
    "Electron", "Rocket Lab",
    "LauncherOne",
    "Tronador",
]


_PREFIXES_SORTED = sorted(FAMILY_PREFIXES, key=len, reverse=True)


def rocket_family(name: str) -> str:
    """Match against known family names, longest first.

    Tries startswith, then word-boundary anywhere in the name (so
    e.g. 'Commercial Titan III' resolves to Titan). Falls back to
    first whitespace-delimited token.
    """
    n = name.strip()
    for prefix in _PREFIXES_SORTED:
        if n.startswith(prefix):
            return prefix
    for prefix in _PREFIXES_SORTED:
        if re.search(rf"\b{re.escape(prefix)}\b", n):
            return prefix
    head = re.split(r"[\s/(]", n, maxsplit=1)[0]
    return head or n


def parse_location(loc: str) -> tuple[str, str, str, str]:
    """Split 'Pad, Site, Region, Country' (3 or 4 parts).

    'LC-39A, Kennedy Space Center, Florida, USA'
        -> pad='LC-39A' site='Kennedy Space Center' region='Florida' country='USA'
    'Site 9401, Jiuquan Satellite Launch Center, China'
        -> pad='Site 9401' site='Jiuquan Satellite Launch Center' region='' country='China'
    """
    parts = [p.strip() for p in loc.split(",")]
    pad = parts[0] if parts else ""
    country = parts[-1] if parts else ""
    if len(parts) >= 4:
        site = parts[1]
        region = parts[2]
    elif len(parts) == 3:
        site = parts[1]
        region = ""
    else:
        site = ""
        region = ""
    return pad, site, region, country


def build() -> None:
    OUT.mkdir(parents=True, exist_ok=True)

    with RAW.open() as f:
        rows = list(csv.reader(f))[1:]

    launches = []
    for r in rows:
        _, _, company, location, datum, detail, status_rocket, price, status_mission = r
        when = parse_date(datum)
        rocket_name, mission_name = split_detail(detail)
        pad, site, region, country = parse_location(location)
        launches.append(
            {
                "Launch Date": when.date().isoformat(),
                "Launch Datetime UTC": when.isoformat(timespec="minutes"),
                "Company": company,
                "Rocket Name": rocket_name,
                "Rocket Family": rocket_family(rocket_name),
                "Mission Name": mission_name,
                "Pad": pad,
                "Site": site,
                "Region": region,
                "Country": country,
                "Rocket Status": "Active" if status_rocket == "StatusActive" else "Retired",
                "Mission Status": status_mission,
                "Mission Success": 1 if status_mission == "Success" else 0,
                "Price USD Million": price.strip() or "",
                "Era": era_for(when.year),
            }
        )

    launch_cols = [
        "Launch Date",
        "Launch Datetime UTC",
        "Company",
        "Rocket Name",
        "Rocket Family",
        "Mission Name",
        "Pad",
        "Site",
        "Region",
        "Country",
        "Rocket Status",
        "Mission Status",
        "Mission Success",
        "Price USD Million",
        "Era",
    ]
    with (OUT / "launches.csv").open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=launch_cols)
        w.writeheader()
        w.writerows(launches)

    start = dt.date(1957, 1, 1)
    end = dt.date(2020, 12, 31)
    date_rows = []
    cur = start
    while cur <= end:
        q = (cur.month - 1) // 3 + 1
        date_rows.append(
            {
                "Date": cur.isoformat(),
                "Year": cur.year,
                "Quarter": f"Q{q}",
                "Year Quarter": f"{cur.year} Q{q}",
                "Month Number": cur.month,
                "Month Name": cur.strftime("%B"),
                "Year Month": cur.strftime("%Y-%m"),
                "Decade": f"{cur.year // 10 * 10}s",
                "Era": era_for(cur.year),
                "Day of Week": cur.strftime("%A"),
            }
        )
        cur += dt.timedelta(days=1)

    with (OUT / "date.csv").open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(date_rows[0].keys()))
        w.writeheader()
        w.writerows(date_rows)

    print(f"Wrote {len(launches)} launches and {len(date_rows)} date rows")


if __name__ == "__main__":
    build()
