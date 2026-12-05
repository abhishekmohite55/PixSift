"""Database writes for a finished scan: the scan row, its files and its groups."""
from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import insert

from pixsift.db import files, group_members, groups, scans
from pixsift.keeper import pick_keeper
from pixsift.near import to_bits

if TYPE_CHECKING:
    from pixsift.scan import FileInfo


def save_scan(engine, scan_row: dict, items: list[FileInfo],
              found: dict[str, list[list[FileInfo]]]) -> int:
    """Write the scan, its files and its groups in one transaction; return the scan id."""
    with engine.begin() as conn:
        scan_id = conn.execute(insert(scans).values(**scan_row)).inserted_primary_key[0]
        for start in range(0, len(items), 1000):
            save_files(conn, scan_id, items[start:start + 1000])
        for kind, kind_groups in found.items():
            for group in kind_groups:
                save_group(conn, scan_id, kind, group, pick_keeper(group, kind=kind))
    return scan_id


def save_files(conn, scan_id: int, batch: list[FileInfo]) -> None:
    """Insert a batch of files and remember each new row id in f.extra["id"]."""
    rows = [{"scan_id": scan_id, "path": f.path, "size_bytes": f.size_bytes,
             "modified_at": f.modified_at, "sha256": f.sha256, "width": f.width,
             "height": f.height, "taken_at": f.taken_at, "status": f.status, "error": f.error,
             "phash": to_bits(f.phash) if f.phash is not None else None}
            for f in batch]
    stmt = insert(files).returning(files.c.id, sort_by_parameter_order=True)
    ids = conn.execute(stmt, rows).scalars().all()
    for f, file_id in zip(batch, ids, strict=True):
        f.extra["id"] = file_id


def save_group(conn, scan_id: int, kind: str, group: list[FileInfo], keeper: FileInfo) -> None:
    group_id = conn.execute(insert(groups).values(
        scan_id=scan_id, kind=kind,
        reclaimable_bytes=sum(f.size_bytes for f in group) - keeper.size_bytes,
    )).inserted_primary_key[0]
    conn.execute(insert(group_members), [
        {"group_id": group_id, "file_id": f.extra["id"], "is_keeper": f is keeper} for f in group
    ])
