import os

import pytest

from pixsift.progress import (
    FolderCount,
    ScanStopped,
    ScanTracker,
    folder_status,
    fraction,
    relative_inside,
)
from pixsift.scan import run_scan, walk_images


def test_relative_inside(tmp_path):
    root = str(tmp_path)
    assert relative_inside(root, root) == ""
    assert relative_inside(root, os.path.join(root, "a", "b")) == os.path.join("a", "b")
    assert relative_inside(os.path.join(root, "a"), os.path.join(root, "ab")) is None


def test_fraction():
    assert fraction(1, 4) == 0.25
    assert fraction(0, 0) == 0.0
    assert fraction(5, 4) == 1.0


def test_folder_status():
    count = FolderCount(images=2, hash_total=2, hash_done=1, facts_total=2)
    assert folder_status("running", "inventory", count, True) == "Listing"
    assert folder_status("running", "hash", count, False) == "Hashing"
    assert folder_status("running", "facts", count, False) == "Queued"
    assert folder_status("stopped", "hash", count, False) == "Stopped"
    assert folder_status("done", "save", count, False) == "Done"


def test_cards_add_up_sub_folders(tmp_path):
    root = str(tmp_path)
    tracker = ScanTracker(root)
    for rel in ["x.jpg", os.path.join("a", "1.jpg"), os.path.join("a", "deep", "2.jpg"),
                os.path.join("b", "3.jpg")]:
        tracker.found(os.path.join(root, rel))
    own, cards = tracker.cards()
    assert own.count.images == 1
    by_name = {c.name: c for c in cards}
    assert by_name["a"].count.images == 2 and by_name["a"].has_children
    assert by_name["b"].count.images == 1 and not by_name["b"].has_children
    assert tracker.totals().images == 4


def test_plan_and_done_count_per_folder(tmp_path):
    tracker = ScanTracker(str(tmp_path))
    path = os.path.join(str(tmp_path), "a", "1.jpg")
    tracker.plan("hash", [path])
    tracker.done_one("hash", path)
    _, cards = tracker.cards()
    assert (cards[0].count.hash_total, cards[0].count.hash_done) == (1, 1)


def test_stopped_scan_raises_and_touches_no_database(tmp_path):
    (tmp_path / "a.jpg").write_bytes(b"x")
    tracker = ScanTracker(str(tmp_path))
    tracker.stop()
    with pytest.raises(ScanStopped):
        walk_images(str(tmp_path), tracker)
    with pytest.raises(ScanStopped):
        run_scan(str(tmp_path), engine=object(), tracker=tracker)  # engine is never used


def test_relative_inside_keeps_original_case(tmp_path):
    assert relative_inside(str(tmp_path), os.path.join(str(tmp_path), "My Photos")) == "My Photos"
