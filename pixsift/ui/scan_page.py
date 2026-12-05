"""Scan step: drive + folder browser, scan switches, live progress, where hashes live."""
import html
import os

import streamlit as st

from pixsift import config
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
from pixsift.folders import folder_explorer
from pixsift.progress import PHASE_LABELS, FolderCard, fraction, relative_inside
from pixsift.report import latest_scan_id, scan_report, storage_info
from pixsift.scan import start_background_scan
from pixsift.ui.common import REVIEW, get_engine

ss = st.session_state


@st.cache_data(ttl=30, show_spinner=False)
def drive_labels(drives: tuple[str, ...]) -> dict[str, str]:
    return {d: drive_label(d) for d in drives}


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
    ss.scan_job = start_background_scan(folder, get_engine(), exact=ss.check_exact,
                                        near=ss.check_near)
    ss.live_polling = True
    ss.card_root = folder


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

    subs = list_subfolders(ss.browse)
    st.text_input("Filter folders", key="folder_filter", placeholder="Filter folders: type part "
                  "of a name", label_visibility="collapsed")
    needle = (ss.get("folder_filter") or "").lower()
    shown = [s for s in subs if needle in s.lower()]
    up = parent_folder(ss.browse)
    folder_explorer({
        "browse": True,
        "crumbs": [{"name": label, "path": path} for label, path in path_crumbs(ss.browse)],
        "up": up if up != ss.browse else None,
        "folders": [{"path": os.path.join(ss.browse, name), "name": name, "count": None,
                     "own": "", "inherited": ""}
                    for name in shown[:config.MAX_BROWSER_FOLDERS]],
        "hint": "Click a folder to open it. Click a part of the path to go back.",
        "empty": "No folder matches the filter." if subs else "No sub-folders here.",
    }, key="scan_explorer", on_open=go_to)
    if len(shown) > config.MAX_BROWSER_FOLDERS:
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
        ss.setdefault("check_exact", config.EXACT_DEFAULT)
        ss.setdefault("check_near", config.NEAR_DEFAULT)
        st.toggle("Exact duplicates (SHA-256)", key="check_exact",
                  help="Byte-for-byte copies. Hashes only files that share a size.")
        st.toggle("Near duplicates (pHash)", key="check_near",
                  help="Same photo resized, re-compressed or lightly edited. Reads every image, "
                       "so it takes longer.")
        none_on = not (ss.check_exact or ss.check_near)
        if none_on:
            st.caption("Switch on at least one check.")
        st.button("Scan this folder", type="primary", icon=":material/play_arrow:",
                  width="stretch", on_click=start_scan, args=(ss.browse,), disabled=none_on)


def card_html(card: FolderCard, steps: dict) -> str:
    c = card.count

    def bar(label: str, done: int, total: int, step: str = "") -> str:
        if not steps.get(step, True):
            return (f'<div class="ps-row"><span>{label}</span><span>off</span></div>'
                    '<div class="ps-bar"></div>')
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
            f'{bar("Hashing (same-size files)", c.hash_done, c.hash_total, "hash")}'
            f'{bar("Image size and date", c.facts_done, c.facts_total)}'
            f'{bar("pHash fingerprint", c.phash_done, c.phash_total, "phash")}</div>')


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
    elif job.phase == "phash":
        frac = fraction(totals.phash_done, totals.phash_total)
        text = f"{phase}: {totals.phash_done:,} / {totals.phash_total:,}"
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
        r = scan_report(get_engine(), job.scan_id)
        st.success(f"Scan #{job.scan_id} done in {job.elapsed():,.0f} s: {r['images']:,} images, "
                   f"{r['exact_groups']:,} exact + {r['near_groups']:,} near groups, "
                   f"{r['gb_reclaimable']} GB "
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
      <div class="ps-fact"><span class="ps-label">pHash done</span>
        <b>{totals.phash_done:,} / {totals.phash_total:,}</b></div>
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
            st.html(card_html(card, job.steps))
            if card.has_children:
                st.button("Open", key=f"open_{i}", icon=":material/chevron_right:",
                          type="tertiary", on_click=lambda p=card.path: ss.update(card_root=p))
    if len(shown) > config.MAX_FOLDER_CARDS:
        st.caption(f"+{len(shown) - config.MAX_FOLDER_CARDS:,} smaller folders not shown.")

    if not job.running and ss.live_polling:  # scan just ended: full rerun stops the refresh
        ss.live_polling = False
        if job.scan_id:  # finished (a stopped scan saves nothing): jump to Review
            ss.last_scan = job.scan_id
            r = scan_report(get_engine(), job.scan_id)
            ss.pending = {"page": REVIEW, "review_scan": job.scan_id, "page_no": 1}
            ss.flash = ("success", f"Scan #{job.scan_id} complete: {r['images']:,} images, "
                        f"{r['exact_groups']:,} exact + {r['near_groups']:,} near groups, "
                        f"{r['gb_reclaimable']} GB reclaimable.")
        st.rerun(scope="app")


def storage_panel():
    scan_id = ss.get("last_scan") or latest_scan_id(get_engine())
    info = storage_info(get_engine(), scan_id)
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


def show():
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
