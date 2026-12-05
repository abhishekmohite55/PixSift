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
