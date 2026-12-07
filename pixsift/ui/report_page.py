"""Report step: the numbers for one scan."""
import streamlit as st
from sqlalchemy import select

from pixsift import config
from pixsift.db import files
from pixsift.near import threshold_table
from pixsift.report import duration, scan_report
from pixsift.search import load_checks
from pixsift.ui.common import get_engine, load_labels, pick_scan


def show():
    scan_id = pick_scan("Scan", "report_scan")
    if scan_id:
        r = scan_report(get_engine(), scan_id)
        # One answer first (how much can go), the other numbers small and neutral.
        facts = (("Images", f"{r['images']:,}"), ("Scanned", f"{r['gb_scanned']} GB"),
                 ("Exact groups", f"{r['exact_groups']:,}, {r['gb_reclaimable_exact']} GB"),
                 ("Near groups", f"{r['near_groups']:,}, {r['gb_reclaimable_near']} GB"),
                 ("Similar groups", f"{r['similar_groups']:,}, "
                                    f"{r['gb_reclaimable_similar']} GB if one shot kept"))
        st.html(f'<div class="ps-hero">{r["gb_reclaimable"]} GB</div>'
                f'<p class="ps-lead">can go: {r["exact_groups"]:,} exact and '
                f'{r["near_groups"]:,} near groups to review.</p><div class="ps-facts">'
                + "".join(f'<div class="ps-fact"><span class="ps-label">{k}</span><b>{v}</b></div>'
                          for k, v in facts) + "</div>")
        clip = r["clip"]
        if clip:
            st.write(f"CLIP: {clip['images']:,} images at **{clip['images_per_second']} "
                     f"images/s** (GPU alone {clip['gpu_images_per_second']} images/s). "
                     f"Waited {duration(clip['seconds_waiting_for_files'])} for files "
                     f"(disk + decode), {duration(clip['seconds_gpu'])} on the GPU. "
                     f"Images with vectors: {r['images_with_vectors']:,}.")
        checks = load_checks(scan_id)
        if checks:
            st.write(f"Text search: {sum(checks.values())} of {len(checks)} checked queries had "
                     f"a right photo in the top {config.SEARCH_TOP_N_CHECK}.")
        labels = load_labels(scan_id)
        if labels:
            row = threshold_table(labels.values(), config.NEAR_MAX_DISTANCE)[-1]
            st.write(f"pHash precision at distance <= {config.NEAR_MAX_DISTANCE}: "
                     f"{row['precision'] if row['precision'] is not None else 'n/a'} "
                     f"({row['same']} same, {row['different']} different, "
                     f"from {len(labels)} labelled pairs).")
        skipped = r["share_skipped_by_size_filter"]
        st.write((f"Size filter skipped {skipped:.1%} of files "
                  f"(only {r['files_hashed']:,} needed hashing). " if skipped is not None
                  else "Exact check (SHA-256) was off for this scan. ")
                 + (f"Taken from earlier scans (unchanged, not read again): "
                    f"{r['files_reused']:,}. " if r["files_reused"] is not None
                    else "Full scan (every file read). ")
                 + f"Unreadable: {r['unreadable']:,}. Quarantined: {r['quarantined']:,}.")
        st.markdown("**Time per step**")
        st.dataframe([{"Step": k, "Time": v} for k, v in r["seconds"].items()],
                     hide_index=True)
        with get_engine().connect() as conn:
            bad = conn.execute(select(files.c.path, files.c.error).where(
                files.c.scan_id == scan_id, files.c.status == "unreadable")).all()
        if bad:
            st.subheader("Unreadable files")
            st.dataframe([dict(path=b.path, error=b.error) for b in bad], width="stretch")
