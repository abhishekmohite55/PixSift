"""Settings, loaded once at start.

Secrets come from .env (see .env.example); every other changeable value comes from config.yaml.
Both live in the project folder. A missing value stops the app with a clear message.
"""
import os
import re
from pathlib import Path

import yaml
from dotenv import load_dotenv

PROJECT_DIR = Path(__file__).resolve().parent.parent
ENV_FILE = PROJECT_DIR / ".env"
CONFIG_FILE = PROJECT_DIR / "config.yaml"

load_dotenv(ENV_FILE)


def secret(name: str) -> str:
    value = os.environ.get(name)
    if not value:
        raise RuntimeError(f"{name} is not set. Copy .env.example to .env in {PROJECT_DIR} "
                           "and fill it in.")
    return value


try:
    _cfg = yaml.safe_load(CONFIG_FILE.read_text(encoding="utf-8"))
except OSError as exc:
    raise RuntimeError(f"Cannot read {CONFIG_FILE}: {exc}") from exc

# Postgres 17 + pgvector in Docker (see docker-compose.yml)
DATABASE_URL = secret("DATABASE_URL")

IMAGE_EXTENSIONS = set(_cfg["scan"]["image_extensions"])
HASH_CHUNK_BYTES = _cfg["scan"]["hash_chunk_bytes"]
WORKERS = _cfg["scan"]["workers"]
EXACT_DEFAULT = _cfg["scan"]["exact_default"]
NEAR_DEFAULT = _cfg["scan"]["near_default"]
SIMILAR_DEFAULT = _cfg["scan"]["similar_default"]
REUSE_DEFAULT = _cfg["scan"]["reuse_default"]

QUARANTINE_DIR_NAME = _cfg["quarantine"]["dir_name"]
MANIFEST_NAME = _cfg["quarantine"]["manifest_name"]

NEAR_MAX_DISTANCE = _cfg["near"]["max_distance"]
PHASH_DECODE_PX = _cfg["near"]["phash_decode_px"]
TUNE_PAIRS = _cfg["near"]["tune_pairs"]
TUNE_MAX_DISTANCE = _cfg["near"]["tune_max_distance"]

CLIP_MODEL = _cfg["clip"]["model"]
CLIP_PRETRAINED = _cfg["clip"]["pretrained"]
CLIP_DEVICE = _cfg["clip"]["device"]
CLIP_BATCH_SIZE = _cfg["clip"]["batch_size"]
CLIP_DECODE_PX = _cfg["clip"]["decode_px"]
CLIP_COMMIT_EVERY = _cfg["clip"]["commit_every"]
CLIP_MODEL_NAME = f"{CLIP_MODEL}/{CLIP_PRETRAINED}"  # stored with each embedding

SIMILAR_MIN_COSINE = _cfg["similar"]["min_cosine"]
SIMILAR_TOP_K = _cfg["similar"]["top_k"]
SIMILAR_PAIR_FLOOR = _cfg["similar"]["pair_floor"]
SEARCH_RESULTS = _cfg["search"]["results"]
SEARCH_TOP_N_CHECK = _cfg["search"]["check_top_n"]

THUMBNAIL_PX = _cfg["review"]["thumbnail_px"]
PREVIEW_PX = _cfg["review"]["preview_px"]
GROUPS_PER_PAGE_OPTIONS = tuple(_cfg["review"]["groups_per_page_options"])
GROUPS_PER_PAGE = _cfg["review"]["groups_per_page"]
TILE_PX = _cfg["review"]["tile_px"]

SCAN_REFRESH_SECONDS = _cfg["live_scan"]["refresh_seconds"]
MAX_FOLDER_CARDS = _cfg["live_scan"]["max_folder_cards"]
MAX_BROWSER_FOLDERS = _cfg["live_scan"]["max_browser_folders"]

DB_CONNECT_TIMEOUT = _cfg["database"]["connect_timeout"]
DOCKER_CONTAINER = _cfg["database"]["docker_container"]
DOCKER_VOLUME = _cfg["database"]["docker_volume"]

DUMP_FOLDERS_FILE = PROJECT_DIR / _cfg["files"]["dump_folders"]
UI_STATE_FILE = PROJECT_DIR / _cfg["files"]["ui_state"]
LABELS_FILE = PROJECT_DIR / _cfg["files"]["labels"]
THUMBS_DIR = PROJECT_DIR / _cfg["files"]["thumbs_dir"]
SEARCH_CHECKS_FILE = PROJECT_DIR / _cfg["files"]["search_checks"]


def save_similar_min_cosine(value: float) -> None:
    """Keep the Review slider's strictness as the default: rewrite only that line of
    config.yaml (its comments stay), and use it from now on in this run too."""
    global SIMILAR_MIN_COSINE
    text = CONFIG_FILE.read_text(encoding="utf-8")
    CONFIG_FILE.write_text(re.sub(r"(?m)^(  min_cosine: )[0-9.]+", rf"\g<1>{value:.2f}", text,
                                  count=1), encoding="utf-8")
    SIMILAR_MIN_COSINE = value
