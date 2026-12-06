"""Stage 2: move duplicates into _pixsift_quarantine/ and restore them. Never deletes anything.

Order for every move: checks -> manifest line written -> file moved (rename on the same drive)
-> database updated. If anything fails before the move, the file is not touched.
"""
import json
import os
from datetime import datetime

from sqlalchemy import insert, select, update

from pixsift import config
from pixsift.db import actions, files, group_members, groups, scans
from pixsift.imagefacts import sha256_file


class QuarantineError(Exception):
    pass


def quarantine_target(root: str, path: str) -> str:
    """Where a file goes: <root>/_pixsift_quarantine/<same sub-folders>/<name>."""
    try:
        rel = os.path.relpath(path, root)
    except ValueError:  # Windows: different drive
        raise QuarantineError(f"{path} is not inside {root}") from None
    if rel.startswith("..") or os.path.isabs(rel):
        raise QuarantineError(f"{path} is not inside {root}")
    return os.path.join(root, config.QUARANTINE_DIR_NAME, rel)


def write_manifest(root: str, entry: dict) -> None:
    qdir = os.path.join(root, config.QUARANTINE_DIR_NAME)
    os.makedirs(qdir, exist_ok=True)
    with open(os.path.join(qdir, config.MANIFEST_NAME), "a", encoding="utf-8") as fh:
        fh.write(json.dumps(entry, default=str) + "\n")
        fh.flush()
        os.fsync(fh.fileno())


def _move(src: str, dst: str) -> None:
    if os.path.exists(dst):
        raise QuarantineError(f"target already exists, not overwriting: {dst}")
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    os.rename(src, dst)  # same drive: a rename, never a copy + delete


def _file_hash(row) -> str:
    """The file's SHA-256 now. Files hashed in the scan must still match it."""
    current = sha256_file(row.path)
    if row.sha256 and current != row.sha256:
        raise QuarantineError(f"file changed since the scan, re-scan first: {row.path}")
    return current


def _check_unchanged(row) -> None:
    """Near copies are not byte-identical and may have no stored hash: size and modified
    time must still match the scan."""
    st = os.stat(row.path)
    if st.st_size != row.size_bytes or datetime.fromtimestamp(st.st_mtime) != row.modified_at:
        raise QuarantineError(f"file changed since the scan, re-scan first: {row.path}")


def _check_before_move(kind: str, row, keeper_hash: str) -> str:
    """Refuse a file that changed since the scan; in exact groups it must also still match
    the keeper byte for byte. Near and similar copies differ from the keeper, so for them the
    file only has to be unchanged. Returns the file's SHA-256 for the manifest."""
    if kind != "exact":
        _check_unchanged(row)
        return _file_hash(row)
    moved_hash = _file_hash(row)
    if moved_hash != keeper_hash:  # never lose the last copy of an image
        raise QuarantineError(f"not an exact copy of the keeper: {row.path}")
    return moved_hash


def _load_group(engine, group_id: int, keeper_file_id: int, file_ids: list[int]):
    """Scan root, group kind and members by id. Every file named must be in the group."""
    with engine.connect() as conn:
        root, kind = conn.execute(
            select(scans.c.root, groups.c.kind).join(groups, groups.c.scan_id == scans.c.id)
            .where(groups.c.id == group_id)
        ).one()
        members = conn.execute(
            select(files).join(group_members, group_members.c.file_id == files.c.id)
            .where(group_members.c.group_id == group_id)
        ).all()
    by_id = {m.id: m for m in members}
    if keeper_file_id not in by_id or any(fid not in by_id for fid in file_ids):
        raise QuarantineError("file is not in this group")
    return root, kind, by_id


def _check_keeper(keeper) -> str:
    """The keeper must still be on disk; returns its SHA-256 now."""
    if keeper.status != "ok" or not os.path.isfile(keeper.path):
        raise QuarantineError(f"keeper is missing, nothing moved: {keeper.path}")
    return _file_hash(keeper)


def _set_keeper(engine, group_id: int, keeper_file_id: int) -> None:
    with engine.begin() as conn:  # remember the owner's keeper choice
        conn.execute(update(group_members).where(group_members.c.group_id == group_id)
                     .values(is_keeper=group_members.c.file_id == keeper_file_id))


def _move_one(engine, root: str, kind: str, row, keeper_hash: str) -> int:
    """Check one file, write its manifest line, move it, log it. Returns the action id."""
    moved_hash = _check_before_move(kind, row, keeper_hash)
    target = quarantine_target(root, row.path)
    if os.path.exists(target):
        raise QuarantineError(f"target already exists, not overwriting: {target}")
    now = datetime.now()
    write_manifest(root, {"event": "quarantine", "at": now, "file_id": row.id,
                          "from": row.path, "to": target, "sha256": moved_hash})
    _move(row.path, target)
    with engine.begin() as conn:
        action_id = conn.execute(insert(actions).values(
            file_id=row.id, from_path=row.path, to_path=target, done_at=now,
        )).inserted_primary_key[0]
        conn.execute(update(files).where(files.c.id == row.id).values(status="quarantined"))
    return action_id


def quarantine_group(engine, group_id: int, keeper_file_id: int, file_ids: list[int]) -> list[int]:
    """Quarantine file_ids from a group, keeping keeper_file_id. Returns new action ids.

    Exact groups: every moved file must still be byte-identical to the keeper.
    Near groups (Stage 3): copies differ by design, so each moved file must be unchanged
    since the scan instead; the keeper must still exist in both cases."""
    if keeper_file_id in file_ids:
        raise QuarantineError("the keeper cannot be quarantined")
    root, kind, by_id = _load_group(engine, group_id, keeper_file_id, file_ids)
    keeper_hash = _check_keeper(by_id[keeper_file_id])
    _set_keeper(engine, group_id, keeper_file_id)
    return [_move_one(engine, root, kind, by_id[fid], keeper_hash)
            for fid in file_ids if by_id[fid].status != "quarantined"]


def restore(engine, action_id: int) -> None:
    """Move one quarantined file back to where it was."""
    with engine.connect() as conn:
        act = conn.execute(select(actions).where(actions.c.id == action_id)).one()
        root = conn.execute(
            select(scans.c.root).join(files, files.c.scan_id == scans.c.id)
            .where(files.c.id == act.file_id)
        ).scalar_one()
    if act.undone_at is not None:
        return
    if not os.path.isfile(act.to_path):
        raise QuarantineError(f"quarantined file is missing: {act.to_path}")
    if os.path.exists(act.from_path):
        raise QuarantineError(f"something already exists at the original place: {act.from_path}")
    now = datetime.now()
    write_manifest(root, {"event": "restore", "at": now, "file_id": act.file_id,
                          "from": act.to_path, "to": act.from_path})
    _move(act.to_path, act.from_path)
    with engine.begin() as conn:
        conn.execute(update(actions).where(actions.c.id == action_id).values(undone_at=now))
        conn.execute(update(files).where(files.c.id == act.file_id).values(status="ok"))
