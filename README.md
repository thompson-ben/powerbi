# Space Launches — Power BI portfolio project

A Power BI report exploring **64 years of orbital launch attempts** (Sputnik 1957 → August 2020), built as a PBIP project so the semantic model and DAX live in version control as readable text.

## What's in here

| Path | Purpose |
| --- | --- |
| `sandbox-github/data/raw/` | Source CSV (4,324 launches, public dataset) |
| `sandbox-github/data/clean/` | Star-schema fact + date dim, regenerable from `scripts/build_model.py` |
| `sandbox-github/scripts/build_model.py` | Pure-stdlib ETL: date parsing, location split, rocket-family classification, era tagging |
| `sandbox-github/Claude_Demo_Report.SemanticModel/` | TMDL model — Launches fact, Date dim, `_Measures` table with ~20 DAX measures |
| `sandbox-github/Claude_Demo_Report.Report/` | PBIR report; visuals built in Power BI Desktop |
| `sandbox-github/Claude_Demo_Report.pbip` | Open this in Power BI Desktop |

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
        │  _Measures   │  (~20 DAX measures, 6 display folders)
        └──────────────┘
```

Measures live in their own measure-only table (`_Measures`, underscore-prefixed so it sorts to the top of the field pane). Display folders: Counts, Rates, Time intelligence, Share, Ranks, Cost.

Data is loaded via `Web.Contents` from the cleaned CSVs in this repo, so the model refreshes in the Power BI service with no gateway needed.

## Opening the project

1. Clone the repo (GitHub Desktop is easiest).
2. Open `sandbox-github/Claude_Demo_Report.pbip` in Power BI Desktop (Sept 2024+ with the PBIR preview feature enabled).
3. Refresh — the model will pull the CSVs from the GitHub raw URLs.
4. Build report pages on top of the model using the measures in `_Measures`.

## Eras

The launches and date tables both carry an `Era` column for cross-table slicing:

- **Space Race** (1957–1972) — Sputnik through Apollo 17
- **Post-Apollo** (1973–1980) — Skylab, Soyuz, Voyager, Vikings
- **Shuttle Era** (1981–2011) — STS-1 through STS-135
- **Commercial Era** (2012–) — first SpaceX Dragon ISS resupply onwards
