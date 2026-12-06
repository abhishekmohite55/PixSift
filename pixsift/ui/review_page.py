"""Review duplicates step: groups, folder choices, selection, preview, quarantine."""
import base64
import html
import io
import json
import os

import streamlit as st
from PIL import Image, ImageOps
from sqlalchemy import select

from pixsift import config
from pixsift.drives import md_text
from pixsift.folders import folder_explorer
from pixsift.keeper import (
    DUMP,
    KEEP,
    folder_choice,
    pick_keeper,
    plan_quarantine,
    subfolder_counts,
)
from pixsift.db import embeddings
from pixsift.near import from_bits, max_distance
from pixsift.quarantine import QuarantineError, quarantine_group, restore
from pixsift.similar import has_pairs, lowest_cosine, regroup
from pixsift.tiles import tile_grid
from pixsift.ui.common import (
    KINDS,
    all_scans,
    data_version,
    get_engine,
    load_groups,
    mb,
    open_actions,
    pick_scan,
    thumbnail,
)

ss = st.session_state


def load_all_choices() -> dict:
    try:
        return json.loads(config.DUMP_FOLDERS_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def load_folder_choices(root: str) -> dict[str, str]:
    saved = load_all_choices().get(root, {})
    # Older files saved a plain list of dump folders.
    return {d: DUMP for d in saved} if isinstance(saved, list) else saved


def save_folder_choices(root: str, choices: dict[str, str]) -> None:
    all_choices = load_all_choices()
    all_choices[root] = choices
    config.DUMP_FOLDERS_FILE.write_text(json.dumps(all_choices, indent=1), encoding="utf-8")


def fd_open(path: str):
    ss.fd_at = path


def fd_mark(value):
    choice = value.get("choice", "")
    if choice not in (KEEP, DUMP, ""):
        return
    for path in value.get("paths", []):
        if choice:
            ss.fd_draft[path] = choice
        else:
            ss.fd_draft.pop(path, None)


@st.dialog("Choose folders", width="large")
def folder_dialog(root: str, paths: list[str]):
    """Explorer-style folder grid: open folders, mark them Keep here / Quarantine from here, Save."""
    draft, here = ss.fd_draft, ss.fd_at
    st.caption("Mark bulk folders (WhatsApp, downloads) Quarantine from here and your sorted "
               "folders Keep here. A sub-folder’s mark beats its parent’s.")
    rel = os.path.relpath(here, root)
    parts = [] if rel == "." else rel.split(os.sep)
    crumbs = [{"name": root, "path": root}] + [
        {"name": part, "path": os.path.join(root, *parts[:i + 1])} for i, part in enumerate(parts)]
    folders = []
    for folder, n in subfolder_counts(paths, here)[:config.MAX_BROWSER_FOLDERS]:
        parents = {k: v for k, v in draft.items() if k != folder}
        folders.append({"path": folder, "name": os.path.basename(folder), "count": n,
                        "own": draft.get(folder, ""),
                        "inherited": folder_choice(os.path.join(folder, "x"), parents)})
    folder_explorer({"crumbs": crumbs, "folders": folders,
                     "up": os.path.dirname(here) if parts else None},
                    key=f"fd_explorer_{ss.fd_open}", on_open=fd_open, on_mark=fd_mark)

    def marked(choice):
        return ", ".join(os.path.relpath(d, root) for d, c in sorted(draft.items())
                         if c == choice) or "none"
    st.markdown(f"**Delete from:** {md_text(marked(DUMP))}  \n**Keep:** {md_text(marked(KEEP))}")
    with st.container(horizontal=True, horizontal_alignment="right"):
        if st.button("Cancel"):
            st.rerun()
        if st.button("Save", type="primary"):
            try:
                save_folder_choices(root, draft)
            except OSError as exc:
                st.error(f"Could not save folder choices: {exc}")
                return
            st.rerun()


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
            restore(get_engine(), act[0].id)
    except (QuarantineError, OSError) as exc:
        ss.flash = ("error", str(exc))


def set_page_no(n):
    ss.page_no = n


@st.dialog("Quarantine selected images?")
def confirm_quarantine(plan, blocked, total_bytes, sizes):
    n = sum(len(ids) for _, _, ids in plan)
    st.write(f"Move **{n:,} images** ({mb(total_bytes)}) from **{len(plan):,} groups** into "
             f"`{config.QUARANTINE_DIR_NAME}`. Nothing is deleted; you can restore them later.")
    if blocked:
        st.warning(f"{len(blocked)} group(s) skipped: every copy was selected, and PixSift "
                   "always keeps one. Unselect one image in: "
                   + ", ".join(f"#{g}" for g in blocked))
    c1, c2 = st.columns(2)
    if c1.button("Yes, quarantine", type="primary", disabled=not plan):
        moved, moved_bytes, errors = 0, 0, []
        bar = st.progress(0.0, text="Starting…")
        problems = st.empty()
        for i, (group_id, keeper_id, ids) in enumerate(plan, 1):
            try:
                done = len(quarantine_group(get_engine(), group_id, keeper_id, ids))
                moved += done
                moved_bytes += sum(sizes.get(f, 0) for f in ids) if done else 0
            except (QuarantineError, OSError) as exc:
                errors.append(f"Group #{group_id}: {exc}")
                problems.warning("Problems: " + " | ".join(errors))
            bar.progress(i / len(plan), text=f"Moving group {i:,} of {len(plan):,} · "
                                             f"{moved:,} images moved ({mb(moved_bytes)})")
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


def selection_bar(data, where: str, c1, c2, choices=None):
    live = {m.id: m for _, ms in data for m in ms if m.status != "quarantined"}
    ss.selected &= set(live)
    total = sum(live[i].size_bytes for i in ss.selected)
    c1.markdown(f"**{len(ss.selected):,} images selected** ({mb(total)}, all pages)")
    if c2.button(f"Quarantine selected ({len(ss.selected):,})", type="primary",
                 key=f"qsel_{where}", disabled=not ss.selected):
        plan, blocked = plan_quarantine([(g.id, ms, g.kind) for g, ms in data], ss.selected,
                                        choices)
        planned = {i for _, _, ids in plan for i in ids}
        confirm_quarantine(plan, blocked, sum(live[i].size_bytes for i in planned),
                           {i: live[i].size_bytes for i in planned})


def load_selection(scan_id: int) -> set[int]:
    try:
        saved = json.loads(config.UI_STATE_FILE.read_text(encoding="utf-8"))
        return {int(i) for i in saved.get("selected", {}).get(str(scan_id), [])}
    except (OSError, ValueError, AttributeError, TypeError):
        return set()


def save_selection(scan_id: int, selected: set[int]) -> None:
    try:
        saved = json.loads(config.UI_STATE_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        saved = {}
    saved.setdefault("selected", {})[str(scan_id)] = sorted(selected)
    try:
        config.UI_STATE_FILE.write_text(json.dumps(saved), encoding="utf-8")
    except OSError:
        pass  # remembering the selection is a convenience; never block review on it


def preview_image(path: str) -> bytes | None:
    """Big JPEG for the preview dialog, fitted to config.PREVIEW_PX, photo turned upright."""
    try:
        with Image.open(path) as img:
            img = ImageOps.exif_transpose(img)
            img.thumbnail((config.PREVIEW_PX, config.PREVIEW_PX))
            buf = io.BytesIO()
            img.convert("RGB").save(buf, "JPEG", quality=90)
            return buf.getvalue()
    except Exception:
        return None


def preview_side(col, m, label: str, path: str):
    raw = preview_image(path)
    col.markdown(f"**{label}**")
    if raw:
        col.image(raw, width="stretch")
    else:
        col.warning("Cannot show this image (moved or unreadable).")
    res = f"{m.width}×{m.height}" if m.width else "?"
    date = m.taken_at or m.modified_at
    col.caption(f"{res}, {mb(m.size_bytes)}, {date:%d %b %Y}")
    col.html(f'<div class="ps-path">{html.escape(path)}</div>')


@st.dialog("Preview", width="large")
def preview_dialog(m, keeper, kind: str, q_path: str | None, keeper_q_path: str | None):
    """One image large; in near and similar groups side by side with the suggested keeper."""
    if kind in ("near", "similar") and keeper is not None and keeper.id != m.id:
        left, right = st.columns(2, gap="medium")
        preview_side(left, m, "This image", q_path or m.path)
        preview_side(right, keeper, "Suggested keeper", keeper_q_path or keeper.path)
    else:
        preview_side(st, m, "Suggested keeper" if keeper and keeper.id == m.id else "This image",
                     q_path or m.path)


@st.cache_data(max_entries=20, show_spinner=False)
def page_vectors(shas: tuple[str, ...]) -> dict:
    """CLIP vectors of the similar-group photos on one page (one query per page)."""
    with get_engine().connect() as conn:
        return dict(conn.execute(select(embeddings.c.sha256, embeddings.c.embedding)
                                 .where(embeddings.c.sha256.in_(shas))).all())


def set_strictness(scan_id: int):
    value = round(ss[f"sim_cut_{scan_id}"], 2)
    n = regroup(get_engine(), scan_id, value)
    config.save_similar_min_cosine(value)
    ss.page_no = 1
    ss.flash = ("success", f"Similar strictness {value:.2f}: {n:,} groups. Saved as the default "
                           "in config.yaml.")


def strictness_slider(scan_id: int):
    """Similar filter only: rebuild Similar groups at another strictness (no CLIP run)."""
    if not has_pairs(get_engine(), scan_id):
        st.caption("Run CLIP again on this scan to use the strictness slider (takes seconds, "
                   "no photo is read again).")
        return
    st.slider("Similar strictness", min_value=float(config.SIMILAR_PAIR_FLOOR), max_value=0.99,
              step=0.01, value=float(config.SIMILAR_MIN_COSINE), key=f"sim_cut_{scan_id}",
              on_change=set_strictness, args=(scan_id,),
              help="How alike a photo must be to its group’s centre photo (1.00 = looks "
                   "identical). Higher: fewer, tighter groups. Lower: more, looser groups.")


def show_preview(file_id):
    ss.preview_id = int(file_id)


@st.fragment
def review_grid(data, every_kind, scan_id, choices, per_page, kind_name):
    """Selection bar, groups and pager. A click here reruns only this part of the page."""
    pages = max(1, -(-len(data) // per_page))
    ss.page_no = min(max(1, ss.get("page_no", 1)), pages)
    start = (ss.page_no - 1) * per_page
    shown = data[start:start + per_page]
    st.query_params.update(scan=str(scan_id), pageno=str(ss.page_no), per=str(per_page),
                           hide="1" if ss.get("hide_done", True) else "0", kind=kind_name)
    with st.container(key="sel_bar"):
        selection_bar(every_kind, "top", *st.columns([4, 1.3], vertical_alignment="center"),
                      choices=choices)
    if ss.selected != ss.get("sel_saved"):
        save_selection(scan_id, ss.selected)
        ss.sel_saved = set(ss.selected)

    # Groups: one box per group, sized to its images; boxes wrap with the window width
    q_paths = {a.file_id: a.to_path for a in open_actions(
        [m.id for _, ms in shown for m in ms if m.status == "quarantined"])}  # one query
    boxes, by_id = [], {}
    loading = st.empty()  # skeleton + bar while thumbnails are made (slow on big photos)
    with loading.container():
        bar = st.progress(0.0, text="Preparing page…")
        st.html(SKELETON)
    vectors = page_vectors(tuple(sorted({m.sha256 for g, ms in shown if g.kind == "similar"
                                         for m in ms if m.sha256})))
    for i, (g, ms) in enumerate(shown, 1):
        alive = [m for m in ms if m.status != "quarantined"]
        keeper = pick_keeper(alive, choices, g.kind) if alive else None
        for m in ms:
            by_id[m.id] = (m, keeper, g.kind)
        title = f"Group {g.id} · {g.kind.capitalize()}"
        if g.kind == "near":
            hashes = [from_bits(str(m.phash)) for m in ms if m.phash is not None]
            title += f" · {max_distance(hashes)} bits"
        elif g.kind == "similar":
            cosine = lowest_cosine([vectors[m.sha256] for m in ms if m.sha256 in vectors])
            title += f" · {cosine:.2f}"
        boxes.append({"title": title,
                      "subtitle": f"{len(ms)} copies, {mb(g.reclaimable_bytes)}",
                      "tiles": [tile_data(m, keeper.id if keeper else None, q_paths.get(m.id))
                                for m in ms]})
        bar.progress(i / len(shown), text=f"Preparing page: {i} of {len(shown)} groups")
    loading.empty()
    tile_grid(boxes, config.TILE_PX, key="tiles_page", on_toggle=toggle,
              on_restore=restore_file, on_preview=show_preview)
    if ss.get("preview_id") in by_id:
        m, keeper, kind = by_id[ss.pop("preview_id")]
        preview_dialog(m, keeper, kind, q_paths.get(m.id),
                       q_paths.get(keeper.id) if keeper else None)

    # Bottom: pager (the selection bar above stays in view while scrolling)
    if pages > 1:
        b = st.columns([1, 1.4, 1, 3.6], vertical_alignment="center")
        pager(pages, "bottom", b[0], b[1], b[2])


SKELETON = """<style>
.ps-skel {display:flex;flex-wrap:wrap;gap:12px}
.ps-skel div {width:290px;height:200px;border-radius:12px;background:linear-gradient(90deg,
  var(--ps-raised) 25%,var(--ps-line) 50%,var(--ps-raised) 75%);background-size:200% 100%;
  animation:ps-shimmer 1.2s linear infinite}
@keyframes ps-shimmer {from {background-position:200% 0} to {background-position:-200% 0}}
@media (prefers-reduced-motion: reduce) {.ps-skel div {animation:none}}
</style><div class="ps-skel" aria-label="Loading photos">""" + "<div></div>" * 8 + "</div>"


def show():
    # Toolbar row 1: what to show. Row 2, one line: folder marks left, selection helpers right.
    r1 = st.container(horizontal=True, vertical_alignment="bottom")
    with r1:
        scan_id = pick_scan("Scan", "review_scan")
    if scan_id:
        options = list(config.GROUPS_PER_PAGE_OPTIONS)
        per_default = {} if "per_page" in ss else {"index": options.index(config.GROUPS_PER_PAGE)}
        per_page = r1.selectbox("Per page", options, key="per_page", width=96, **per_default)
        hide_default = {} if "hide_done" in ss else {"value": True}
        kind_default = {} if "kind_filter" in ss else {"default": "All"}
        kind_name = r1.segmented_control("Show", list(KINDS), key="kind_filter",
                                         help="Exact: byte-for-byte copies. Near: same "
                                              "photo resized, re-compressed or lightly "
                                              "edited (pHash). Similar: different shots of "
                                              "the same moment (CLIP).",
                                         **kind_default) or "All"
        r2 = st.container(horizontal=True, horizontal_alignment="distribute",
                          vertical_alignment="center")
        left = r2.container(horizontal=True, vertical_alignment="center", width="content")
        tools = r2.container(horizontal=True, vertical_alignment="center", width="content")
        tools.checkbox("Hide cleaned-up", key="hide_done", **hide_default)
        if KINDS[kind_name] == "similar":
            strictness_slider(scan_id)
        if ss.get("sel_scan") != scan_id:  # selection remembered per scan, across restarts
            ss.selected, ss.sel_scan = load_selection(scan_id), scan_id
        with st.spinner("Loading groups…"):
            data = load_groups(scan_id, data_version())
        dup_paths = [m.path for _, ms in data for m in ms]
        if ss.get("hide_done", True):
            data = [(g, ms) for g, ms in data
                    if sum(m.status != "quarantined" for m in ms) > 1]
        every_kind = data  # selection and "Quarantine selected" cover both kinds
        if KINDS[kind_name]:
            data = [(g, ms) for g, ms in data if g.kind == KINDS[kind_name]]
        pages = max(1, -(-len(data) // per_page))
        ss.page_no = min(max(1, ss.get("page_no", 1)), pages)
        start = (ss.page_no - 1) * per_page
        shown = data[start:start + per_page]
        root = next(r.root for r in all_scans() if r.id == scan_id)
        choices = load_folder_choices(root)
        n_keep = sum(c == KEEP for c in choices.values())
        with left:
            if st.button("Choose folders…", icon=":material/folder:"):
                ss.fd_draft, ss.fd_at = dict(choices), root
                ss.fd_open = ss.get("fd_open", 0) + 1  # fresh widget keys each time it opens
                folder_dialog(root, dup_paths)
            st.caption(f"{n_keep} Keep, {len(choices) - n_keep} Quarantine")

        n_images = sum(len(ms) for _, ms in data)
        extra = sum(sum(m.status != "quarantined" for m in ms) - 1 for _, ms in data)
        reclaim = sum(g.reclaimable_bytes for g, _ in data)
        st.markdown(f"### {extra:,} extra copies, up to {mb(reclaim)} to free")
        st.caption(f"{len(data):,} groups, {n_images:,} images. Click a photo to mark it; "
                   "the amber Keep tab is the suggested copy.",
                   help="Suggested copy: Keep here folders first, Quarantine from here last, "
                        "then the name without (1), then highest resolution. In Near and "
                        "Similar groups the highest resolution wins first.")

        if tools.button("Select extras", help="On this page, Exact groups only: "
                        "marks every copy except the suggested keeper. Near and Similar groups "
                        "are never 100% the same, so pick those by hand."):
            for g, ms in shown:
                if g.kind != "exact":
                    continue
                alive = [m for m in ms if m.status != "quarantined"]
                if len(alive) > 1:
                    keeper = pick_keeper(alive, choices, g.kind)
                    ss.selected |= {m.id for m in alive if m.id != keeper.id}
            st.rerun()
        if tools.button("Clear selection", disabled=not ss.selected):
            ss.selected = set()
            st.rerun()
        review_grid(data, every_kind, scan_id, choices, per_page, kind_name)
