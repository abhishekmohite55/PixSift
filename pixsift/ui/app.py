"""PixSift review app (Streamlit). Start with: pixsift ui"""
import html

import streamlit as st

from pixsift import config
from pixsift.ui import (
    report_page,
    restore_page,
    review_page,
    scan_page,
    search_page,
    tune_page,
)
from pixsift.ui.common import (
    KINDS,
    REPORT,
    RESTORE,
    REVIEW,
    SCAN,
    SEARCH,
    TUNE,
    get_engine,
    init_state,
)
from pixsift.ui.style import CSS

st.set_page_config(page_title="PixSift", page_icon=":material/photo_library:", layout="wide")
st.html(CSS)

try:
    engine = get_engine()
except Exception as exc:
    st.error("PixSift cannot reach its database. Start Docker Desktop, then in the PixSift "
             "folder run `docker compose up -d --wait`, then refresh this page.")
    st.caption(str(exc))
    st.stop()

ss = st.session_state
init_state()

# ---------------------------------------------------------------- sidebar
with st.sidebar:
    st.html('<p class="ps-brand">PixSift</p>'
            '<p class="ps-sub">Finds duplicate photos and moves the extra copies to '
            f'<code>{config.QUARANTINE_DIR_NAME}</code>. Never deletes; restore any time.</p>')
    st.divider()
    st.html('<div class="ps-label">Last folder scanned</div>')
    if ss.root:
        st.html(f'<div class="ps-path">{html.escape(ss.root)}</div>')
    else:
        st.caption("None yet in this session.")
    st.caption(f"Database: {engine.dialect.name} at {engine.url.host}:{engine.url.port}")


def restore_from_address():
    """After a browser refresh, take step, scan, page and filters back from the page address."""
    q = st.query_params
    if q.get("step") in STEPS:
        ss.page = q["step"]
    for name, key in (("scan", "review_scan"), ("pageno", "page_no")):
        if q.get(name, "").isdigit():
            ss[key] = int(q[name])
    if q.get("per", "").isdigit() and int(q["per"]) in config.GROUPS_PER_PAGE_OPTIONS:
        ss.per_page = int(q["per"])
    if q.get("hide") in ("0", "1"):
        ss.hide_done = q["hide"] == "1"
    if q.get("kind") in KINDS:
        ss.kind_filter = q["kind"]


STEPS = [SCAN, REVIEW, RESTORE, TUNE, SEARCH, REPORT]
# A step switcher instead of st.tabs: tabs cannot be switched from code (needed after a scan).
if "restored" not in ss:
    ss.restored = True
    restore_from_address()
for k, v in ss.pop("pending", {}).items():  # widget values set by the previous run
    ss[k] = v
ss.setdefault("page", SCAN)
ss.setdefault("selected", set())  # file ids marked for quarantine, kept across pages
with st.container(horizontal=True, horizontal_alignment="center", key="page_pills"):
    page = st.pills("Step", STEPS, key="page",
                    label_visibility="collapsed") or SCAN
st.query_params["step"] = page
if ss.get("flash"):
    kind, text = ss.pop("flash")
    getattr(st, kind)(text)

PAGES = {SCAN: scan_page, REVIEW: review_page, RESTORE: restore_page, TUNE: tune_page,
         SEARCH: search_page, REPORT: report_page}
PAGES[page].show()
