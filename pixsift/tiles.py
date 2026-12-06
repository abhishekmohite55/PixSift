"""Clickable thumbnail tiles for a page of duplicate groups (Streamlit components v2).

Group boxes sit in a grid of tile-wide columns; each box spans one column per image.
Dense packing lets a later, smaller group fill a gap, so lines have little blank space.

Click a tile (or its check box) to mark it for quarantine; the magnifier button opens
a preview. Text is set with textContent,
never innerHTML, because file names come from the user's disk.
"""
import streamlit as st

CSS = """
.page { display: grid; grid-auto-flow: row dense; gap: 12px; align-items: start; }
.group { min-width: 0; box-sizing: border-box; padding: 12px;
         background: var(--ps-raised, #17191C); border-radius: 12px; }
.title { font-size: 13px; margin: 0 0 8px; color: var(--ps-muted, #9A9893); }
.title b { font-weight: 500; color: var(--ps-text, #E8E6E1); }
.grid { display: flex; flex-wrap: wrap; gap: 8px; }
.tile { box-sizing: border-box; border: 2px solid transparent; border-radius: 8px; padding: 4px;
        cursor: pointer; position: relative; background: var(--ps-bg, #111214);
        font-size: 12px; line-height: 16px; color: var(--ps-muted, #9A9893); }
.tile:focus-visible { outline: 2px solid var(--ps-text, #E8E6E1); outline-offset: 2px; }
.tile.sel { border-color: var(--ps-bad, #D9776F); }
.tile.done { cursor: default; opacity: 0.5; }
.tile img { width: 100%; height: 96px; object-fit: contain; display: block;
            background: #000; border-radius: 2px; }  /* 8 outer - 4 padding - 2 border */
.tile.sel img { opacity: 0.4; }
.nopreview { height: 96px; display: flex; align-items: center; justify-content: center;
             background: #000; border-radius: 2px; }
.box { position: absolute; top: 8px; right: 8px; width: 20px; height: 20px; border-radius: 4px;
       box-sizing: border-box; border: 1.5px solid var(--ps-muted, #9A9893);
       background: rgba(17, 18, 20, 0.7); color: var(--ps-bg, #111214); font-size: 13px;
       display: flex; align-items: center; justify-content: center; }
.tile.sel .box { background: var(--ps-bad, #D9776F); border-color: var(--ps-bad, #D9776F); }
.zoom { position: absolute; top: 76px; right: 8px; width: 24px; height: 24px; padding: 0;
        border-radius: 4px; border: 1px solid var(--ps-line, #2B2E33); cursor: zoom-in;
        background: rgba(17, 18, 20, 0.8); color: var(--ps-text, #E8E6E1); font-size: 13px; }
.zoom:focus-visible { border-color: var(--ps-text, #E8E6E1); }
.keep { position: absolute; top: 4px; left: 4px; padding: 2px 8px; border-radius: 4px 0 4px 0;
        background: var(--ps-accent, #E9A23B); color: #111214; font-size: 12px; font-weight: 500; }
.state { margin-top: 4px; font-weight: 500; color: var(--ps-bad, #D9776F); }
.state.qdone { color: var(--ps-muted, #9A9893); }
.name { display: flex; min-width: 0; font-weight: 500; margin-top: 8px; color: var(--ps-text, #E8E6E1); }
.name .stem { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.name .ext { flex-shrink: 0; }
.dir { word-break: break-all; }
.info { font-variant-numeric: tabular-nums; }
.restore { margin-top: 8px; font: inherit; padding: 4px 12px; cursor: pointer;
           border-radius: 8px; border: 1px solid var(--ps-line, #2B2E33);
           background: transparent; color: var(--ps-text, #E8E6E1); }
@media (hover: hover) and (pointer: fine) {
  .tile:hover { border-color: var(--ps-line, #2B2E33); }
  .zoom:hover, .restore:hover { border-color: var(--ps-text, #E8E6E1); }
}
"""

