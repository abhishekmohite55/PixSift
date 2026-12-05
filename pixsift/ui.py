"""PixSift review app (Streamlit). Start with: pixsift ui"""
import base64
import html
import io
import os

import streamlit as st
from PIL import Image, ImageOps
from sqlalchemy import select

from pixsift import config
from pixsift.db import actions, files, group_members, groups, init_db, scans
from pixsift.drives import (
    clean_path,
    count_images,
    drive_label,
    list_drives,
    list_subfolders,
    md_text,
    parent_folder,
    path_crumbs,
)
from pixsift.keeper import pick_keeper, plan_quarantine
from pixsift.progress import PHASE_LABELS, FolderCard, fraction, relative_inside
from pixsift.quarantine import QuarantineError, quarantine_group, restore
from pixsift.report import latest_scan_id, scan_report, storage_info
from pixsift.scan import start_background_scan
from pixsift.tiles import tile_grid

st.set_page_config(page_title="PixSift", page_icon=":material/photo_library:", layout="wide")

# Shared look: one graphite ramp and one amber accent (same values as .streamlit/config.toml).
# The tile component (tiles.py) reads the same variables. Spacing on a 4px grid.
st.html("""<style>
:root {--ps-bg:#111214;--ps-raised:#17191C;--ps-line:#2B2E33;--ps-text:#E8E6E1;
  --ps-muted:#9A9893;--ps-accent:#E9A23B;--ps-good:#6FBF95;--ps-bad:#D9776F;
  --ps-r-control:8px;--ps-r-card:12px}
.ps-brand {font-size:22px;font-weight:600;letter-spacing:-0.01em;margin:0}
.ps-sub {color:var(--ps-muted);font-size:14px;margin:4px 0 0}
.ps-path {font-family:'IBM Plex Mono',monospace;font-size:13px;word-break:break-all;
  color:var(--ps-text);background:var(--ps-raised);border:1px solid var(--ps-line);
  border-radius:var(--ps-r-control);padding:8px 12px;margin:4px 0 8px}
.ps-label {color:var(--ps-muted);font-size:13px;margin-bottom:4px}
.ps-card {background:var(--ps-raised);border:1px solid var(--ps-line);
  border-radius:var(--ps-r-card);padding:16px;margin-bottom:8px}
.ps-card.is-current {border-color:var(--ps-accent)}
.ps-head {display:flex;justify-content:space-between;align-items:baseline;gap:8px}
.ps-name {font-weight:500;font-size:15px;word-break:break-all}
.ps-status {font-size:13px;color:var(--ps-muted);white-space:nowrap}
.ps-status::before {content:"";display:inline-block;width:8px;height:8px;border-radius:50%;
  margin-right:8px;background:var(--ps-line);vertical-align:1px}
.ps-status.Hashing::before,.ps-status.Reading::before,.ps-status.Listing::before,
.ps-status.Saving::before {background:var(--ps-accent)}
.ps-status.Done::before,.ps-status.Hashed::before {background:var(--ps-good)}
.ps-status.Stopped::before {background:var(--ps-bad)}
.ps-big {font-size:24px;font-weight:500;margin:8px 0 4px;font-variant-numeric:tabular-nums}
.ps-big small {font-size:13px;color:var(--ps-muted);font-weight:400}
.ps-row {display:flex;justify-content:space-between;font-size:13px;color:var(--ps-muted);
  margin-top:8px;font-variant-numeric:tabular-nums}
.ps-bar {height:4px;background:var(--ps-line);border-radius:2px;overflow:hidden;margin-top:4px}
.ps-bar i {display:block;height:100%;background:var(--ps-accent)}
.ps-bar i.full {background:var(--ps-good)}
.ps-now {margin:8px 0 16px}
.ps-facts {display:flex;flex-wrap:wrap;gap:8px 32px;margin:8px 0 16px}
.ps-fact .ps-label {margin:0}
.ps-fact b {display:block;font-size:17px;font-weight:500;word-break:break-all;
  font-variant-numeric:tabular-nums}
.st-key-folder_list button {justify-content:flex-start}
.st-key-sel_bar {position:sticky;top:48px;z-index:5;background:var(--ps-bg);padding:8px 0}
[data-testid="stMainBlockContainer"] {padding-top:24px}
[data-testid^="stBaseButton"] {min-height:32px;padding:4px 12px;font-size:14px}
[data-baseweb="select"] > div {min-height:32px;font-size:14px}
.st-key-page_pills {margin-bottom:8px}
</style>""")


