"""Keeper rule (R5): highest resolution, then largest file, then oldest date."""
from datetime import datetime


def keeper_sort_key(f) -> tuple:
    pixels = (f.width or 0) * (f.height or 0)
    date = f.taken_at or f.modified_at or datetime.max
    # Sort ascending: more pixels first, bigger file first, older date first, then path for ties.
    return (-pixels, -f.size_bytes, date, f.path)


def pick_keeper(members):
    """Return the member PixSift suggests keeping. Works on any object with the file fields."""
    return min(members, key=keeper_sort_key)


def plan_quarantine(groups, selected: set[int]):
    """Turn selected file ids into quarantine work, never emptying a group.

    groups: (group_id, members) pairs; members have id and status.
    Returns (plan, blocked): plan = [(group_id, keeper_id, [file ids to move])],
    blocked = group ids where every remaining copy was selected (skipped).
    """
    plan, blocked = [], []
    for group_id, members in groups:
        alive = [m for m in members if m.status != "quarantined"]
        picked = [m.id for m in alive if m.id in selected]
        if not picked:
            continue
        keep = [m for m in alive if m.id not in selected]
        if not keep:
            blocked.append(group_id)
            continue
        plan.append((group_id, pick_keeper(keep).id, picked))
    return plan, blocked
