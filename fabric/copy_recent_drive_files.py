# Fabric notebook: copy Google Drive files modified in the last 36 hours to the Lakehouse.
#
# Reads the file inventory from the Lakehouse table `googledrive_external_data`
# (produced by the listing notebook), filters to files whose modifiedTime is
# within the lookback window, and downloads each one from Google Drive into the
# Lakehouse Files area, preserving the Drive folder structure.
#
# Requires a default Lakehouse attached to the notebook (so /lakehouse/default/ is mounted).
#
# Output: a pandas DataFrame `results` with one row per file and a status of
#   downloaded / exported / skipped / failed, plus the Lakehouse path written.

# ============================================================ CELL 1: config
# ==== CREDENTIALS — replace with your values (or read from Azure Key Vault) ====
CLIENT_ID       = "<your-client-id>"
CLIENT_SECRET   = "<your-client-secret>"
REFRESH_TOKEN   = "<your-refresh-token>"

SOURCE_TABLE   = "googledrive_external_data"   # inventory table from the listing notebook
LOOKBACK_HOURS = 36

# Google Drive folderPath prefix to replace, and the Lakehouse folder that replaces it.
# e.g. "…/4. External Data sets/Pricing/2026" -> "Files/External Datasets/Pricing/2026"
DRIVE_PREFIX = "POC - Private - Portfolio Optimisation - Decisions/! PBI Workspace/4. External Data sets"
TARGET_ROOT  = "/lakehouse/default/Files/External Datasets"

# ============================================================ CELL 2: script
import os
import re
import unicodedata
import requests
import pandas as pd
from datetime import datetime, timedelta, timezone

# ---- 1. Exchange the refresh token for a short-lived access token ----
token_resp = requests.post(
    "https://oauth2.googleapis.com/token",
    data={
        "client_id": CLIENT_ID,
        "client_secret": CLIENT_SECRET,
        "refresh_token": REFRESH_TOKEN,
        "grant_type": "refresh_token",
    },
    timeout=30,
)
token_resp.raise_for_status()
access_token = token_resp.json()["access_token"]
headers = {"Authorization": f"Bearer {access_token}"}

# ---- 2. Read the inventory table and filter to the lookback window ----
inventory = spark.read.table(SOURCE_TABLE).toPandas()
inventory["modifiedTime"] = pd.to_datetime(inventory["modifiedTime"], utc=True)

cutoff = datetime.now(timezone.utc) - timedelta(hours=LOOKBACK_HOURS)
recent = inventory[inventory["modifiedTime"] >= cutoff].copy()
print(f"{len(recent)} of {len(inventory)} files modified since {cutoff:%Y-%m-%d %H:%M UTC}")

