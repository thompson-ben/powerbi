# Space Launches — Power BI portfolio project

A self-contained Power BI report exploring **64 years of orbital launch attempts** (Sputnik 1957 → August 2020), built as a PBIP project so the semantic model and DAX live in version control as readable text.

## What's in here

| Path | Purpose |
| --- | --- |
| `data/raw/` | Source CSV (4,324 launches, public dataset) |
| `data/clean/` | Star-schema fact + date dim, regenerable from `scripts/build_model.py` |
| `scripts/build_model.py` | Pure-stdlib ETL: date parsing, location split, rocket-family classification, era tagging |
| `SpaceLaunches.SemanticModel/` | TMDL model definition — tables, columns, relationships, ~20 DAX measures |
| `SpaceLaunches.Report/` | PBIR report shell |
| `SpaceLaunches.pbip` | Open this in Power BI Desktop |

## Model design

Single-fact star schema:

```
        ┌──────────────┐
        │     Date     │  (daily grain, 1957-01-01 → 2020-12-31)
        └──────┬───────┘
               │  Date  ←→  Launch Date
        ┌──────┴───────┐
        │   Launches   │  (4,324 rows, one per launch attempt)
        └──────────────┘

        ┌──────────────┐
        │   Measures   │  (DAX measures grouped into 6 display folders)
        └──────────────┘
```

Measures live in their own measure-only table (`Measures`) so they aren't scattered across the fact and dim. Display folders: Counts, Rates, Time intelligence, Share, Ranks, Cost.

## Opening the project

1. Clone the repo.
2. Generate clean CSVs: `python3 scripts/build_model.py`.
3. Open `SpaceLaunches.pbip` in Power BI Desktop (Sept 2024 or later for TMDL view).
4. First open: set the `DataFolder` parameter (Power Query → Manage parameters) to the absolute path of `data/clean/` on your machine, then refresh.

## Eras

The launches and date tables both carry an `Era` column for cross-table slicing:

- **Space Race** (1957–1972) — Sputnik through Apollo 17
- **Post-Apollo** (1973–1980) — Skylab, Soyuz, Voyager, Vikings
- **Shuttle Era** (1981–2011) — STS-1 through STS-135
- **Commercial Era** (2012–) — first SpaceX Dragon ISS resupply onwards
