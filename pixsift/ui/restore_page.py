"""Quarantine & restore step: every file in quarantine, restore one or all."""
import html

import streamlit as st

from pixsift import config
from pixsift.quarantine import QuarantineError, restore
from pixsift.ui.common import get_engine, open_actions


def show():
    st.write(f"Quarantined files sit in `{config.QUARANTINE_DIR_NAME}` inside the scanned "
             "folder, keeping their sub-folders. PixSift never deletes; empty that folder "
             "yourself when you are sure.")
    rows = open_actions()
    st.caption(f"{len(rows):,} files in quarantine.")
    if rows and st.button("Restore all"):
        errors = []
        for a in rows:
            try:
                restore(get_engine(), a.id)
            except (QuarantineError, OSError) as exc:
                errors.append(str(exc))
        for e in errors:
            st.error(e)
        if not errors:
            st.rerun()
    for a in rows[:200]:
        with st.container(key=f"qrow_{a.id}"):
            c1, c2 = st.columns([5, 1], vertical_alignment="center")
            c1.html(f'<div class="ps-label">From, moved {a.done_at:%d %b %Y %H:%M}</div>'
                    f'<div class="ps-path">{html.escape(a.from_path)}</div>'
                    '<div class="ps-label">Now in</div>'
                    f'<div class="ps-path">{html.escape(a.to_path)}</div>')
            if c2.button("Restore", key=f"ra{a.id}"):
                try:
                    restore(get_engine(), a.id)
                    st.rerun()
                except (QuarantineError, OSError) as exc:
                    st.error(str(exc))
