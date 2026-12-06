"""Keeper rule (R5): copy in a "Keep here" folder, then not in a "Quarantine from here" folder,
then no copy suffix in the name, then highest resolution, largest file, oldest date.

Near groups (Stage 3, owner 5 Dec 2026): highest resolution comes first, then the order above,
because near copies are often smaller, re-compressed versions.
Similar groups (Stage 4) use the near order too."""
import os
import re
from collections import Counter
from datetime import datetime

# "photo (1).jpg", "photo(2).jpg", "photo - Copy.jpg", "photo - Copy (2).jpg" are the copies.
COPY_SUFFIX = re.compile(r"(\s*\(\d+\)|\s*-\s*copy(\s*\(\d+\))?)$", re.IGNORECASE)
KEEP, DUMP = "keep", "dump"  # folder choices: {folder: KEEP or DUMP}
CHOICE_RANK = {KEEP: 0, "": 1, DUMP: 2}


def has_copy_suffix(path: str) -> bool:
    stem = os.path.splitext(os.path.basename(path))[0]
    return bool(COPY_SUFFIX.search(stem))


def folder_choice(path: str, choices: dict[str, str]) -> str:
    """KEEP, DUMP or "" from the nearest chosen folder above path; a sub-folder beats its parent."""
    here = os.path.normcase(os.path.dirname(path))
    best, best_len = "", -1
    for folder, choice in choices.items():
        d = os.path.normcase(folder).rstrip("\\/")
        if (here == d or here.startswith(d + os.sep)) and len(d) > best_len:
            best, best_len = choice, len(d)
    return best


def subfolder_counts(paths, folder: str) -> list[tuple[str, int]]:
    """Direct sub-folders of folder that hold any of paths, with how many each holds
    (its sub-folders included), sorted by name."""
    base = os.path.normcase(folder).rstrip("\\/") + os.sep
    counts = Counter()
    for p in paths:
        d = os.path.dirname(p)
        if os.path.normcase(d).startswith(base):
            counts[d[len(base):].split(os.sep)[0]] += 1
    return [(os.path.join(folder, name), n)
            for name, n in sorted(counts.items(), key=lambda kv: kv[0].lower())]


def keeper_sort_key(f, choices=None, kind: str = "exact") -> tuple:
    pixels = (f.width or 0) * (f.height or 0)
    date = f.taken_at or f.modified_at or datetime.max
    # Sort ascending: "Keep here" first, "Quarantine from here" last, plain name first,
    # more pixels first, bigger file first, older date first, then path for ties.
    key = (CHOICE_RANK[folder_choice(f.path, choices or {})], has_copy_suffix(f.path),
           -pixels, -f.size_bytes, date, f.path)
    return (-pixels, *key) if kind in ("near", "similar") else key


def pick_keeper(members, choices=None, kind: str = "exact"):
    """Return the member PixSift suggests keeping. Works on any object with the file fields."""
    return min(members, key=lambda f: keeper_sort_key(f, choices, kind))


def plan_quarantine(groups, selected: set[int], choices=None):
    """Turn selected file ids into quarantine work, never emptying a group.

    groups: (group_id, members) or (group_id, members, kind); members have id and status.
    Returns (plan, blocked): plan = [(group_id, keeper_id, [file ids to move])],
    blocked = group ids where every remaining copy was selected (skipped).
    """
    plan, blocked = [], []
    for group_id, members, *kind in groups:
        alive = [m for m in members if m.status != "quarantined"]
        picked = [m.id for m in alive if m.id in selected]
        if not picked:
            continue
        keep = [m for m in alive if m.id not in selected]
        if not keep:
            blocked.append(group_id)
            continue
        plan.append((group_id, pick_keeper(keep, choices, *kind).id, picked))
    return plan, blocked
