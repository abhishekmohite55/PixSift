import os
from datetime import datetime
from types import SimpleNamespace

import pytest

from pixsift.drives import (
    clean_path,
    count_images,
    list_drives,
    md_text,
    parent_folder,
    path_crumbs,
)
from pixsift.keeper import pick_keeper
from pixsift.quarantine import QuarantineError, quarantine_target
from pixsift.scan import FileInfo, exact_groups, is_image, parse_exif_date, same_size_candidates

T = datetime(2020, 1, 1)


def test_is_image():
    assert is_image("a.JPG") and is_image("b.heic") and not is_image("c.mp4")


def test_same_size_candidates_skips_unique_sizes():
    items = [FileInfo("a", 10, T), FileInfo("b", 10, T), FileInfo("c", 11, T),
             FileInfo("d", 0, T), FileInfo("e", 0, T)]
    assert sorted(f.path for f in same_size_candidates(items)) == ["a", "b"]


def test_exact_groups_need_two_copies():
    items = [FileInfo("a", 1, T, sha256="x"), FileInfo("b", 1, T, sha256="x"),
             FileInfo("c", 1, T, sha256="y"), FileInfo("d", 1, T)]
    assert [[f.path for f in g] for g in exact_groups(items)] == [["a", "b"]]


def test_parse_exif_date():
    assert parse_exif_date("2019:07:04 10:11:12") == datetime(2019, 7, 4, 10, 11, 12)
    assert parse_exif_date("0000:00:00 00:00:00") is None
    assert parse_exif_date(None) is None


def f(path, w=None, h=None, size=1, taken=None, mod=T):
    return SimpleNamespace(path=path, width=w, height=h, size_bytes=size, taken_at=taken,
                           modified_at=mod)


def test_keeper_highest_resolution_first():
    assert pick_keeper([f("a", 10, 10, 999), f("b", 20, 20, 1)]).path == "b"


def test_keeper_then_largest_file():
    assert pick_keeper([f("a", 10, 10, 5), f("b", 10, 10, 9)]).path == "b"


def test_keeper_then_oldest_date():
    old, new = datetime(2010, 1, 1), datetime(2020, 1, 1)
    assert pick_keeper([f("a", taken=new), f("b", mod=old)]).path == "b"


def test_keeper_tie_breaks_on_path():
    assert pick_keeper([f("b"), f("a")]).path == "a"


def test_quarantine_target_keeps_sub_folders(tmp_path):
    root = str(tmp_path)
    target = quarantine_target(root, os.path.join(root, "2019", "trip", "x.jpg"))
    assert target == os.path.join(root, "_pixsift_quarantine", "2019", "trip", "x.jpg")


def test_quarantine_target_refuses_outside_root(tmp_path):
    with pytest.raises(QuarantineError):
        quarantine_target(str(tmp_path / "a"), str(tmp_path / "b" / "x.jpg"))


def test_clean_path_strips_quotes_and_spaces():
    assert clean_path('  "' + os.path.join("x", "y") + '"  ') == os.path.join("x", "y")
    assert clean_path("") == ""


def test_parent_folder_stops_at_root():
    root = os.path.abspath(os.sep)
    assert parent_folder(root) == root


def test_list_drives_not_empty():
    assert list_drives()


def test_path_crumbs_start_at_drive(tmp_path):
    crumbs = path_crumbs(str(tmp_path / "a"))
    assert crumbs[-1] == ("a", str(tmp_path / "a"))
    assert os.path.dirname(crumbs[0][1]) == crumbs[0][1]  # first step is the drive root


def test_count_images_only_this_folder(tmp_path):
    (tmp_path / "a.jpg").write_bytes(b"")
    (tmp_path / "b.txt").write_bytes(b"")
    (tmp_path / "sub").mkdir()
    (tmp_path / "sub" / "c.jpg").write_bytes(b"")
    assert count_images(str(tmp_path), {".jpg"}) == 1
    assert count_images(str(tmp_path / "missing"), {".jpg"}) == 0


def test_md_text_escapes_markdown():
    assert md_text("my_pics_2019") == r"my\_pics\_2019"