@st.cache_resource
def get_engine():
    return init_db()


try:
    engine = get_engine()
except Exception as exc:
    st.error("PixSift cannot reach its database. Start Docker Desktop, then in the PixSift "
             "folder run `docker compose up -d --wait`, then refresh this page.")
    st.caption(str(exc))
    st.stop()


def mb(n: int) -> str:
    return f"{n / 1024 ** 2:,.1f} MB" if n < 1024 ** 3 else f"{n / 1024 ** 3:,.2f} GB"


@st.cache_data(max_entries=500, show_spinner=False)
def thumbnail(path: str, mtime: float) -> bytes | None:
    try:
        with Image.open(path) as img:
            img = ImageOps.exif_transpose(img)
            img.thumbnail((config.THUMBNAIL_PX, config.THUMBNAIL_PX))
            buf = io.BytesIO()
            img.convert("RGB").save(buf, "JPEG", quality=80)
            return buf.getvalue()
    except Exception:
        return None


@st.cache_data(ttl=30, show_spinner=False)
def drive_labels(drives: tuple[str, ...]) -> dict[str, str]:
    return {d: drive_label(d) for d in drives}


ss = st.session_state
ss.setdefault("browse", None)
ss.setdefault("root", None)
ss.setdefault("scan_job", None)
ss.setdefault("live_polling", False)


def scan_running() -> bool:
    return ss.scan_job is not None and ss.scan_job.running


# ---------------------------------------------------------------- folder browser callbacks
def go_to(path: str):
    ss.browse = path
    ss.folder_filter = ""


def on_drive_change():
    if ss.drive_pick:
        go_to(ss.drive_pick)


def on_network_path():
    path = clean_path(ss.network_path)
    if path and os.path.isdir(path):
        go_to(path)
        ss.path_error = None
    elif path:
        ss.path_error = f"Folder not found or not reachable: {path}"


def start_scan(folder: str):
    ss.root = folder
    ss.scan_job = start_background_scan(folder, engine)
    ss.live_polling = True
    ss.card_root = folder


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


# ---------------------------------------------------------------- data helpers
def all_scans():
    with engine.connect() as conn:
        return conn.execute(select(scans).order_by(scans.c.id.desc())).all()


def load_groups(scan_id: int):
    with engine.connect() as conn:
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
    with engine.connect() as conn:
        return conn.execute(q).all()


def pick_scan(label: str, key: str):
    rows = all_scans()
    if not rows:
        st.info("No scans yet. Pick a folder in the Scan tab and press Scan this folder.")
        return None
    ids = [r.id for r in rows]
    default = ids.index(ss.get("last_scan")) if ss.get("last_scan") in ids else 0
    by_id = {r.id: r for r in rows}
    return st.selectbox(label, ids, index=default, key=key,
                        format_func=lambda i: f"Scan {i}, {by_id[i].root}, "
                                              f"{by_id[i].finished_at:%d %b %Y %H:%M}")


