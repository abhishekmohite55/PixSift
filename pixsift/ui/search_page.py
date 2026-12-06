"""Search step (Stage 4): find photos by describing them, and the 20-query check."""
import streamlit as st

from pixsift import config
from pixsift.report import scan_report
from pixsift.search import load_checks, save_check, search
from pixsift.tiles import tile_grid
from pixsift.ui.common import get_engine, pick_scan
from pixsift.ui.review_page import preview_dialog, tile_data

ss = st.session_state


@st.cache_data(max_entries=50, show_spinner=False)
def cached_search(scan_id: int, text: str) -> list:
    return search(get_engine(), scan_id, text, config.SEARCH_RESULTS)


def show_preview(file_id):
    ss.search_preview = int(file_id)


def answer(scan_id: int, query: str, good: bool):
    save_check(scan_id, query, good)


def show():
    c = st.columns([3, 4], vertical_alignment="bottom")
    with c[0]:
        scan_id = pick_scan("Scan", "search_scan")
    if not scan_id:
        return
    if not scan_report(get_engine(), scan_id)["images_with_vectors"]:
        st.info("This scan has no CLIP vectors yet. On the Scan step, open "
                "**Similar shots + text search (CLIP)** and run CLIP on this scan.")
        return
    query = c[1].text_input("Describe the photo", key="search_q",
                            placeholder="e.g. sunset at the beach, birthday cake, dog in snow")
    query = (query or "").strip()
    if query:
        with st.spinner("Searching… (the first search loads the CLIP model)"):
            hits = cached_search(scan_id, query)
        n = config.SEARCH_TOP_N_CHECK
        with st.container(horizontal=True, vertical_alignment="center"):
            st.markdown(f"**Right photo in the top {n}?**")
            st.button("Yes", icon=":material/check:", on_click=answer,
                      args=(scan_id, query, True))
            st.button("No", icon=":material/close:", on_click=answer,
                      args=(scan_id, query, False))
            done = load_checks(scan_id).get(query)
            if done is not None:
                st.caption(f"Saved: {'Yes' if done else 'No'}")
        by_id = {h.id: h for h in hits}
        tile_grid([{"title": f"“{query}”",
                    "subtitle": f"{len(hits)} best matches, best first (score = CLIP cosine)",
                    "tiles": [{**tile_data(h, None, None),
                               "info": f"#{i} · score {h.score:.3f}"}
                              for i, h in enumerate(hits, 1)]}],
                  config.TILE_PX, key="search_tiles", on_toggle=lambda _id: None,
                  on_restore=lambda _id: None, on_preview=show_preview)
        if ss.get("search_preview") in by_id:
            preview_dialog(by_id[ss.pop("search_preview")], None, "search", None, None)

    checks = load_checks(scan_id)
    if checks:
        yes = sum(checks.values())
        st.markdown(f"**Query check:** {yes} of {len(checks)} queries had a right photo in the "
                    f"top {config.SEARCH_TOP_N_CHECK} (goal: 20 queries).")
        with st.expander("Checked queries"):
            st.dataframe([{"Query": q, "Right photo in top": "Yes" if g else "No"}
                          for q, g in checks.items()], hide_index=True)
