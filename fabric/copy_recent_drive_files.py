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
TARGET_ROOT    = "/lakehouse/default/Files/googledrive"   # where files land in the Lakehouse

# ============================================================ CELL 2: script
import os
import re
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

def copy_file(file_id, name, mime_type, folder_path):
    """Download or export one Drive file into the Lakehouse. Returns (status, lakehouse_path, detail)."""
    # Drop the drive-name root segment and rebuild the folder path safely
    segments = [sanitize(s) for s in folder_path.split("/")[1:]]
    target_dir = os.path.join(TARGET_ROOT, *segments)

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

# ============================================================ CELL 3 (optional): log the copy run to a table
# spark.createDataFrame(results.assign(runTime=datetime.now(timezone.utc).isoformat())) \
#      .write.mode("append").saveAsTable("googledrive_copy_log")
