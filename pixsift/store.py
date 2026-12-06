"""Database writes: a finished scan (scan row, files, groups), CLIP results (Stage 4),
earlier rows for the incremental scan and deleting old scans (Stage 5)."""
from __future__ import annotations

import json
import os
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import bindparam, delete, func, insert, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert

from pixsift import config
from pixsift.db import actions, embeddings, files, group_members, groups, scans, similar_pairs
from pixsift.keeper import pick_keeper
from pixsift.near import to_bits

if TYPE_CHECKING:
    from pixsift.scan import FileInfo


def earlier_rows(engine, root: str) -> dict:
    """Newest readable row per path under root, from any earlier scan: {path: row}.
    The incremental scan copies values from these rows for files that did not change."""
    prefix = root.rstrip("\\/") + os.sep
    like = prefix.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
    stmt = (select(files.c.path, files.c.size_bytes, files.c.modified_at, files.c.sha256,
                   files.c.width, files.c.height, files.c.taken_at, files.c.phash)
            .where(files.c.status == "ok", files.c.path.like(like, escape="\\"))
            .order_by(files.c.path, files.c.scan_id.desc())
            .distinct(files.c.path))  # Postgres DISTINCT ON (path): newest scan first
    with engine.connect() as conn:
        return {r.path: r for r in conn.execute(stmt)}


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
        # Lock the scan row: a second rebuild (fast slider moves, CLIP ending) waits here
        # instead of deleting groups this one has just written.
        conn.execute(select(scans.c.id).where(scans.c.id == scan_id).with_for_update())
        old = conn.execute(select(groups.c.id).where(
            groups.c.scan_id == scan_id, groups.c.kind == "similar")).scalars().all()
        if old:
            conn.execute(delete(group_members).where(group_members.c.group_id.in_(old)))
            conn.execute(delete(groups).where(groups.c.id.in_(old)))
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


def open_quarantine_count(conn, scan_id: int) -> int:
    """Files of this scan that sit in quarantine now (moved, not restored)."""
    return conn.execute(select(func.count()).select_from(actions)
                        .join(files, files.c.id == actions.c.file_id)
                        .where(files.c.scan_id == scan_id, actions.c.undone_at.is_(None))
                        ).scalar()


def delete_scans(engine, scan_ids: list[int],
                 progress=None) -> tuple[list[int], dict[int, str]]:
    """Delete scans from the database: their files, groups, similar pairs and the log of
    files already restored. Photos, the quarantine folder and CLIP vectors (shared by sha256)
    are never touched. A scan with files still in quarantine is refused: Restore needs it.
    progress(position, count, scan_id, step) is called before each step (for the UI).
    Returns (deleted ids, {refused id: reason})."""
    deleted, refused = [], {}

    def step(name: str) -> None:
        if progress:
            progress(position, len(scan_ids), scan_id, name)

    for position, scan_id in enumerate(scan_ids, start=1):
        step("checking")
        with engine.begin() as conn:  # one transaction per scan
            if conn.execute(select(scans.c.id).where(scans.c.id == scan_id)).first() is None:
                refused[scan_id] = "no such scan"
                continue
            waiting = open_quarantine_count(conn, scan_id)
            if waiting:
                refused[scan_id] = (f"{waiting:,} of its files are in quarantine; restore them "
                                    "or keep this scan")
                continue
            scan_files = select(files.c.id).where(files.c.scan_id == scan_id)
            scan_groups = select(groups.c.id).where(groups.c.scan_id == scan_id)
            step("removing similar pairs")
            conn.execute(delete(similar_pairs).where(similar_pairs.c.scan_id == scan_id))
            step("removing groups")
            conn.execute(delete(group_members).where(group_members.c.group_id.in_(scan_groups)))
            conn.execute(delete(groups).where(groups.c.scan_id == scan_id))
            step("removing files")
            conn.execute(delete(actions).where(actions.c.file_id.in_(scan_files)))
            conn.execute(delete(files).where(files.c.scan_id == scan_id))
            conn.execute(delete(scans).where(scans.c.id == scan_id))
            step("saving")
        deleted.append(scan_id)
    for path in (config.LABELS_FILE, config.SEARCH_CHECKS_FILE):
        forget_scans(path, deleted)
    forget_scans(config.UI_STATE_FILE, deleted, under="selected")
    return deleted, refused


def forget_scans(path, scan_ids: list[int], under: str | None = None) -> None:
    """Drop deleted scans' entries from a per-scan JSON file (labels, search checks, UI state).
    A missing or unreadable file is left as it is."""
    if not scan_ids:
        return
    try:
        saved = json.loads(path.read_text(encoding="utf-8"))
        per_scan = saved.get(under, {}) if under else saved
        for scan_id in scan_ids:
            per_scan.pop(str(scan_id), None)
        path.write_text(json.dumps(saved, indent=1), encoding="utf-8")
    except (OSError, ValueError, AttributeError):
        pass