# ---------------------------------------------------------------- scan tab pieces
def folder_browser():
    drives = list_drives()
    if ss.browse is None:
        ss.browse = drives[0] if drives else os.path.expanduser("~")
    current_drive = os.path.splitdrive(ss.browse)[0] + os.sep if os.name == "nt" else "/"
    if current_drive in drives:
        ss.drive_pick = current_drive  # keep the drive pills in step with the folder shown
    labels = drive_labels(tuple(drives))

    with st.container(horizontal=True, vertical_alignment="bottom"):
        st.pills("Drive", drives, key="drive_pick", required=True, on_change=on_drive_change,
                 format_func=lambda d: md_text(labels.get(d, d)),
                 help="Plugged in a USB disk? Press Refresh.")
        st.button("Refresh", icon=":material/refresh:", type="tertiary",
                  on_click=drive_labels.clear)

    st.html('<div class="ps-label">Path (click a part to go back)</div>')
    with st.container(horizontal=True, gap="xxsmall"):
        for i, (label, path) in enumerate(path_crumbs(ss.browse)):
            st.button(md_text(label), key=f"crumb_{i}", type="tertiary", on_click=go_to,
                      args=(path,))

    subs = list_subfolders(ss.browse)
    st.text_input("Filter folders", key="folder_filter", placeholder="Type part of a name",
                  label_visibility="collapsed")
    needle = (ss.get("folder_filter") or "").lower()
    shown = [s for s in subs if needle in s.lower()]
    with st.container(height=330, border=True, key="folder_list"):
        if parent_folder(ss.browse) != ss.browse:
            st.button("..  (up one level)", key="up", icon=":material/arrow_upward:",
                      type="tertiary", width="stretch",
                      on_click=go_to, args=(parent_folder(ss.browse),))
        for i, name in enumerate(shown[:config.MAX_BROWSER_FOLDERS]):
            st.button(md_text(name), key=f"sub_{i}", icon=":material/folder:", type="tertiary",
                      width="stretch", on_click=go_to, args=(os.path.join(ss.browse, name),))
        if not subs:
            st.caption("No sub-folders here.")
        elif not shown:
            st.caption("No folder matches the filter.")
        elif len(shown) > config.MAX_BROWSER_FOLDERS:
            st.caption(f"Showing {config.MAX_BROWSER_FOLDERS} of {len(shown):,}. "
                       "Type in the filter to find the rest.")

    with st.expander("Network share (NAS)"):
        st.text_input("Network folder", key="network_path", on_change=on_network_path,
                      placeholder=r"\\NAS\share\pics", label_visibility="collapsed")
        st.caption("Network folders have no drive letter, so type the address and press Enter.")
        if ss.get("path_error"):
            st.error(ss.path_error)
    return subs


def scan_panel(subs: list[str]):
    with st.container(border=True):
        st.html('<div class="ps-label">Folder to scan</div>'
                f'<div class="ps-path">{html.escape(ss.browse)}</div>')
        n_here = count_images(ss.browse, config.IMAGE_EXTENSIONS)
        c1, c2 = st.columns(2)
        c1.metric("Images right here", f"{n_here:,}")
        c2.metric("Sub-folders", f"{len(subs):,}")
        st.caption("All sub-folders are included. The scan only reads files; "
                   "nothing in this folder is changed.")
        st.button("Scan this folder", type="primary", icon=":material/play_arrow:",
                  width="stretch", on_click=start_scan, args=(ss.browse,))


def card_html(card: FolderCard) -> str:
    c = card.count

    def bar(label: str, done: int, total: int) -> str:
        if not total:
            return (f'<div class="ps-row"><span>{label}</span><span>none needed</span></div>'
                    '<div class="ps-bar"></div>')
        pct = fraction(done, total) * 100
        full = " full" if done >= total else ""
        return (f'<div class="ps-row"><span>{label}</span><span>{done:,} / {total:,}</span></div>'
                f'<div class="ps-bar"><i class="{full.strip()}" style="width:{pct:.0f}%"></i>'
                '</div>')

    current = " is-current" if card.is_current else ""
    return (f'<div class="ps-card{current}"><div class="ps-head">'
            f'<span class="ps-name">{html.escape(card.name)}</span>'
            f'<span class="ps-status {card.status}">{card.status}</span></div>'
            f'<div class="ps-big">{c.images:,} <small>images</small></div>'
            f'{bar("Hashing (same-size files)", c.hash_done, c.hash_total)}'
            f'{bar("Image size and date", c.facts_done, c.facts_total)}</div>')