JS = """
export default function (component) {
  const { data, parentElement, setTriggerValue } = component;
  let page = parentElement.querySelector('.page');
  if (!page) { page = document.createElement('div'); page.className = 'page';
               parentElement.appendChild(page); }
  page.replaceChildren();
  // One grid column per tile; the extra 24px covers the box padding, border and tile gaps.
  const colPx = (data.tile_px || 170) + 24;
  page.style.gridTemplateColumns = `repeat(auto-fill, ${colPx}px)`;
  const fit = () => {  // a box never spans more columns than the window has
    const cols = Math.max(1, Math.floor((page.clientWidth + 12) / (colPx + 12)));
    for (const box of page.children) {
      box.style.gridColumn = `span ${Math.min(Number(box.dataset.copies), cols)}`;
    }
  };
  const el = (tag, cls, text) => { const e = document.createElement(tag);
    if (cls) e.className = cls; if (text !== undefined) e.textContent = text; return e; };
  for (const g of (data && data.groups) || []) {
  const box = el('div', 'group');
  box.dataset.copies = g.tiles.length;
  const title = el('div', 'title');
  title.appendChild(el('b', '', g.title));
  title.appendChild(document.createTextNode(', ' + g.subtitle));
  box.appendChild(title);
  const grid = el('div', 'grid');
  box.appendChild(grid);
  page.appendChild(box);
  for (const t of g.tiles) {
    const tile = el('div', 'tile' + (t.selected ? ' sel' : '') + (t.quarantined ? ' done' : ''));
    tile.style.width = (data.tile_px || 170) + 'px';
    tile.title = t.path;
    if (!t.quarantined) { tile.tabIndex = 0; tile.setAttribute('role', 'checkbox');
      tile.setAttribute('aria-checked', String(!!t.selected)); }
    if (t.src) { const img = el('img'); img.src = t.src; img.alt = t.name; tile.appendChild(img); }
    else { tile.appendChild(el('div', 'nopreview', 'No preview')); }
    if (!t.quarantined) tile.appendChild(el('div', 'box', t.selected ? '✓' : ''));
    const name = el('div', 'name');  // ellipsis in the middle: the extension stays visible
    const dot = t.name.lastIndexOf('.');
    name.appendChild(el('span', 'stem', dot > 0 ? t.name.slice(0, dot) : t.name));
    if (dot > 0) name.appendChild(el('span', 'ext', t.name.slice(dot)));
    tile.appendChild(name);
    tile.appendChild(el('div', 'dir', t.folder));
    tile.appendChild(el('div', 'info', t.info));
    if (t.keeper) tile.appendChild(el('span', 'keep', 'Keep'));
    const zoom = el('button', 'zoom', '🔍');
    zoom.title = 'Preview'; zoom.setAttribute('aria-label', 'Preview ' + t.name);
    zoom.onclick = (e) => { e.stopPropagation(); setTriggerValue('preview', t.id); };
    zoom.onkeydown = (e) => e.stopPropagation();  // Space/Enter press the button, not the tile
    tile.appendChild(zoom);
    if (t.selected) tile.appendChild(el('div', 'state', 'Move to quarantine'));
    if (t.quarantined) {
      tile.appendChild(el('div', 'state qdone', 'In quarantine'));
      const b = el('button', 'restore', 'Restore');
      b.onclick = (e) => { e.stopPropagation(); setTriggerValue('restore', t.id); };
      tile.appendChild(b);
    } else {
      tile.onclick = () => {
        tile.classList.toggle('sel');  // instant feedback; Python re-renders the real state
        setTriggerValue('toggle', t.id);
      };
      tile.onkeydown = (e) => { if (e.key === ' ' || e.key === 'Enter') {
        e.preventDefault(); tile.onclick(); } };
    }
    grid.appendChild(tile);
  }
  }
  fit();
  const observer = new ResizeObserver(fit);
  observer.observe(page);
  return () => observer.disconnect();
}
"""

_tiles = st.components.v2.component("pixsift_tiles", css=CSS, js=JS)


def tile_grid(groups: list[dict], tile_px: int, key: str, on_toggle, on_restore, on_preview):
    """Show group boxes ({title, subtitle, tiles}). on_toggle / on_restore / on_preview
    (each gets a file id) run before the next rerun."""
    def fire(name, handler):
        value = getattr(st.session_state[key], name, None)
        if value is not None:
            handler(value)

    return _tiles(data={"groups": groups, "tile_px": tile_px}, key=key,
                  on_toggle_change=lambda: fire("toggle", on_toggle),
                  on_restore_change=lambda: fire("restore", on_restore),
                  on_preview_change=lambda: fire("preview", on_preview))
