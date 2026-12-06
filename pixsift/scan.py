"""Stage 1: inventory, size pre-filter, SHA-256, image facts, exact-duplicate groups.
Stage 3: pHash for every readable image, near-duplicate groups.
Stage 5: files unchanged since an earlier scan (same path, size, modified date) take their
values from that scan instead of being read again.

The scan is read-only: it opens files for reading and never changes the photos folder.
"""
import os
import threading
import time
from collections import defaultdict
from collections.abc import Callable, Iterable
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from datetime import datetime

from pixsift import config
from pixsift.db import init_db
from pixsift.imagefacts import image_phash, is_image, read_image_facts, sha256_file
from pixsift.keeper import pick_keeper
from pixsift.near import from_bits, join_pairs, near_pairs
from pixsift.progress import ScanStopped, ScanTracker
from pixsift.store import earlier_rows, save_scan

Progress = Callable[[str, int, int], None]  # (phase, done, total)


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


def in_quarantine(path: str) -> bool:
    """True if path is a quarantine folder or inside one. Scanning there would offer the
    quarantined copies as duplicates and nest a quarantine folder inside the quarantine."""
    parts = os.path.normcase(os.path.abspath(path)).split(os.sep)
    return os.path.normcase(config.QUARANTINE_DIR_NAME) in parts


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


def reuse_earlier(items: Iterable[FileInfo], earlier: dict) -> int:
    """Copy sha256, facts and pHash from an earlier scan's row into every file whose size and
    modified date are unchanged; mark it extra["reused"]. Returns how many files were reused.
    A value the earlier scan did not have (e.g. pHash with Near off) stays empty and is read."""
    reused = 0
    for f in items:
        row = earlier.get(f.path)
        if (f.status != "ok" or row is None or row.size_bytes != f.size_bytes
                or row.modified_at != f.modified_at):
            continue
        f.sha256, f.width, f.height, f.taken_at = row.sha256, row.width, row.height, row.taken_at
        f.phash = from_bits(row.phash) if row.phash is not None else None
        f.extra["reused"] = True
        reused += 1
    return reused


def same_size_candidates(items: Iterable[FileInfo]) -> list[FileInfo]:
    """Files that share their size with at least one other file. Only these can be exact copies."""
    by_size: dict[int, list[FileInfo]] = defaultdict(list)
    for item in items:
        if item.status == "ok" and item.size_bytes > 0:
            by_size[item.size_bytes].append(item)
    return [f for bucket in by_size.values() if len(bucket) > 1 for f in bucket]


def exact_groups(items: Iterable[FileInfo]) -> list[list[FileInfo]]:
    """Group hashed files by SHA-256; only groups with 2+ copies are returned."""
    by_hash: dict[str, list[FileInfo]] = defaultdict(list)
    for item in items:
        if item.sha256:
            by_hash[item.sha256].append(item)
    return [sorted(g, key=lambda f: f.path) for g in by_hash.values() if len(g) > 1]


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


def _hash_step(items: list[FileInfo], progress: Progress | None,
               tracker: ScanTracker | None) -> list[FileInfo]:
    """SHA-256 for files that share a size (only these can be exact copies). Returns them."""
    candidates = same_size_candidates(items)
    _run_parallel(_hash_one, [f for f in candidates if not f.sha256], "hash", progress, tracker)
    return candidates


def _facts_step(items: list[FileInfo], progress: Progress | None,
                tracker: ScanTracker | None) -> None:
    # Facts for every readable file: the keeper rule (Stage 2) and Stage 3 both need them.
    todo = [f for f in items if f.status == "ok" and not f.extra.get("reused")]
    _run_parallel(_facts_one, todo, "facts", progress, tracker)


def _phash_step(items: list[FileInfo], progress: Progress | None,
                tracker: ScanTracker | None) -> None:
    # pHash for every readable file (Stage 3): near duplicates need the full pixels.
    todo = [f for f in items if f.status == "ok" and f.phash is None]
    _run_parallel(_phash_one, todo, "phash", progress, tracker)


def run_scan(root: str, progress: Progress | None = None, engine=None,
             tracker: ScanTracker | None = None, exact: bool = True, near: bool = True,
             reuse: bool = True) -> int:
    """Scan root, save everything to the database, return the new scan id.

    With a tracker, the scan reports per-folder progress and stops (ScanStopped) as soon as
    tracker.stop() is called. A stopped scan writes nothing to the database.
    exact / near switch the SHA-256 and pHash checks on or off. Both off is allowed: the scan
    then only lists files and reads their size and date (used before a CLIP-only run).
    A switched-off step is skipped and stores no seconds (None), so the report shows "off".
    reuse=True takes values from earlier scans for unchanged files (False = full re-scan).
    """
    root = os.path.abspath(root)
    if not os.path.isdir(root):
        raise NotADirectoryError(root)
    if in_quarantine(root):
        raise ValueError(f"{root} is a quarantine folder; scan the folder that holds it")
    engine = engine or init_db()
    started = datetime.now()

    t0 = time.perf_counter()
    if progress:
        progress("inventory", 0, 0)
    items = walk_images(root, tracker)
    t1 = time.perf_counter()

    reused = 0
    if reuse:
        if tracker:
            tracker.check_stop()
            tracker.set_phase("reuse")
        if progress:
            progress("reuse", 0, 0)
        reused = reuse_earlier(items, earlier_rows(engine, root))
        if tracker:
            tracker.reused = reused
    t1r = time.perf_counter()

    candidates = _hash_step(items, progress, tracker) if exact else []
    t2 = time.perf_counter()
    _facts_step(items, progress, tracker)
    t3 = time.perf_counter()
    if near:
        _phash_step(items, progress, tracker)
    t4 = time.perf_counter()

    # With Exact off, sha256 values reused from earlier scans (kept for CLIP) make no groups.
    dupes = exact_groups(f for f in items if f.status == "ok") if exact else []
    similar = near_groups(items, dupes, config.NEAR_MAX_DISTANCE) if near else []

    if tracker:
        tracker.check_stop()  # last chance to stop: after this the save runs to the end
        tracker.set_phase("save")
    scan_row = {
        "root": root, "started_at": started, "finished_at": datetime.now(),
        "files_seen": len(items), "bytes_seen": sum(f.size_bytes for f in items),
        "files_hashed": len(candidates),
        "files_reused": reused if reuse else None,
        "seconds_reuse": t1r - t1 if reuse else None,
        "seconds_inventory": t1 - t0, "seconds_hash": t2 - t1r if exact else None,
        "seconds_facts": t3 - t2, "seconds_phash": t4 - t3 if near else None,
    }
    return save_scan(engine, scan_row, items, {"exact": dupes, "near": similar})


def start_background_scan(root: str, engine, exact: bool = True, near: bool = True,
                          reuse: bool = True) -> ScanTracker:
    """Run a scan on a background thread (for the UI). Watch or stop it through the tracker."""
    tracker = ScanTracker(root, steps={"hash": exact, "phash": near})

    def work():
        try:
            tracker.finish("done", scan_id=run_scan(root, engine=engine, tracker=tracker,
                                                    exact=exact, near=near, reuse=reuse))
        except ScanStopped:
            tracker.finish("stopped")
        except Exception as exc:  # shown in the UI, never swallowed
            tracker.finish("failed", error=f"{type(exc).__name__}: {exc}")

    threading.Thread(target=work, name="pixsift-scan", daemon=True).start()
    return tracker
