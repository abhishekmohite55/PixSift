"""Changeable values live here, not in code. Override with environment variables."""
import os
from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parent.parent

# Postgres 17 + pgvector in Docker (see docker-compose.yml). Override with PIXSIFT_DATABASE_URL.
DATABASE_URL = os.environ.get(
    "PIXSIFT_DATABASE_URL", "postgresql+psycopg://pixsift:pixsift@127.0.0.1:5433/pixsift"
)

IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".heic", ".bmp", ".gif"}

# Created inside the scanned folder, so it is always on the same drive. Skipped by the scan.
QUARANTINE_DIR_NAME = "_pixsift_quarantine"
MANIFEST_NAME = "manifest.jsonl"

HASH_CHUNK_BYTES = 1024 * 1024
# Parallel file readers. Lower to 1-2 if the photos are on a slow USB hard disk.
WORKERS = int(os.environ.get("PIXSIFT_WORKERS", "4"))

THUMBNAIL_PX = 320
GROUPS_PER_PAGE_OPTIONS = (10, 25, 50, 100)  # review page: choices in 'Groups per page'
GROUPS_PER_PAGE = 25  # default choice
TILE_PX = 130  # width of one image tile on the review page

DB_CONNECT_TIMEOUT = 5  # seconds

# Names from docker-compose.yml, shown in the UI's "Where are the hashes?" panel.
DOCKER_CONTAINER = "pixsift-db"
DOCKER_VOLUME = "pixsift_pixsift_pg"  # compose prefixes the folder name: <folder>_pixsift_pg

SCAN_REFRESH_SECONDS = 1.0  # how often the live scan view updates
MAX_FOLDER_CARDS = 24  # folder cards shown at once in the live scan view
MAX_BROWSER_FOLDERS = 300  # sub-folders listed at once in the folder browser

# Keeper rule: the owner marks folders "Keep here" or "Delete from here" in the review popup.
DUMP_FOLDERS_FILE = PROJECT_DIR / "dump_folders.json"  # owner's folder choices, per scanned folder
UI_STATE_FILE = PROJECT_DIR / "ui_state.json"  # selected images per scan, kept across restarts
