"""Windows-style folder grid (Streamlit components v2), used in two places:

- "Choose folders" popup (Review): click to select (Ctrl/Shift-click for several),
  double-click to open; the action bar marks folders "Quarantine from here" or "Keep here".
- Scan page folder browser (data.browse = true): no action bar, one click opens a folder.
Text is set with textContent, never innerHTML, because folder names come from the user's disk.
"""
import streamlit as st

CSS = """
.ex { font-size: 13px; color: var(--ps-text, #E8E6E1); user-select: none; }
.bar { display: flex; flex-wrap: wrap; align-items: center; gap: 4px; padding: 8px;
       border: 1px solid var(--ps-line, #2B2E33); border-radius: 8px; margin-bottom: 8px; }
.bar .sep { flex: 1; }
.btn { font: inherit; padding: 4px 12px; border-radius: 8px; cursor: pointer;
       border: 1px solid var(--ps-line, #2B2E33); background: transparent;
       color: var(--ps-text, #E8E6E1); }
.btn:disabled { opacity: 0.4; cursor: default; }
.btn.dump { color: var(--ps-bad, #D9776F); }
.btn.keep { color: var(--ps-accent, #E9A23B); }
.crumb { font: inherit; background: none; border: none; padding: 2px 4px; cursor: pointer;
         color: var(--ps-muted, #9A9893); }
.crumb.here { color: var(--ps-text, #E8E6E1); font-weight: 500; cursor: default;
              text-decoration: none; }
.hint { color: var(--ps-muted, #9A9893); margin: 0 0 8px; }
.grid { display: grid; grid-template-columns: repeat(auto-fill, 112px); gap: 4px;
        max-height: 420px; overflow-y: auto; }
.f { position: relative; padding: 8px 4px; border-radius: 6px; text-align: center;
     border: 1px solid transparent; cursor: default; }
.f.sel { background: rgba(255, 255, 255, 0.08); border-color: var(--ps-text, #E8E6E1); }
.f:focus-visible { outline: 2px solid var(--ps-text, #E8E6E1); outline-offset: 1px; }
.f svg { width: 64px; height: 52px; display: block; margin: 0 auto; }
.name { margin-top: 4px; word-break: break-word; line-height: 16px; }
.count { color: var(--ps-muted, #9A9893); font-size: 12px; }
.badge { position: absolute; top: 6px; right: 18px; width: 22px; height: 22px;
         border-radius: 50%; font-size: 12px; display: flex; align-items: center;
         justify-content: center; color: #111214; }
.badge.dump { background: var(--ps-bad, #D9776F); }
.badge.keep { background: var(--ps-accent, #E9A23B); }
.badge.inherited { opacity: 0.45; }
.empty { color: var(--ps-muted, #9A9893); padding: 24px 0; }
@media (hover: hover) and (pointer: fine) {
  .btn:hover:not(:disabled) { border-color: var(--ps-text, #E8E6E1); }
  .crumb:hover { color: var(--ps-text, #E8E6E1); text-decoration: underline; }
  .f:hover { background: rgba(255, 255, 255, 0.05); }
}
"""

