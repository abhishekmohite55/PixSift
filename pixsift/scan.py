"""Stage 1: inventory, size pre-filter, SHA-256, image facts, exact-duplicate groups.
Stage 3: pHash for every readable image, near-duplicate groups.

The scan is read-only: it opens files for reading and never changes the photos folder.
"""
import hashlib
import os
import threading
import time
from collections import defaultdict
from collections.abc import Callable, Iterable
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from datetime import datetime

import imagehash
from PIL import Image
from sqlalchemy import insert

from pixsift import config
from pixsift.db import files, group_members, groups, init_db, scans
from pixsift.keeper import pick_keeper
from pixsift.near import join_pairs, near_pairs, to_bits
from pixsift.progress import ScanStopped, ScanTracker

try:  # HEIC support (iPhone photos)
    from pillow_heif import register_heif_opener

    register_heif_opener()
except ImportError:  # pragma: no cover
    pass

Progress = Callable[[str, int, int], None]  # (phase, done, total)

EXIF_DATETIME_ORIGINAL = 36867
EXIF_DATETIME = 306
EXIF_IFD = 0x8769


@dataclass
class FileInfo:
    path: str
    size_bytes: int
    modified_at: datetime
    sha256: str | None = None
    width: int | None = None
    height: int | None = None
    taken_at: datetime | None = None
    phash: int | None = None
    status: str = "ok"
    error: str | None = None
    extra: dict = field(default_factory=dict)


def is_image(name: str) -> bool:
    return os.path.splitext(name)[1].lower() in config.IMAGE_EXTENSIONS


def walk_images(root: str, tracker: ScanTracker | None = None) -> list[FileInfo]:
    """List every image under root (sub-folders too), skipping the quarantine folder."""
    found: list[FileInfo] = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d != config.QUARANTINE_DIR_NAME]
        if tracker:
            tracker.check_stop()
            tracker.enter_folder(dirpath)
        for name in filenames:
            if not is_image(name):
                continue
            path = os.path.join(dirpath, name)
            try:
                st = os.stat(path)
            except OSError as exc:
                found.append(FileInfo(path, 0, datetime.fromtimestamp(0), status="unreadable",
                                      error=str(exc)))
                continue
            found.append(FileInfo(path, st.st_size, datetime.fromtimestamp(st.st_mtime)))
            if tracker:
                tracker.found(path)
    return found


def same_size_candidates(items: Iterable[FileInfo]) -> list[FileInfo]:
    """Files that share their size with at least one other file. Only these can be exact copies."""
    by_size: dict[int, list[FileInfo]] = defaultdict(list)
    for item in items:
        if item.status == "ok" and item.size_bytes > 0:
            by_size[item.size_bytes].append(item)
    return [f for bucket in by_size.values() if len(bucket) > 1 for f in bucket]


def sha256_file(path: str) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        while chunk := fh.read(config.HASH_CHUNK_BYTES):
            digest.update(chunk)
    return digest.hexdigest()


def exact_groups(items: Iterable[FileInfo]) -> list[list[FileInfo]]:
    """Group hashed files by SHA-256; only groups with 2+ copies are returned."""
    by_hash: dict[str, list[FileInfo]] = defaultdict(list)
    for item in items:
        if item.sha256:
            by_hash[item.sha256].append(item)
    return [sorted(g, key=lambda f: f.path) for g in by_hash.values() if len(g) > 1]


def parse_exif_date(value) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.strptime(str(value).strip("\x00 ")[:19], "%Y:%m:%d %H:%M:%S")
    except ValueError:
        return None


def read_image_facts(path: str) -> tuple[int, int, datetime | None]:
    """Width, height and EXIF date. Reads the header only, not the full pixels."""
    with Image.open(path) as img:
        width, height = img.size
        exif = img.getexif()
        taken = parse_exif_date(exif.get_ifd(EXIF_IFD).get(EXIF_DATETIME_ORIGINAL))
        return width, height, taken or parse_exif_date(exif.get(EXIF_DATETIME))


def image_phash(path: str) -> int:
    """64-bit pHash as an int. JPEGs are decoded small first (draft), which is much faster."""
    with Image.open(path) as img:
        img.draft("RGB", (config.PHASH_DECODE_PX, config.PHASH_DECODE_PX))
        return int(str(imagehash.phash(img)), 16)


def near_groups(items: list[FileInfo], exact: list[list[FileInfo]],
                max_distance: int) -> list[list[FileInfo]]:
    """Near-duplicate groups by pHash. Files in an exact group take part only through that
    group's keeper, so a file is in at most one group and exact copies are not counted twice."""
    in_exact = {id(f) for g in exact for f in g}
    reps = [pick_keeper(g) for g in exact]
    reps += [f for f in items if f.status == "ok" and id(f) not in in_exact]
    hashes = {i: f.phash for i, f in enumerate(reps) if f.phash is not None}
    pairs = near_pairs(hashes, max_distance)
    return [sorted((reps[i] for i in g), key=lambda f: f.path) for g in join_pairs(pairs)]


