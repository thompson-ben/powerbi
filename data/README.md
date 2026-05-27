# Data

## `raw/space_missions_1957_2020.csv`
Public dataset of orbital launch attempts from Sputnik (4 Oct 1957) to 7 Aug 2020.
4,324 launches scraped from nextspaceflight.com, mirrored on GitHub (Kaggle "All
Space Missions from 1957"). Columns: company, location, date, rocket + mission
detail, vehicle active/retired flag, mission status, price (where known).

## `clean/launches.csv`
Fact table produced by `scripts/build_model.py`. One row per launch with parsed
date, split rocket/mission, normalised location (Pad / Site / Region / Country),
rocket family classification, era flag, and success flag.

## `clean/date.csv`
Daily-grain date dimension covering 1957-01-01 to 2020-12-31, with Year,
Quarter, Month Name, Decade, and Era columns to support time-intelligence DAX.

## Eras
- **Space Race** (1957–1972) — Sputnik through Apollo 17
- **Post-Apollo** (1973–1980) — Skylab, Soyuz, Voyager, Vikings
- **Shuttle Era** (1981–2011) — STS-1 through STS-135
- **Commercial Era** (2012–) — first SpaceX Dragon ISS resupply onwards

## Reproducing
```bash
python3 scripts/build_model.py
```
No external dependencies. Reads `data/raw/`, writes `data/clean/`.
