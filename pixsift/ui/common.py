"""Helpers every page uses: database engine, sizes, thumbnails, scans, labels, state."""
import hashlib
import io
import json

import streamlit as st
from PIL import Image, ImageOps
from sqlalchemy import func, select

from pixsift import config
from pixsift.db import actions, files, group_members, groups, init_db, scans

ss = st.session_state

@st.cache_resource
def get_engine():
    return init_db()


def mb(n: int) -> str:
    return f"{n / 1024 ** 2:,.1f} MB" if n < 1024 ** 3 else f"{n / 1024 ** 3:,.2f} GB"


@st.cache_data(max_entries=500, show_spinner=False)
def thumbnail(path: str, mtime: float) -> bytes | None:
    """Small JPEG for a tile. Made once, then kept in config.THUMBS_DIR across restarts."""
    name = hashlib.sha256(f"{path}|{mtime}|{config.THUMBNAIL_PX}".encode()).hexdigest()
    cached = config.THUMBS_DIR / f"{name}.jpg"
    try:
        return cached.read_bytes()
    except OSError:
        pass
    raw = make_thumbnail(path)
    if raw:
        try:
            config.THUMBS_DIR.mkdir(exist_ok=True)
            cached.write_bytes(raw)
        except OSError:
            pass  # the disk cache is only a speed-up
    return raw


def make_thumbnail(path: str) -> bytes | None:
    try:
        with Image.open(path) as img:
            img.draft("RGB", (config.THUMBNAIL_PX, config.THUMBNAIL_PX))  # JPEG: decode small
            img = ImageOps.exif_transpose(img)
            img.thumbnail((config.THUMBNAIL_PX, config.THUMBNAIL_PX))
            buf = io.BytesIO()
            img.convert("RGB").save(buf, "JPEG", quality=80)
            return buf.getvalue()
    except Exception:
        return None


SCAN, REVIEW, RESTORE, TUNE, SEARCH, REPORT = ("Scan", "Review duplicates",
                                               "Quarantine & restore", "Tune near", "Search",
                                               "Report")
# Review filter: groups.kind
KINDS = {"All": None, "Exact": "exact", "Near": "near", "Similar": "similar"}


def init_state():
    """Session defaults. Runs on every page run (a module import runs only once per process)."""
    ss.setdefault("browse", None)
    ss.setdefault("root", None)
    ss.setdefault("scan_job", None)
    ss.setdefault("embed_job", None)
    ss.setdefault("live_polling", False)


# ---------------------------------------------------------------- data helpers
def all_scans():
    with get_engine().connect() as conn:
        return conn.execute(select(scans).order_by(scans.c.id.desc())).all()


def data_version() -> tuple:
    """Changes whenever a file is quarantined or restored (from the app or the CLI), or the
    groups are rebuilt (CLIP run, strictness slider: new group ids)."""
    with get_engine().connect() as conn:
        moves = conn.execute(select(func.count(), func.count(actions.c.undone_at))
                             .select_from(actions)).one()
        return (*moves, conn.execute(select(func.max(groups.c.id))).scalar())


@st.cache_data(max_entries=4, show_spinner=False)
def load_groups(scan_id: int, version: tuple):
    with get_engine().connect() as conn:
        g_rows = conn.execute(select(groups).where(groups.c.scan_id == scan_id)
                              .order_by(groups.c.reclaimable_bytes.desc(), groups.c.id)).all()
        m_rows = conn.execute(
            select(group_members.c.group_id, group_members.c.is_keeper, files)
            .join(files, files.c.id == group_members.c.file_id)
            .join(groups, groups.c.id == group_members.c.group_id)
            .where(groups.c.scan_id == scan_id)
        ).all()
    members: dict[int, list] = {}
    for m in m_rows:
        members.setdefault(m.group_id, []).append(m)
    return [(g, sorted(members.get(g.id, []), key=lambda m: m.path)) for g in g_rows]


def open_actions(file_ids: list[int] | None = None):
    q = select(actions).where(actions.c.undone_at.is_(None)).order_by(actions.c.id.desc())
    if file_ids is not None:
        q = q.where(actions.c.file_id.in_(file_ids))
    with get_engine().connect() as conn:
        return conn.execute(q).all()


def pick_scan(label: str, key: str):
    rows = all_scans()
    if not rows:
        st.info("No scans yet. Pick a folder in the Scan tab and press Scan this folder.")
        return None
    ids = [r.id for r in rows]
    default = ids.index(ss.get("last_scan")) if ss.get("last_scan") in ids else 0
    by_id = {r.id: r for r in rows}
    if ss.get(key) not in ids:  # e.g. a scan id remembered in the page address that is gone
        ss.pop(key, None)
    # Pass a default only when the key holds no value, or Streamlit warns about both being set.
    extra = {} if key in ss else {"index": default}
    return st.selectbox(label, ids, key=key, **extra,
                        format_func=lambda i: f"Scan {i}, {by_id[i].root}, "
                                              f"{by_id[i].finished_at:%d %b %Y %H:%M}")


def load_labels(scan_id: int) -> dict[str, list]:
    """Owner's labels for a scan: {"a-b": [distance, same]}, in the order they were given."""
    try:
        saved = json.loads(config.LABELS_FILE.read_text(encoding="utf-8"))
        return saved.get(str(scan_id), {})
    except (OSError, ValueError, AttributeError):
        return {}


def save_labels(scan_id: int, labels: dict[str, list]) -> None:
    try:
        saved = json.loads(config.LABELS_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        saved = {}
    saved[str(scan_id)] = labels
    config.LABELS_FILE.write_text(json.dumps(saved, indent=1), encoding="utf-8")