def _phash_one(item: FileInfo) -> None:
    try:
        item.phash = image_phash(item.path)
    except Exception as exc:  # any decoder error: list it, never skip silently
        item.status, item.error = "unreadable", f"pHash failed: {exc}"


def _hash_one(item: FileInfo) -> None:
    try:
        item.sha256 = sha256_file(item.path)
    except OSError as exc:
        item.status, item.error = "unreadable", f"hash failed: {exc}"


def _facts_one(item: FileInfo) -> None:
    try:
        item.width, item.height, item.taken_at = read_image_facts(item.path)
    except Exception as exc:  # any decoder error: list it, never skip silently
        item.status, item.error = "unreadable", f"not a readable image: {exc}"


def _run_parallel(fn, items: list[FileInfo], phase: str, progress: Progress | None,
                  tracker: ScanTracker | None = None) -> None:
    total = len(items)
    if tracker:
        tracker.check_stop()
        tracker.plan(phase, [item.path for item in items])
    with ThreadPoolExecutor(max_workers=config.WORKERS) as pool:
        futures = {pool.submit(fn, item): item for item in items}
        for done, fut in enumerate(as_completed(futures), start=1):
            fut.result()
            if tracker:
                tracker.done_one(phase, futures[fut].path)
                if tracker.stop_requested:
                    for pending in futures:
                        pending.cancel()  # files not started yet are dropped; running ones finish
                    tracker.check_stop()
            if progress and (done % 50 == 0 or done == total):
                progress(phase, done, total)
    if progress and total == 0:
        progress(phase, 0, 0)


def run_scan(root: str, progress: Progress | None = None, engine=None,
             tracker: ScanTracker | None = None, exact: bool = True, near: bool = True) -> int:
    """Scan root, save everything to the database, return the new scan id.

    With a tracker, the scan reports per-folder progress and stops (ScanStopped) as soon as
    tracker.stop() is called. A stopped scan writes nothing to the database.
    exact / near switch the SHA-256 and pHash checks on or off (at least one must be on).
    A switched-off step is skipped and stores no seconds (None), so the report shows "off".
    """
    if not (exact or near):
        raise ValueError("switch on at least one check: exact or near")
    root = os.path.abspath(root)
    if not os.path.isdir(root):
        raise NotADirectoryError(root)
    engine = engine or init_db()
    started = datetime.now()

    t0 = time.perf_counter()
    if progress:
        progress("inventory", 0, 0)
    items = walk_images(root, tracker)
    t1 = time.perf_counter()

    candidates = same_size_candidates(items) if exact else []
    if exact:
        _run_parallel(_hash_one, candidates, "hash", progress, tracker)
    t2 = time.perf_counter()

    # Facts for every readable file: the keeper rule (Stage 2) and Stage 3 both need them.
    _run_parallel(_facts_one, [f for f in items if f.status == "ok"], "facts", progress, tracker)
    t3 = time.perf_counter()

    # pHash for every readable file (Stage 3): near duplicates need the full pixels.
    if near:
        _run_parallel(_phash_one, [f for f in items if f.status == "ok"], "phash", progress,
                      tracker)
    t4 = time.perf_counter()

    dupes = exact_groups(f for f in items if f.status == "ok")
    similar = near_groups(items, dupes, config.NEAR_MAX_DISTANCE) if near else []

    if tracker:
        tracker.check_stop()  # last chance to stop: after this the save runs to the end
        tracker.set_phase("save")
    scan_row = {
        "root": root, "started_at": started, "finished_at": datetime.now(),
        "files_seen": len(items), "bytes_seen": sum(f.size_bytes for f in items),
        "files_hashed": len(candidates),
        "seconds_inventory": t1 - t0, "seconds_hash": t2 - t1 if exact else None,
        "seconds_facts": t3 - t2, "seconds_phash": t4 - t3 if near else None,
    }
    return save_scan(engine, scan_row, items, {"exact": dupes, "near": similar})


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


def start_background_scan(root: str, engine, exact: bool = True,
                          near: bool = True) -> ScanTracker:
    """Run a scan on a background thread (for the UI). Watch or stop it through the tracker."""
    tracker = ScanTracker(root, steps={"hash": exact, "phash": near})

    def work():
        try:
            tracker.finish("done", scan_id=run_scan(root, engine=engine, tracker=tracker,
                                                    exact=exact, near=near))
        except ScanStopped:
            tracker.finish("stopped")
        except Exception as exc:  # shown in the UI, never swallowed
            tracker.finish("failed", error=f"{type(exc).__name__}: {exc}")

    threading.Thread(target=work, name="pixsift-scan", daemon=True).start()
    return tracker
