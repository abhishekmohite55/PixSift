"""End-to-end on a small fixture folder: scan -> groups -> quarantine -> restore, no loss."""
import hashlib
import os
import shutil

import pytest
from PIL import Image
from sqlalchemy import select

from pixsift.db import files, group_members
from pixsift.quarantine import QuarantineError, quarantine_group, restore
from pixsift.report import scan_report
from pixsift.scan import run_scan


def digest(path):
    return hashlib.sha256(open(path, "rb").read()).hexdigest()


@pytest.fixture
def photos(tmp_path):
    root = tmp_path / "Photos"
    (root / "2019" / "trip").mkdir(parents=True)
    (root / "backup").mkdir()
    Image.new("RGB", (64, 48), "red").save(root / "2019" / "trip" / "red.jpg")
    shutil.copy(root / "2019" / "trip" / "red.jpg", root / "backup" / "red.jpg")
    shutil.copy(root / "2019" / "trip" / "red.jpg", root / "red copy.jpg")
    Image.new("RGB", (64, 48), "blue").save(root / "blue.png")
    (root / "notes.txt").write_text("not an image")
    (root / "broken.jpg").write_bytes(b"not really a jpeg")
    return root


def test_scan_finds_exact_groups(engine, photos):
    scan_id = run_scan(str(photos), engine=engine)
    r = scan_report(engine, scan_id)
    assert r["images"] == 5
    assert r["exact_groups"] == 1
    assert r["unreadable"] == 1  # broken.jpg is listed, not skipped
    with engine.connect() as conn:
        red = conn.execute(select(files).where(files.c.path.like("%red.jpg"))).first()
    assert (red.width, red.height) == (64, 48)


def test_quarantine_and_restore_round_trip(engine, photos):
    before = {p: digest(p) for p in map(str, photos.rglob("*")) if os.path.isfile(p)}
    scan_id = run_scan(str(photos), engine=engine)
    with engine.connect() as conn:
        members = conn.execute(select(group_members)).all()
    keeper = next(m.file_id for m in members if m.is_keeper)
    others = [m.file_id for m in members if not m.is_keeper]

    with pytest.raises(QuarantineError):
        quarantine_group(engine, members[0].group_id, keeper, [keeper])

    action_ids = quarantine_group(engine, members[0].group_id, keeper, others)
    assert len(action_ids) == 2
    qdir = photos / "_pixsift_quarantine"
    assert (qdir / "manifest.jsonl").read_text().count('"quarantine"') == 2
    assert len(list(qdir.rglob("*.jpg"))) == 2
    assert scan_report(engine, scan_id)["quarantined"] == 2

    # a re-scan must not see quarantined files
    assert scan_report(engine, run_scan(str(photos), engine=engine))["exact_groups"] == 0

    for a in action_ids:
        restore(engine, a)
    after = {p: digest(p) for p in map(str, photos.rglob("*"))
             if os.path.isfile(p) and "_pixsift_quarantine" not in p}
    assert after == before


def test_refuses_when_file_changed_since_scan(engine, photos):
    run_scan(str(photos), engine=engine)
    with engine.connect() as conn:
        members = conn.execute(select(group_members, files.c.path).join(files)).all()
    keeper = next(m for m in members if m.is_keeper)
    other = next(m for m in members if not m.is_keeper)
    with open(other.path, "ab") as fh:
        fh.write(b"edited")
    with pytest.raises(QuarantineError):
        quarantine_group(engine, keeper.group_id, keeper.file_id, [other.file_id])
    assert os.path.exists(other.path)


def test_restore_never_overwrites(engine, photos):
    run_scan(str(photos), engine=engine)
    with engine.connect() as conn:
        members = conn.execute(select(group_members, files.c.path).join(files)).all()
    keeper = next(m for m in members if m.is_keeper)
    other = next(m for m in members if not m.is_keeper)
    [action] = quarantine_group(engine, keeper.group_id, keeper.file_id, [other.file_id])
    with open(other.path, "wb") as fh:
        fh.write(b"new file in the old place")
    with pytest.raises(QuarantineError):
        restore(engine, action)
    assert open(other.path, "rb").read() == b"new file in the old place"
