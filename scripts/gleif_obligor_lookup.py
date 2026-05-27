"""
GLEIF Obligor Lookup.

Reads a CSV of obligor names and enriches each row using the GLEIF public API
(https://api.gleif.org, free, no auth). For every obligor it writes:

    input_obligor, matched_legal_name, lei, confidence, jurisdiction,
    entity_status, ultimate_parent_lei, ultimate_parent_name, notes

Confidence is a label (Exact / High / Medium / Low / No match) derived from a
Jaccard similarity on tokenized, normalized names (strips punctuation and
common entity suffixes: INC, LLC, GMBH, LTD, etc.).

Output is written incrementally row-by-row, so the script can be re-run on
the same output file to resume after an interruption -- already-enriched
input rows are skipped on the second pass.

Usage
-----
    python gleif_obligor_lookup.py obligors.csv -o enriched.csv
    python gleif_obligor_lookup.py obligors.csv -o enriched.csv --column "Counterparty"

Dependencies: requests  (pip install requests)
"""

from __future__ import annotations

import argparse
import csv
import re
import sys
import time
from difflib import SequenceMatcher
from pathlib import Path

import requests

GLEIF_BASE = "https://api.gleif.org/api/v1"
REQUEST_TIMEOUT = 20
RATE_LIMIT_SLEEP = 0.25  # seconds between API calls; ~4 req/sec
MAX_RETRIES = 4

OUTPUT_FIELDS = [
    "input_obligor",
    "matched_legal_name",
    "lei",
    "confidence",
    "jurisdiction",
    "entity_status",
    "ultimate_parent_lei",
    "ultimate_parent_name",
    "notes",
]

ENTITY_SUFFIXES = [
    "INCORPORATED", "CORPORATION", "COMPANY", "LIMITED", "HOLDINGS", "GROUP",
    "INC", "CORP", "CO", "LTD", "LLC", "LLP", "PLC", "SA", "AG", "GMBH",
    "NV", "BV", "AB", "OY", "AS", "SPA", "SRL", "PTY", "KK",
]


def normalize(name: str | None) -> str:
    if not name:
        return ""
    s = re.sub(r"[^A-Z0-9 ]+", " ", name.upper())
    s = re.sub(r"\s+", " ", s).strip()
    if s.startswith("THE "):
        s = s[4:]
    tokens = [t for t in s.split(" ") if t and t not in ENTITY_SUFFIXES]
    return " ".join(tokens)


def confidence(input_name: str, matched: str | None) -> str:
    if not matched:
        return "No match"
    a, b = normalize(input_name), normalize(matched)
    if not a or not b:
        return "Low"
    if a == b:
        return "Exact"
    a_tokens, b_tokens = set(a.split()), set(b.split())
    jaccard = len(a_tokens & b_tokens) / len(a_tokens | b_tokens)
    ratio = SequenceMatcher(None, a, b).ratio()
    score = max(jaccard, ratio)
    if score >= 0.8:
        return "High"
    if score >= 0.5:
        return "Medium"
    return "Low"


def _request(session: requests.Session, url: str, **kwargs) -> requests.Response | None:
    """GET with exponential backoff. Returns None on persistent failure."""
    delay = 1.0
    for attempt in range(MAX_RETRIES):
        try:
            resp = session.get(url, timeout=REQUEST_TIMEOUT, **kwargs)
        except requests.RequestException:
            time.sleep(delay)
            delay *= 2
            continue
        if resp.status_code == 404:
            return resp
        if resp.status_code == 429 or resp.status_code >= 500:
            time.sleep(delay)
            delay *= 2
            continue
        return resp
    return None


def search_lei(session: requests.Session, name: str) -> dict | None:
    params = {"filter[fulltext]": name, "page[size]": "1"}
    resp = _request(session, f"{GLEIF_BASE}/lei-records", params=params)
    if resp is None or resp.status_code != 200:
        return None
    data = resp.json().get("data") or []
    return data[0] if data else None


def get_ultimate_parent(session: requests.Session, lei: str) -> dict | None:
    resp = _request(session, f"{GLEIF_BASE}/lei-records/{lei}/ultimate-parent")
    if resp is None or resp.status_code == 404 or resp.status_code != 200:
        return None
    return resp.json().get("data")


