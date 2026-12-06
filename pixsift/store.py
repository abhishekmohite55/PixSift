"""Database writes: a finished scan (scan row, files, groups) and CLIP results (Stage 4)."""
from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import bindparam, delete, insert, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert

from pixsift import config
from pixsift.db import embeddings, files, group_members, groups, scans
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


def save_embed_batch(engine, vectors: list[tuple[str, list[float]]],
                     hashes: list[tuple[int, str]], errors: list[tuple[int, str]]) -> None:
    """One resume point of a CLIP run, in one transaction: new vectors (by sha256), the
    sha256 of files that had none, and files CLIP could not read (listed as unreadable)."""
    with engine.begin() as conn:
        if vectors:
            now = datetime.now()
            stmt = pg_insert(embeddings).values([
                {"sha256": sha, "embedding": vec, "model": config.CLIP_MODEL_NAME,
                 "created_at": now} for sha, vec in vectors])
            conn.execute(stmt.on_conflict_do_update(
                index_elements=[embeddings.c.sha256],
                set_={"embedding": stmt.excluded.embedding, "model": stmt.excluded.model,
                      "created_at": stmt.excluded.created_at}))
        if hashes:
            conn.execute(update(files).where(files.c.id == bindparam("fid"))
                         .values(sha256=bindparam("sha")),
                         [{"fid": fid, "sha": sha} for fid, sha in hashes])
        if errors:
            conn.execute(update(files).where(files.c.id == bindparam("fid"))
                         .values(status="unreadable", error=bindparam("err")),
                         [{"fid": fid, "err": err} for fid, err in errors])


def replace_similar_groups(engine, scan_id: int, found: list[tuple[list, object]]) -> None:
    """Swap the scan's similar groups for new ones: found = [(member rows, keeper row)]."""
    with engine.begin() as conn:
        old = select(groups.c.id).where(groups.c.scan_id == scan_id, groups.c.kind == "similar")
        conn.execute(delete(group_members).where(group_members.c.group_id.in_(old)))
        conn.execute(delete(groups).where(groups.c.scan_id == scan_id,
                                          groups.c.kind == "similar"))
        if not found:
            return
        group_ids = conn.execute(
            insert(groups).returning(groups.c.id, sort_by_parameter_order=True),
            [{"scan_id": scan_id, "kind": "similar",
              "reclaimable_bytes": sum(m.size_bytes for m in members) - keeper.size_bytes}
             for members, keeper in found]).scalars().all()
        conn.execute(insert(group_members), [
            {"group_id": group_id, "file_id": m.id, "is_keeper": m.id == keeper.id}
            for group_id, (members, keeper) in zip(group_ids, found, strict=True)
            for m in members])


def save_embed_times(engine, scan_id: int, times: dict) -> None:
    with engine.begin() as conn:
        conn.execute(update(scans).where(scans.c.id == scan_id).values(**times))
