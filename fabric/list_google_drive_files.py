# Fabric notebook: list ALL files on a Google Shared Drive with their folder paths.
#
# Paste this into a single Fabric notebook cell (or split at the "CELL" markers).
# It mirrors the Power Query flow — refresh-token -> access-token, then the
# Drive v3 files.list API — but instead of walking one folder at a time it pulls
# every item on the drive (files AND folders) in one paged listing, then builds
# each file's full folder path in memory from the parent links.
#
# Output: a pandas DataFrame `df` with columns
#   id, name, mimeType, size, modifiedTime, folderPath, fullPath

# ============================================================ CELL 1: config
# ==== CREDENTIALS — replace with your values (or read from Azure Key Vault) ====
# Tip: in Fabric, prefer notebookutils.credentials.getSecret("<vault-uri>", "<secret>")
# over hard-coding secrets in the notebook.
CLIENT_ID       = "<your-client-id>"
CLIENT_SECRET   = "<your-client-secret>"
REFRESH_TOKEN   = "<your-refresh-token>"
SHARED_DRIVE_ID = "<your-shared-drive-id>"

# ============================================================ CELL 2: script
import requests
import pandas as pd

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

# ---- 2. Get the drive's name (used as the root of every path) ----
drive_resp = requests.get(
    f"https://www.googleapis.com/drive/v3/drives/{SHARED_DRIVE_ID}",
    headers=headers,
    params={"fields": "id,name"},
    timeout=30,
)
drive_resp.raise_for_status()
drive_name = drive_resp.json()["name"]

# ---- 3. List EVERY item on the shared drive (files and folders), paged ----
def list_all_items():
    items = []
    page_token = None
    while True:
        params = {
            "q": "trashed = false",
            "corpora": "drive",
            "driveId": SHARED_DRIVE_ID,
            "includeItemsFromAllDrives": "true",
            "supportsAllDrives": "true",
            "fields": "nextPageToken, files(id,name,mimeType,size,modifiedTime,parents)",
            "pageSize": 1000,
        }
        if page_token:
            params["pageToken"] = page_token
        resp = requests.get(
            "https://www.googleapis.com/drive/v3/files",
            headers=headers,
            params=params,
            timeout=60,
        )
        resp.raise_for_status()
        payload = resp.json()
        items.extend(payload.get("files", []))
        page_token = payload.get("nextPageToken")
        if not page_token:
            break
    return items

all_items = list_all_items()

FOLDER_MIME = "application/vnd.google-apps.folder"

# ---- 4. Build folder-id -> (name, parent-id) map and resolve full paths ----
folders = {
    item["id"]: (item["name"], (item.get("parents") or [None])[0])
    for item in all_items
    if item["mimeType"] == FOLDER_MIME
}

path_cache = {SHARED_DRIVE_ID: drive_name}

def resolve_path(folder_id):
    """Full path of a folder, e.g. 'My Drive Name/Reports/2026'."""
    if folder_id in path_cache:
        return path_cache[folder_id]
    if folder_id not in folders:
        # Parent outside the drive listing (shouldn't happen on a shared drive)
        path_cache[folder_id] = f"<unknown:{folder_id}>"
        return path_cache[folder_id]
    name, parent = folders[folder_id]
    path = f"{resolve_path(parent)}/{name}" if parent else name
    path_cache[folder_id] = path
    return path

# ---- 5. Files only, with their folder path ----
rows = []
for item in all_items:
    if item["mimeType"] == FOLDER_MIME:
        continue
    parent = (item.get("parents") or [None])[0]
    folder_path = resolve_path(parent) if parent else drive_name
    rows.append(
        {
            "id": item["id"],
            "name": item["name"],
            "mimeType": item["mimeType"],
            "size": int(item["size"]) if item.get("size") is not None else None,
            "modifiedTime": item.get("modifiedTime"),
            "folderPath": folder_path,
            "fullPath": f"{folder_path}/{item['name']}",
        }
    )

df = pd.DataFrame(rows, columns=["id", "name", "mimeType", "size", "modifiedTime", "folderPath", "fullPath"])
df["modifiedTime"] = pd.to_datetime(df["modifiedTime"], errors="coerce")
df["size"] = df["size"].astype("Int64")

print(f"{len(df)} files found on drive '{drive_name}'")
display(df)

# ============================================================ CELL 3 (optional): save to Lakehouse
# spark_df = spark.createDataFrame(df)
# spark_df.write.mode("overwrite").saveAsTable("google_drive_files")