# ---- 3. Download helpers ----
# Google-native types have no binary; they must be EXPORTED to an Office format.
EXPORT_FORMATS = {
    "application/vnd.google-apps.document": (
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document", ".docx"),
    "application/vnd.google-apps.spreadsheet": (
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", ".xlsx"),
    "application/vnd.google-apps.presentation": (
        "application/vnd.openxmlformats-officedocument.presentationml.presentation", ".pptx"),
    "application/vnd.google-apps.drawing": ("image/png", ".png"),
}

def sanitize(segment):
    """Make a Drive file/folder name safe as a filesystem path segment."""
    return re.sub(r'[\\/:*?"<>|]', "_", segment).strip() or "_"

def stream_to_file(url, params, dest_path):
    with requests.get(url, headers=headers, params=params, stream=True, timeout=300) as resp:
        resp.raise_for_status()
        os.makedirs(os.path.dirname(dest_path), exist_ok=True)
        with open(dest_path, "wb") as f:
            for chunk in resp.iter_content(chunk_size=1024 * 1024):
                f.write(chunk)

def norm(segment):
    """Normalize a path segment for comparison only: Drive names often carry
    look-alike characters (non-breaking spaces, en/em dashes, doubled spaces)
    that defeat exact string matching."""
    s = unicodedata.normalize("NFKC", segment)
    s = s.replace("\u00a0", " ")               # non-breaking space -> space
    s = re.sub(r"[\u2010-\u2015\u2212]", "-", s)  # en/em and other unicode dashes -> hyphen
    s = re.sub(r"\s+", " ", s)                      # collapse repeated whitespace
    return s.strip().casefold()

PREFIX_SEGS = [norm(s) for s in DRIVE_PREFIX.split("/") if s.strip()]

def map_target_dir(folder_path):
    """Map a Drive folderPath to a Lakehouse directory by replacing DRIVE_PREFIX with TARGET_ROOT.

    Segments are compared normalized (case-, dash- and whitespace-insensitive),
    but the remainder keeps the original Drive names. Returns None when the
    path is not under DRIVE_PREFIX.
    """
    segs = [s for s in folder_path.split("/") if s.strip()]
    if len(segs) < len(PREFIX_SEGS):
        return None
    if [norm(s) for s in segs[:len(PREFIX_SEGS)]] != PREFIX_SEGS:
        return None
    remainder = segs[len(PREFIX_SEGS):]
    return os.path.join(TARGET_ROOT, *[sanitize(s) for s in remainder])

def copy_file(file_id, name, mime_type, folder_path):
    """Download or export one Drive file into the Lakehouse. Returns (status, lakehouse_path, detail)."""
    target_dir = map_target_dir(folder_path)
    if target_dir is None:
        return ("skipped", None, f"folderPath not under prefix '{DRIVE_PREFIX}'")

    if mime_type.startswith("application/vnd.google-apps."):
        if mime_type not in EXPORT_FORMATS:
            return ("skipped", None, f"no export mapping for {mime_type}")
        export_mime, ext = EXPORT_FORMATS[mime_type]
        dest = os.path.join(target_dir, sanitize(name) + ext)
        stream_to_file(
            f"https://www.googleapis.com/drive/v3/files/{file_id}/export",
            {"mimeType": export_mime},
            dest,
        )
        return ("exported", dest, ext)

    dest = os.path.join(target_dir, sanitize(name))
    stream_to_file(
        f"https://www.googleapis.com/drive/v3/files/{file_id}",
        {"alt": "media", "supportsAllDrives": "true"},
        dest,
    )
    return ("downloaded", dest, None)

# ---- 4. Copy every recent file ----
results = []
for row in recent.itertuples(index=False):
    try:
        status, path, detail = copy_file(row.id, row.name, row.mimeType, row.folderPath)
    except Exception as exc:
        status, path, detail = "failed", None, str(exc)
    results.append(
        {
            "id": row.id,
            "name": row.name,
            "mimeType": row.mimeType,
            "modifiedTime": row.modifiedTime,
            "folderPath": row.folderPath,
            "status": status,
            "lakehousePath": path,
            "detail": detail,
        }
    )
    print(f"[{status}] {row.folderPath}/{row.name}" + (f"  ({detail})" if status in ("skipped", "failed") else ""))

results = pd.DataFrame(
    results,
    columns=["id", "name", "mimeType", "modifiedTime", "folderPath", "status", "lakehousePath", "detail"],
)
summary = results["status"].value_counts().to_dict() if len(results) else {}
print(f"\nDone: {summary}")
display(results)

# ============================================================ CELL 3: daily copy log with 7-day retention
# Appends this run's rows to the log table, then deletes anything older than
# RETENTION_DAYS. Run daily, the table always holds the trailing week.
from pyspark.sql.types import StructType, StructField, StringType, TimestampType, DateType

LOG_TABLE      = "googledrive_copy_log"
RETENTION_DAYS = 7

if len(results):
    run_time = datetime.now(timezone.utc)

    log_df = results.copy()
    # Spark wants naive (tz-less) timestamps; these are all UTC already
    log_df["modifiedTime"] = pd.to_datetime(log_df["modifiedTime"], utc=True).dt.tz_localize(None)
    log_df["runDate"] = run_time.date()
    log_df["runTime"] = run_time.replace(tzinfo=None)

    log_schema = StructType([
        StructField("id", StringType()),
        StructField("name", StringType()),
        StructField("mimeType", StringType()),
        StructField("modifiedTime", TimestampType()),
        StructField("folderPath", StringType()),
        StructField("status", StringType()),
        StructField("lakehousePath", StringType()),
        StructField("detail", StringType()),
        StructField("runDate", DateType()),
        StructField("runTime", TimestampType()),
    ])
    spark.createDataFrame(log_df, schema=log_schema) \
         .write.mode("append").saveAsTable(LOG_TABLE)
    print(f"Appended {len(log_df)} rows to {LOG_TABLE}")
else:
    print("No files in window; nothing appended to the log")

# Prune history older than the retention window (no-op until the table ages)
if spark.catalog.tableExists(LOG_TABLE):
    spark.sql(f"DELETE FROM {LOG_TABLE} WHERE runDate < date_sub(current_date(), {RETENTION_DAYS})")
    print(f"Pruned {LOG_TABLE} to the last {RETENTION_DAYS} days")