JS = """
const SVG = 'http://www.w3.org/2000/svg';
function folderIcon() {  // classic yellow Explorer folder
  const svg = document.createElementNS(SVG, 'svg');
  svg.setAttribute('viewBox', '0 0 48 40'); svg.setAttribute('aria-hidden', 'true');
  const back = document.createElementNS(SVG, 'path');
  back.setAttribute('d', 'M2 6a3 3 0 0 1 3-3h13l5 5h20a3 3 0 0 1 3 3v24'
                       + 'a3 3 0 0 1-3 3H5a3 3 0 0 1-3-3z');
  back.setAttribute('fill', '#D9A43B');
  const front = document.createElementNS(SVG, 'path');
  front.setAttribute('d', 'M2 14a3 3 0 0 1 3-3h38a3 3 0 0 1 3 3v21a3 3 0 0 1-3 3H5a3 3 0 0 1-3-3z');
  front.setAttribute('fill', '#F2C55C');
  svg.append(back, front);
  return svg;
}

export default function (component) {
  const { data, parentElement, setTriggerValue } = component;
  let root = parentElement.querySelector('.ex');
  if (!root) { root = document.createElement('div'); root.className = 'ex';
               parentElement.appendChild(root); }
  root.replaceChildren();
  const el = (tag, cls, text) => { const e = document.createElement(tag);
    if (cls) e.className = cls; if (text !== undefined) e.textContent = text; return e; };
  const button = (cls, text, onclick) => { const b = el('button', cls, text);
    b.type = 'button'; b.onclick = onclick; return b; };

  const folders = data.folders || [];
  const selected = new Set();
  let last = -1;

  // Breadcrumb + Up
  const nav = el('div', 'bar');
  nav.appendChild(button('btn', '⬆ Up', () => setTriggerValue('open', data.up)));
  nav.lastChild.disabled = !data.up;
  data.crumbs.forEach((c, i) => {
    if (i) nav.appendChild(el('span', 'count', '›'));
    const here = i === data.crumbs.length - 1;
    const b = button('crumb' + (here ? ' here' : ''), c.name,
                     () => { if (!here) setTriggerValue('open', c.path); });
    nav.appendChild(b);
  });
  root.appendChild(nav);

  // Action bar for the selected folders (not in browse mode)
  const info = el('span', 'count', 'Select folders, then mark them.');
  const mark = (choice) => () => setTriggerValue('mark', { paths: [...selected], choice });
  const actions = data.browse ? [] : [button('btn dump', 'Quarantine from here', mark('dump')),
                                      button('btn keep', '★ Keep here', mark('keep')),
                                      button('btn', 'Clear mark', mark(''))];
  if (!data.browse) {
    const act = el('div', 'bar');
    act.append(...actions, el('span', 'sep'), info);
    root.appendChild(act);
  }
  root.appendChild(el('p', 'hint', data.hint
    || 'Click to select, Ctrl/Shift-click for several, double-click to open.'));

  const grid = el('div', 'grid');
  root.appendChild(grid);
  const tiles = [];
  const refresh = () => {
    tiles.forEach((t, i) => { const on = selected.has(folders[i].path);
      t.classList.toggle('sel', on); t.setAttribute('aria-selected', String(on)); });
    actions.forEach(b => { b.disabled = selected.size === 0; });
    info.textContent = selected.size ? `${selected.size} selected`
                                     : 'Select folders, then mark them.';
  };
  folders.forEach((f, i) => {
    const t = el('div', 'f'); t.tabIndex = 0; t.setAttribute('role', 'option'); t.title = f.path;
    t.appendChild(folderIcon());
    const mk = f.own || f.inherited;
    if (mk) {
      const b = el('span', 'badge ' + mk + (f.own ? '' : ' inherited'),
                   mk === 'dump' ? '🗑' : '★');
      b.title = (mk === 'dump' ? 'Quarantine from here' : 'Keep here')
                + (f.own ? '' : ' (from parent)');
      t.appendChild(b);
    }
    t.appendChild(el('div', 'name', f.name));
    if (f.count != null) {
      t.appendChild(el('div', 'count', f.count.toLocaleString() + ' duplicates'));
    }
    t.onclick = data.browse ? () => setTriggerValue('open', f.path) : (e) => {
      if (e.shiftKey && last >= 0) {
        const [a, b] = [Math.min(last, i), Math.max(last, i)];
        for (let k = a; k <= b; k++) selected.add(folders[k].path);
      } else if (e.ctrlKey || e.metaKey) {
        selected.has(f.path) ? selected.delete(f.path) : selected.add(f.path);
        last = i;
      } else { selected.clear(); selected.add(f.path); last = i; }
      refresh();
    };
    t.ondblclick = () => setTriggerValue('open', f.path);
    t.onkeydown = (e) => {
      if (e.key === 'Enter') setTriggerValue('open', f.path);
      if (e.key === ' ' && !data.browse) { e.preventDefault(); t.onclick({ ctrlKey: true }); }
    };
    tiles.push(t); grid.appendChild(t);
  });
  if (!folders.length) {
    grid.appendChild(el('div', 'empty', data.empty || 'No sub-folders with duplicates here.'));
  }
  refresh();
}
"""

_explorer = st.components.v2.component("pixsift_folders", css=CSS, js=JS)


def folder_explorer(data: dict, key: str, on_open, on_mark=None):
    """data: {crumbs: [{name, path}], up: path or None, folders: [{path, name, count, own,
    inherited}], browse, hint, empty}. on_open(path) / on_mark({paths, choice}) run before
    the next rerun. With browse=True there is no marking: one click opens a folder."""
    def fire(name, handler):
        value = getattr(st.session_state[key], name, None)
        if value is not None:
            handler(value)

    return _explorer(data=data, key=key,
                     on_open_change=lambda: fire("open", on_open),
                     on_mark_change=lambda: fire("mark", on_mark) if on_mark else None)
