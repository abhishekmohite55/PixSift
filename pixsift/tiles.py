"""Clickable thumbnail tiles for a page of duplicate groups (Streamlit components v2).

Group boxes sit in a grid of tile-wide columns; each box spans one column per image.
Dense packing lets a later, smaller group fill a gap, so lines have little blank space.

Click a tile (or its check box) to mark it for quarantine. Text is set with textContent,
never innerHTML, because file names come from the user's disk.
"""
import streamlit as st

CSS = """
.page { display: grid; grid-auto-flow: row dense; gap: 12px; align-items: start; }
.group { min-width: 0; box-sizing: border-box; padding: 8px 10px 10px;
         border: 1px solid var(--st-border-color, #2B2E33); border-radius: 10px; }
.title { font-size: 13px; margin: 0 0 6px; color: var(--st-text-color); }
.title b { font-weight: 600; }
.grid { display: flex; flex-wrap: wrap; gap: 8px; }
.tile { box-sizing: border-box; border: 3px solid transparent; border-radius: 8px; padding: 4px;
        cursor: pointer; position: relative; background: var(--st-secondary-background-color);
        font-size: 11px; line-height: 1.25; color: var(--st-text-color); }
.tile:hover { border-color: var(--st-border-color, #bbb); }
.tile.sel { border-color: #e5484d; background: rgba(229, 72, 77, 0.12); }
.tile.done { cursor: default; opacity: 0.55; }
.tile img { width: 100%; height: 95px; object-fit: contain; display: block;
            background: rgba(0, 0, 0, 0.06); border-radius: 4px; }
.tile.sel img { opacity: 0.6; }
.box { position: absolute; top: 8px; left: 8px; width: 22px; height: 22px; border-radius: 4px;
       background: #fff; border: 2px solid #888; color: #fff; font-weight: bold;
       display: flex; align-items: center; justify-content: center; font-size: 15px; }
.tile.sel .box { background: #e5484d; border-color: #e5484d; }
.badge { display: inline-block; padding: 1px 6px; border-radius: 10px; margin-top: 3px;
         font-size: 11px; }
.keep { background: #fff3c4; color: #6b5300; }
.q { background: #e5484d; color: #fff; }
.qdone { background: #888; color: #fff; }
.name { font-weight: 600; word-break: break-all; margin-top: 4px; }
.dir { opacity: 0.75; word-break: break-all; }
.restore { margin-top: 4px; font-size: 11px; cursor: pointer; }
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
  title.appendChild(document.createTextNode(' · ' + g.subtitle));
  box.appendChild(title);
  const grid = el('div', 'grid');
  box.appendChild(grid);
  page.appendChild(box);
  for (const t of g.tiles) {
    const tile = el('div', 'tile' + (t.selected ? ' sel' : '') + (t.quarantined ? ' done' : ''));
    tile.style.width = (data.tile_px || 170) + 'px';
    tile.title = t.path;
    if (t.src) { const img = el('img'); img.src = t.src; img.alt = t.name; tile.appendChild(img); }
    else { tile.appendChild(el('div', '', '(no preview)')); }
    if (!t.quarantined) tile.appendChild(el('div', 'box', t.selected ? '✓' : ''));
    tile.appendChild(el('div', 'name', t.name));
    tile.appendChild(el('div', 'dir', t.folder));
    tile.appendChild(el('div', '', t.info));
    if (t.keeper) tile.appendChild(el('span', 'badge keep', '★ suggested keeper'));
    if (t.selected) tile.appendChild(el('span', 'badge q', 'Will be quarantined'));
    if (t.quarantined) {
      tile.appendChild(el('span', 'badge qdone', 'In quarantine'));
      const b = el('button', 'restore', 'Restore');
      b.onclick = (e) => { e.stopPropagation(); setTriggerValue('restore', t.id); };
      tile.appendChild(b);
    } else {
      tile.onclick = () => {
        tile.classList.toggle('sel');  // instant feedback; Python re-renders the real state
        setTriggerValue('toggle', t.id);
      };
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


def tile_grid(groups: list[dict], tile_px: int, key: str, on_toggle, on_restore):
    """Show group boxes ({title, subtitle, tiles}). on_toggle(file_id) / on_restore(file_id)
    run before the next rerun."""
    def fire(name, handler):
        value = getattr(st.session_state[key], name, None)
        if value is not None:
            handler(value)

    return _tiles(data={"groups": groups, "tile_px": tile_px}, key=key,
                  on_toggle_change=lambda: fire("toggle", on_toggle),
                  on_restore_change=lambda: fire("restore", on_restore))