def live_scan_view():
    job = ss.scan_job
    if job is None:
        return
    totals = job.totals()
    phase = PHASE_LABELS.get(job.phase, job.phase)

    if job.phase == "inventory":
        frac, text = 0.0, f"{phase}: {totals.images:,} images found so far"
    elif job.phase == "hash":
        frac = fraction(totals.hash_done, totals.hash_total)
        text = f"{phase}: {totals.hash_done:,} / {totals.hash_total:,}"
    elif job.phase == "facts":
        frac = fraction(totals.facts_done, totals.facts_total)
        text = f"{phase}: {totals.facts_done:,} / {totals.facts_total:,}"
    else:
        frac, text = 1.0, phase
    if job.state == "done":
        frac, text = 1.0, "Done"

    with st.container(horizontal=True, vertical_alignment="center"):
        st.progress(frac, text=text)
        if job.running:
            st.button("Stop scan", icon=":material/stop_circle:", key="stop_scan",
                      disabled=job.stop_requested, on_click=job.stop)

    if job.state == "done":
        r = scan_report(engine, job.scan_id)
        st.success(f"Scan #{job.scan_id} done in {job.elapsed():,.0f} s: {r['images']:,} images, "
                   f"{r['exact_groups']:,} duplicate groups, {r['gb_reclaimable']} GB "
                   "reclaimable. Open the **Review duplicates** tab.")
    elif job.state == "stopped":
        st.info("Scan stopped. Nothing was saved and no file was changed.")
    elif job.state == "failed":
        st.error(f"Scan failed: {job.error}")
    elif job.stop_requested:
        st.warning("Stopping… finishing the files already open.")

    folders_with_images = len(job.folders)
    st.html(f"""<div class="ps-facts">
      <div class="ps-fact"><span class="ps-label">Images found</span><b>{totals.images:,}</b></div>
      <div class="ps-fact"><span class="ps-label">Folders with images</span>
        <b>{folders_with_images:,}</b></div>
      <div class="ps-fact"><span class="ps-label">Hashed</span>
        <b>{totals.hash_done:,} / {totals.hash_total:,}</b></div>
      <div class="ps-fact"><span class="ps-label">Size and date read</span>
        <b>{totals.facts_done:,} / {totals.facts_total:,}</b></div>
      <div class="ps-fact"><span class="ps-label">Time</span><b>{job.elapsed():,.0f} s</b></div>
    </div>""")

    if job.running:
        st.html(f'<div class="ps-now"><div class="ps-label">{phase} in</div>'
                f'<div class="ps-path">'
                f'{html.escape(job.current_folder)}</div></div>')

    # Folder hierarchy: one card per sub-folder of the level being looked at.
    under = ss.get("card_root") or job.root
    if relative_inside(job.root, under) is None:
        under = job.root
    st.html('<div class="ps-label">Folders (click Open to look inside)</div>')
    with st.container(horizontal=True, gap="xxsmall"):
        for i, (label, path) in enumerate(path_crumbs(under)):
            if relative_inside(job.root, path) is None:
                continue
            st.button(md_text(label), key=f"card_crumb_{i}", type="tertiary",
                      on_click=lambda p=path: ss.update(card_root=p))
    own, cards = job.cards(under)
    shown = ([own] if own else []) + cards
    if not shown:
        st.caption("No images found here yet.")
    cols = st.columns(3)
    for i, card in enumerate(shown[:config.MAX_FOLDER_CARDS]):
        with cols[i % 3]:
            st.html(card_html(card))
            if card.has_children:
                st.button("Open", key=f"open_{i}", icon=":material/chevron_right:",
                          type="tertiary", on_click=lambda p=card.path: ss.update(card_root=p))
    if len(shown) > config.MAX_FOLDER_CARDS:
        st.caption(f"+{len(shown) - config.MAX_FOLDER_CARDS:,} smaller folders not shown.")

    if not job.running and ss.live_polling:  # scan just ended: full rerun stops the refresh
        ss.live_polling = False
        if job.scan_id:  # finished (a stopped scan saves nothing): jump to Review
            ss.last_scan = job.scan_id
            r = scan_report(engine, job.scan_id)
            ss.pending = {"page": REVIEW, "review_scan": job.scan_id, "page_no": 1}
            ss.flash = ("success", f"Scan #{job.scan_id} complete: {r['images']:,} images, "
                        f"{r['exact_groups']:,} duplicate groups, "
                        f"{r['gb_reclaimable']} GB reclaimable.")
        st.rerun(scope="app")