def _safe_get(d: dict | None, *keys) -> str | None:
    cur = d
    for k in keys:
        if not isinstance(cur, dict):
            return None
        cur = cur.get(k)
    return cur if isinstance(cur, str) else (cur if cur is None else str(cur))


def enrich(session: requests.Session, obligor: str) -> dict:
    row = {f: None for f in OUTPUT_FIELDS}
    row["input_obligor"] = obligor

    if not obligor or not obligor.strip():
        row["confidence"] = "No match"
        row["notes"] = "Empty input"
        return row

    hit = search_lei(session, obligor.strip())
    time.sleep(RATE_LIMIT_SLEEP)

    if not hit:
        row["confidence"] = "No match"
        row["notes"] = "No GLEIF match"
        return row

    legal_name = _safe_get(hit, "attributes", "entity", "legalName", "name")
    lei = _safe_get(hit, "attributes", "lei")
    row["matched_legal_name"] = legal_name
    row["lei"] = lei
    row["confidence"] = confidence(obligor, legal_name)
    row["jurisdiction"] = _safe_get(hit, "attributes", "entity", "jurisdiction")
    row["entity_status"] = _safe_get(hit, "attributes", "entity", "status")

    parent = get_ultimate_parent(session, lei) if lei else None
    time.sleep(RATE_LIMIT_SLEEP)

    if parent is None:
        row["ultimate_parent_lei"] = lei
        row["ultimate_parent_name"] = legal_name
        row["notes"] = "No ultimate parent reported (self)"
    else:
        row["ultimate_parent_lei"] = _safe_get(parent, "attributes", "lei")
        row["ultimate_parent_name"] = _safe_get(parent, "attributes", "entity", "legalName", "name")

    return row


def load_completed(output_path: Path) -> set[str]:
    """Return the set of input_obligor values already in the output file."""
    if not output_path.exists():
        return set()
    with output_path.open("r", encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        return {(r.get("input_obligor") or "").strip() for r in reader}


def main() -> int:
    ap = argparse.ArgumentParser(description="Enrich obligors with LEI and ultimate parent from GLEIF.")
    ap.add_argument("input", type=Path, help="Path to input CSV containing obligor names.")
    ap.add_argument("-o", "--output", type=Path, default=Path("obligors_enriched.csv"),
                    help="Path to output CSV (default: obligors_enriched.csv).")
    ap.add_argument("-c", "--column", default="Obligor",
                    help='Header of the column holding obligor names (default: "Obligor").')
    ap.add_argument("--encoding", default="utf-8-sig",
                    help="Input file encoding (default: utf-8-sig).")
    args = ap.parse_args()

    if not args.input.exists():
        print(f"Input file not found: {args.input}", file=sys.stderr)
        return 1

    completed = load_completed(args.output)
    if completed:
        print(f"Resuming: {len(completed)} rows already in {args.output}")

    write_header = not args.output.exists()
    session = requests.Session()
    session.headers.update({"Accept": "application/vnd.api+json"})

    with args.input.open("r", encoding=args.encoding, newline="") as fin, \
         args.output.open("a", encoding="utf-8", newline="") as fout:
        reader = csv.DictReader(fin)
        if args.column not in (reader.fieldnames or []):
            print(f"Column '{args.column}' not found. Headers: {reader.fieldnames}", file=sys.stderr)
            return 1

        writer = csv.DictWriter(fout, fieldnames=OUTPUT_FIELDS)
        if write_header:
            writer.writeheader()

        total = 0
        processed = 0
        for total, raw in enumerate(reader, start=1):
            obligor = (raw.get(args.column) or "").strip()
            if obligor in completed:
                continue
            try:
                row = enrich(session, obligor)
            except Exception as exc:  # noqa: BLE001 -- last-resort guard so one bad row doesn't kill the run
                row = {f: None for f in OUTPUT_FIELDS}
                row["input_obligor"] = obligor
                row["confidence"] = "No match"
                row["notes"] = f"Error: {exc}"
            writer.writerow(row)
            fout.flush()
            processed += 1
            if processed % 25 == 0:
                print(f"  {processed} processed ({total} read)...")

        print(f"Done. Read {total} rows, processed {processed} new, "
              f"output -> {args.output}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
