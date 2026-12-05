"""Tune near step: label sampled pHash pairs, see precision per threshold."""
import html
import os

import streamlit as st
from sqlalchemy import select

from pixsift import config
from pixsift.db import files
from pixsift.near import from_bits, sample_pairs, threshold_table
from pixsift.ui.common import get_engine, load_labels, mb, pick_scan, save_labels, thumbnail


@st.cache_data(show_spinner="Finding pairs to label…")
def tune_pairs(scan_id: int):
    """Sampled near pairs for one scan: (pairs, {file id: row}). One file per sha256, so
    byte-for-byte copies are never offered for labelling."""
    with get_engine().connect() as conn:
        rows = conn.execute(select(files.c.id, files.c.path, files.c.sha256, files.c.phash,
                                   files.c.width, files.c.height, files.c.size_bytes)
                            .where(files.c.scan_id == scan_id, files.c.status == "ok",
                                   files.c.phash.is_not(None))
                            .order_by(files.c.id)).all()
    seen, by_id = set(), {}
    for r in rows:
        if r.sha256 and r.sha256 in seen:
            continue
        seen.add(r.sha256)
        by_id[r.id] = r
    hashes = {i: from_bits(str(r.phash)) for i, r in by_id.items()}
    pairs = sample_pairs(hashes, config.TUNE_PAIRS, config.TUNE_MAX_DISTANCE, seed=scan_id)
    return pairs, by_id


def pair_side(col, r):
    try:
        raw = thumbnail(r.path, os.path.getmtime(r.path))
    except OSError:
        raw = None
    if raw:
        col.image(raw, width="stretch")
    else:
        col.warning("Cannot show this image (moved or unreadable).")
    col.caption(f"{r.width}×{r.height}, {mb(r.size_bytes)}")
    col.html(f'<div class="ps-path">{html.escape(r.path)}</div>')


def show():
    st.write("Label pairs as the **same photo** (resized, re-compressed, lightly edited) or "
             "**different**. The table then shows, for each pHash distance, how many pairs "
             "PixSift would call near duplicates and how many of those you said are really "
             "the same (precision). Pick the threshold from it.")
    scan_id = pick_scan("Scan", "tune_scan")
    if scan_id:
        pairs, by_id = tune_pairs(scan_id)
        labels = load_labels(scan_id)
        todo = [p for p in pairs if f"{p[0]}-{p[1]}" not in labels]
        n_done = len(pairs) - len(todo)
        if not pairs:
            st.info("No pairs found. Re-scan the folder: scans made before Stage 3 have no "
                    "pHash.")
        elif len(pairs) < config.TUNE_PAIRS:
            st.caption(f"This folder has only {len(pairs)} candidate pairs within distance "
                       f"{config.TUNE_MAX_DISTANCE}.")
        if pairs:
            st.progress(n_done / len(pairs), text=f"{n_done} of {len(pairs)} pairs labelled")
        if todo:
            a, b, dist = todo[0]
            key = f"{a}-{b}"
            left, right = st.columns(2, gap="large")
            pair_side(left, by_id[a])
            pair_side(right, by_id[b])

            def label(value, key=key, dist=dist):
                labels[key] = [dist, value]
                save_labels(scan_id, labels)

            with st.container(horizontal=True, horizontal_alignment="center"):
                st.button("Same photo", type="primary", icon=":material/check:",
                          on_click=label, args=(True,))
                st.button("Different", icon=":material/close:", on_click=label, args=(False,))
        if labels:
            if st.button("Undo last label", type="tertiary", icon=":material/undo:"):
                labels.pop(next(reversed(labels)))
                save_labels(scan_id, labels)
                st.rerun()
            st.markdown(f"**Threshold table** (in use now: distance <= "
                        f"{config.NEAR_MAX_DISTANCE})")
            st.dataframe(threshold_table(labels.values(), config.TUNE_MAX_DISTANCE),
                         hide_index=True, column_config={
                             "threshold": "Distance <=", "same": "Same (kept as near)",
                             "different": "Different (wrongly near)",
                             "precision": "Precision", "recall": "Recall"})
            st.caption("Pick the largest distance whose precision you are happy with, then "
                       "set near.max_distance in config.yaml and "
                       "re-scan.")