def storage_panel():
    scan_id = ss.get("last_scan") or latest_scan_id(engine)
    info = storage_info(engine, scan_id)
    with st.expander("Where the hashes are stored"):
        in_scan = (f"{info['hashes_in_scan']:,} in scan #{scan_id}" if scan_id
                   else "no scan yet")
        st.html(f"""<div class="ps-facts">
          <div class="ps-fact"><span class="ps-label">Storage</span>
            <b>{html.escape(info['version'] or info['backend'])}</b></div>
          <div class="ps-fact"><span class="ps-label">Runs in</span>
            <b>Docker container {config.DOCKER_CONTAINER}</b></div>
          <div class="ps-fact"><span class="ps-label">Address</span>
            <b>{html.escape(info['host'])}</b></div>
          <div class="ps-fact"><span class="ps-label">Database, table, column</span>
            <b>{html.escape(info['database'])}, files, sha256</b></div>
          <div class="ps-fact"><span class="ps-label">Hashes stored</span>
            <b>{in_scan}</b><span class="ps-label">{info['hashes_total']:,} across all scans</span>
          </div>
        </div>""")
        st.caption(f"The data lives in the Docker volume `{config.DOCKER_VOLUME}`, so it survives "
                   "`docker compose down` and restarts. Only files that share their size with "
                   "another file are hashed (a file with a unique size cannot have an exact "
                   "copy), so the other files have an empty `sha256` for now.")
        with st.popover("How to read the hashes yourself"):
            sid = scan_id or "<scan id>"
            st.markdown("**1. Open a SQL prompt inside the database container** (PowerShell):")
            st.code(f"docker exec -it {config.DOCKER_CONTAINER} psql -U {info['user']} "
                    f"-d {info['database']}", language="powershell")
            st.markdown("**2. Run SQL there** (type `\\q` to leave):")
            st.code(f"-- every hashed file in scan {sid}\n"
                    f"SELECT path, size_bytes, sha256 FROM files\n"
                    f"WHERE scan_id = {sid} AND sha256 IS NOT NULL ORDER BY sha256;\n\n"
                    f"-- hashes that appear more than once (exact duplicates)\n"
                    f"SELECT sha256, count(*) AS copies FROM files\n"
                    f"WHERE scan_id = {sid} AND sha256 IS NOT NULL\n"
                    f"GROUP BY sha256 HAVING count(*) > 1 ORDER BY copies DESC;",
                    language="sql")
            st.markdown("**Or save them to a CSV file** (run in `F:\\PixSift`, PowerShell):")
            st.code(f'docker exec {config.DOCKER_CONTAINER} psql -U {info["user"]} '
                    f'-d {info["database"]} -c "\\copy (SELECT path, size_bytes, sha256 FROM '
                    f'files WHERE scan_id = {sid} AND sha256 IS NOT NULL) TO STDOUT WITH CSV '
                    f'HEADER" | Out-File -Encoding utf8 hashes.csv', language="powershell")
            st.caption(f"Connection string for other tools: `{info['url']}`. "
                       "The password is in docker-compose.yml.")


# ---------------------------------------------------------------- review page pieces
SCAN, REVIEW, RESTORE, REPORT = "Scan", "Review duplicates", "Quarantine & restore", "Report"


def tile_data(m, suggested_id, quarantined_path):
    path = quarantined_path or m.path
    try:
        raw = thumbnail(path, os.path.getmtime(path))
    except OSError:
        raw = None
    res = f"{m.width}×{m.height}" if m.width else "?"
    date = m.taken_at or m.modified_at
    return {
        "id": m.id, "path": m.path, "name": os.path.basename(m.path),
        "folder": os.path.dirname(m.path),
        "info": f"{mb(m.size_bytes)}, {res}, {date:%d %b %Y}",
        "src": "data:image/jpeg;base64," + base64.b64encode(raw).decode() if raw else None,
        "keeper": m.id == suggested_id, "selected": m.id in ss.selected,
        "quarantined": m.status == "quarantined",
    }


def toggle(file_id):
    ss.selected ^= {int(file_id)}


def restore_file(file_id):
    act = open_actions([int(file_id)])
    try:
        if act:
            restore(engine, act[0].id)
    except (QuarantineError, OSError) as exc:
        ss.flash = ("error", str(exc))


def set_page_no(n):
    ss.page_no = n


@st.dialog("Quarantine selected images?")
def confirm_quarantine(plan, blocked, total_bytes):
    n = sum(len(ids) for _, _, ids in plan)
    st.write(f"Move **{n:,} images** ({mb(total_bytes)}) from **{len(plan):,} groups** into "
             f"`{config.QUARANTINE_DIR_NAME}`. Nothing is deleted; you can restore them later.")
    if blocked:
        st.warning(f"{len(blocked)} group(s) skipped: every copy was selected, and PixSift "
                   "always keeps one. Unselect one image in: "
                   + ", ".join(f"#{g}" for g in blocked))
    c1, c2 = st.columns(2)
    if c1.button("Yes, quarantine", type="primary", disabled=not plan):
        moved, errors = 0, []
        for group_id, keeper_id, ids in plan:
            try:
                moved += len(quarantine_group(engine, group_id, keeper_id, ids))
            except (QuarantineError, OSError) as exc:
                errors.append(f"Group #{group_id}: {exc}")
        ss.selected = set()
        ss.flash = (("warning", f"Quarantined {moved:,} images. Problems: " + " | ".join(errors))
                    if errors else ("success", f"Quarantined {moved:,} images. "
                                    "Keep reviewing, or see them in Quarantine & restore."))
        st.rerun()
    if c2.button("Cancel"):
        st.rerun()


def pager(pages: int, where: str, c1, c2, c3):
    ss[f"pg_{where}"] = ss.page_no
    c1.button("Previous", key=f"prev_{where}", icon=":material/chevron_left:",
              disabled=ss.page_no <= 1,
              on_click=set_page_no, args=(ss.page_no - 1,))
    c2.selectbox("Page", range(1, pages + 1), key=f"pg_{where}",
                 format_func=lambda i: f"Page {i} of {pages}", label_visibility="collapsed",
                 on_change=lambda: set_page_no(ss[f"pg_{where}"]))
    c3.button("Next", key=f"next_{where}", icon=":material/chevron_right:",
              disabled=ss.page_no >= pages,
              on_click=set_page_no, args=(ss.page_no + 1,))


def selection_bar(data, where: str, c1, c2):
    live = {m.id: m for _, ms in data for m in ms if m.status != "quarantined"}
    ss.selected &= set(live)
    total = sum(live[i].size_bytes for i in ss.selected)
    c1.markdown(f"**{len(ss.selected):,} images selected** ({mb(total)}, all pages)")
    if c2.button(f"Quarantine selected ({len(ss.selected):,})", type="primary",
                 key=f"qsel_{where}", disabled=not ss.selected):
        plan, blocked = plan_quarantine([(g.id, ms) for g, ms in data], ss.selected)
        planned = {i for _, _, ids in plan for i in ids}
        confirm_quarantine(plan, blocked, sum(live[i].size_bytes for i in planned))


# A step switcher instead of st.tabs: tabs cannot be switched from code (needed after a scan).
for k, v in ss.pop("pending", {}).items():  # widget values set by the previous run
    ss[k] = v
ss.setdefault("page", SCAN)
ss.setdefault("selected", set())  # file ids marked for quarantine, kept across pages
with st.container(horizontal=True, horizontal_alignment="center", key="page_pills"):
    page = st.pills("Step", [SCAN, REVIEW, RESTORE, REPORT], key="page",
                    label_visibility="collapsed") or SCAN
if ss.get("flash"):
    kind, text = ss.pop("flash")
    getattr(st, kind)(text)

if page == SCAN:
    if scan_running():
        st.markdown(f"#### Scanning `{ss.scan_job.root}`")
        st.caption("The folder browser comes back when the scan ends or you stop it.")
    else:
        st.markdown("#### Choose a photos folder")
        left, right = st.columns([3, 2], gap="large")
        with left:
            subfolders = folder_browser()
        with right:
            scan_panel(subfolders)

    if ss.scan_job is not None:
        st.divider()
        refresh = config.SCAN_REFRESH_SECONDS if scan_running() else None
        st.fragment(run_every=refresh)(live_scan_view)()

    st.divider()
    storage_panel()

if page == REVIEW:
    # Toolbar: scan, groups per page, filter, selection helpers
    r1 = st.columns([3, 1, 1.3, 1.5, 0.9], vertical_alignment="bottom")
    with r1[0]:
        scan_id = pick_scan("Scan", "review_scan")
    if scan_id:
        options = list(config.GROUPS_PER_PAGE_OPTIONS)
        per_page = r1[1].selectbox("Groups per page", options, key="per_page",
                                   index=options.index(config.GROUPS_PER_PAGE))
        r1[2].checkbox("Hide cleaned-up groups", value=True, key="hide_done")
        data = load_groups(scan_id)
        if ss.get("hide_done", True):
            data = [(g, ms) for g, ms in data
                    if sum(m.status != "quarantined" for m in ms) > 1]
        pages = max(1, -(-len(data) // per_page))
        ss.page_no = min(max(1, ss.get("page_no", 1)), pages)
        start = (ss.page_no - 1) * per_page
        shown = data[start:start + per_page]

        n_images = sum(len(ms) for _, ms in data)
        extra = sum(sum(m.status != "quarantined" for m in ms) - 1 for _, ms in data)
        reclaim = sum(g.reclaimable_bytes for g, _ in data)
        st.markdown(f"### {extra:,} extra copies, up to {mb(reclaim)} to free\n"
                    f"{len(data):,} groups, {n_images:,} images. Click a photo to mark it to "
                    "move to quarantine; click again to undo. The amber Keep tab is the "
                    "suggested copy to keep.")

        if r1[3].button("Select suggested extras", help="On this page: marks every copy "
                        "except the suggested keeper"):
            for _, ms in shown:
                alive = [m for m in ms if m.status != "quarantined"]
                if len(alive) > 1:
                    keeper = pick_keeper(alive)
                    ss.selected |= {m.id for m in alive if m.id != keeper.id}
            st.rerun()
        if r1[4].button("Clear selection", disabled=not ss.selected):
            ss.selected = set()
            st.rerun()
        with st.container(key="sel_bar"):
            selection_bar(data, "top", *st.columns([4, 1.3], vertical_alignment="center"))

        # Groups: one box per group, sized to its images; boxes wrap with the window width
        boxes = []
        for g, ms in shown:
            alive = [m for m in ms if m.status != "quarantined"]
            suggested = pick_keeper(alive).id if alive else None
            q_paths = {a.file_id: a.to_path for a in
                       open_actions([m.id for m in ms if m.status == "quarantined"])}
            boxes.append({"title": f"Group {g.id}",
                          "subtitle": f"{len(ms)} copies, {mb(g.reclaimable_bytes)}",
                          "tiles": [tile_data(m, suggested, q_paths.get(m.id)) for m in ms]})
        tile_grid(boxes, config.TILE_PX, key="tiles_page", on_toggle=toggle,
                  on_restore=restore_file)

        # Bottom: pager (the selection bar above stays in view while scrolling)
        if pages > 1:
            b = st.columns([1, 1.4, 1, 3.6], vertical_alignment="center")
            pager(pages, "bottom", b[0], b[1], b[2])

if page == RESTORE:
    st.write(f"Quarantined files sit in `{config.QUARANTINE_DIR_NAME}` inside the scanned "
             "folder, keeping their sub-folders. PixSift never deletes; empty that folder "
             "yourself when you are sure.")
    rows = open_actions()
    st.caption(f"{len(rows):,} files in quarantine.")
    if rows and st.button("Restore all"):
        errors = []
        for a in rows:
            try:
                restore(engine, a.id)
            except (QuarantineError, OSError) as exc:
                errors.append(str(exc))
        for e in errors:
            st.error(e)
        if not errors:
            st.rerun()
    for a in rows[:200]:
        with st.container(border=True):
            c1, c2 = st.columns([5, 1], vertical_alignment="center")
            c1.html(f'<div class="ps-label">From, moved {a.done_at:%d %b %Y %H:%M}</div>'
                    f'<div class="ps-path">{html.escape(a.from_path)}</div>'
                    '<div class="ps-label">Now in</div>'
                    f'<div class="ps-path">{html.escape(a.to_path)}</div>')
            if c2.button("Restore", key=f"ra{a.id}"):
                try:
                    restore(engine, a.id)
                    st.rerun()
                except (QuarantineError, OSError) as exc:
                    st.error(str(exc))

if page == REPORT:
    scan_id = pick_scan("Scan", "report_scan")
    if scan_id:
        r = scan_report(engine, scan_id)
        c = st.columns(4)
        c[0].metric("Images", f"{r['images']:,}", border=True)
        c[1].metric("Scanned", f"{r['gb_scanned']} GB", border=True)
        c[2].metric("Duplicate groups", f"{r['exact_groups']:,}", border=True)
        c[3].metric("Reclaimable", f"{r['gb_reclaimable']} GB", border=True)
        st.write(f"Size filter skipped {r['share_skipped_by_size_filter']:.1%} of files "
                 f"(only {r['files_hashed']:,} needed hashing). "
                 f"Unreadable: {r['unreadable']:,}. Quarantined: {r['quarantined']:,}.")
        st.markdown("**Seconds per step**")
        st.dataframe([{"Step": k, "Seconds": v} for k, v in r["seconds"].items()],
                     hide_index=True)
        with engine.connect() as conn:
            bad = conn.execute(select(files.c.path, files.c.error).where(
                files.c.scan_id == scan_id, files.c.status == "unreadable")).all()
        if bad:
            st.subheader("Unreadable files (listed, never skipped silently)")
            st.dataframe([dict(path=b.path, error=b.error) for b in bad], width="stretch")
