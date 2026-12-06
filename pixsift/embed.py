"""Stage 4: CLIP vectors for a saved scan, one per sha256 (R8, R9). Read-only on the photos.

Each file is read from disk once. From those bytes: the SHA-256 (if the scan left it empty,
i.e. a unique-size file), then a small decode for CLIP. Reader threads fill a short queue;
the main thread sends batches to the GPU. Every config.CLIP_COMMIT_EVERY images are saved,
so Stop or a crash loses little, and the next run skips what is already done.
"""
import hashlib
import threading
import time
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from itertools import islice

from sqlalchemy import select

from pixsift import config
from pixsift.db import embeddings, files, scans
from pixsift.imagefacts import decode_small
from pixsift.progress import ScanTracker
from pixsift.store import save_embed_batch, save_embed_times


def plan_embed(rows, have: set[str]) -> list:
    """Files still to read: one per known sha256 without a vector, plus every file with no
    sha256 yet (its hash is only known after reading it)."""
    todo, seen = [], set()
    for r in rows:
        if r.sha256:
            if r.sha256 in have or r.sha256 in seen:
                continue
            seen.add(r.sha256)
        todo.append(r)
    return todo


def clip_progress(rows, have: set[str]) -> tuple[int, int]:
    """(done, total) images CLIP needs for a scan: done = unique sha256 that already have a
    vector, total = done + what plan_embed would still read. Shows whether a run resumes."""
    done = len({r.sha256 for r in rows if r.sha256 and r.sha256 in have})
    return done, done + len(plan_embed(rows, have))


def _scan_rows(engine, scan_id: int) -> tuple[list, set[str]]:
    """The scan's readable files and the sha256 values that already have a vector."""
    with engine.connect() as conn:
        rows = conn.execute(select(files.c.id, files.c.path, files.c.sha256).where(
            files.c.scan_id == scan_id, files.c.status == "ok")).all()
        have = set(conn.execute(select(embeddings.c.sha256).where(
            embeddings.c.model == config.CLIP_MODEL_NAME)).scalars())
    return rows, have


def embed_status(engine, scan_id: int) -> tuple[int, int]:
    """(done, total) for the Scan page: nothing done, part done (resume) or all done."""
    return clip_progress(*_scan_rows(engine, scan_id))


def _read_one(row, preprocess, have: set[str]):
    """(row, sha256, tensor or None, error or None). Runs on a reader thread."""
    try:
        with open(row.path, "rb") as fh:
            data = fh.read()
    except OSError as exc:
        return row, row.sha256, None, f"CLIP read failed: {exc}"
    sha = row.sha256 or hashlib.sha256(data).hexdigest()
    if sha in have:  # an exact copy of an image already done: no decode needed
        return row, sha, None, None
    try:
        return row, sha, preprocess(decode_small(data, config.CLIP_DECODE_PX)), None
    except Exception as exc:  # any decoder error: listed as unreadable, never skipped silently
        return row, sha, None, f"CLIP decode failed: {exc}"


def _read_all(todo: list, read, workers: int):
    """Yield read results as they finish, with at most workers * 4 files in flight, so
    memory stays small and the GPU always has the next batch waiting."""
    rows = iter(todo)
    with ThreadPoolExecutor(max_workers=workers) as pool:
        pending = {pool.submit(read, r) for r in islice(rows, workers * 4)}
        try:
            while pending:
                done, pending = wait(pending, return_when=FIRST_COMPLETED)
                for fut in done:
                    nxt = next(rows, None)
                    if nxt is not None:
                        pending.add(pool.submit(read, nxt))
                    yield fut.result()
        finally:  # Stop: files not started yet are dropped
            for fut in pending:
                fut.cancel()


class _Batch:
    """Results waiting for the GPU and for the next database save."""

    def __init__(self):
        self.tensors, self.shas = [], []
        self.vectors, self.hashes, self.errors = [], [], []
        self.gpu_seconds = 0.0
        self.embedded = 0

    def run_gpu(self, image_vectors) -> None:
        if not self.tensors:
            return
        t = time.perf_counter()
        self.vectors += zip(self.shas, image_vectors(self.tensors), strict=True)
        self.gpu_seconds += time.perf_counter() - t
        self.embedded += len(self.tensors)
        self.tensors, self.shas = [], []

    def save(self, engine) -> None:
        save_embed_batch(engine, self.vectors, self.hashes, self.errors)
        self.vectors, self.hashes, self.errors = [], [], []


def run_embed(engine, scan_id: int, tracker: ScanTracker | None = None,
              progress=None) -> dict:
    """Make the missing CLIP vectors for a scan, then rebuild its similar groups.

    Returns the timings. A stopped run saves what it has, skips the similar groups and
    returns {"stopped": True, ...}; the next run picks up where it left off.
    """
    from pixsift.clip import image_vectors, load_model
    from pixsift.similar import find_similar_groups

    t0 = time.perf_counter()
    _, preprocess, _, _ = load_model()
    rows, have = _scan_rows(engine, scan_id)
    todo = plan_embed(rows, have)
    if tracker:
        tracker.resumed_from = clip_progress(rows, have)[0]
        tracker.plan("embed", [r.path for r in todo])

    batch, read_wait, since_save, stopped = _Batch(), 0.0, 0, False
    results = _read_all(todo, lambda r: _read_one(r, preprocess, have), config.WORKERS)
    for done in range(1, len(todo) + 1):
        t = time.perf_counter()
        row, sha, tensor, error = next(results)
        read_wait += time.perf_counter() - t
        if error:
            batch.errors.append((row.id, error))
        elif not row.sha256:
            batch.hashes.append((row.id, sha))
        if tensor is not None and sha not in have:
            have.add(sha)  # set from this thread only; readers just look it up
            batch.tensors.append(tensor)
            batch.shas.append(sha)
        if len(batch.tensors) >= config.CLIP_BATCH_SIZE:
            batch.run_gpu(image_vectors)
        since_save += 1
        if since_save >= config.CLIP_COMMIT_EVERY:
            batch.run_gpu(image_vectors)
            batch.save(engine)
            since_save = 0
        if tracker:
            tracker.done_one("embed", row.path)
        if progress and (done % 50 == 0 or done == len(todo)):
            progress("embed", done, len(todo))
        if tracker and tracker.stop_requested:
            stopped = True
            break
    results.close()  # on Stop: drop files not started yet (running reads finish)
    batch.run_gpu(image_vectors)
    batch.save(engine)

    times = {"seconds_embed": time.perf_counter() - t0, "seconds_embed_read": read_wait,
             "seconds_embed_gpu": batch.gpu_seconds, "images_embedded": batch.embedded}
    if batch.embedded:  # keep the last real measurement when nothing new was embedded
        save_embed_times(engine, scan_id, times)
    if stopped:
        return {**times, "stopped": True, "similar_groups": None}
    if tracker:
        tracker.set_phase("similar")
    return {**times, "stopped": False, "similar_groups": find_similar_groups(engine, scan_id)}


def start_background_embed(scan_id: int, engine) -> ScanTracker:
    """Run CLIP for a saved scan on a background thread (for the UI)."""
    with engine.connect() as conn:
        root = conn.execute(select(scans.c.root).where(scans.c.id == scan_id)).scalar_one()
    tracker = ScanTracker(root, phase="embed", steps={"embed": True})
    tracker.result = None

    def work():
        try:
            tracker.result = run_embed(engine, scan_id, tracker=tracker)
            tracker.finish("stopped" if tracker.result["stopped"] else "done", scan_id=scan_id)
        except Exception as exc:  # shown in the UI, never swallowed
            tracker.finish("failed", error=f"{type(exc).__name__}: {exc}")

    threading.Thread(target=work, name="pixsift-embed", daemon=True).start()
    return tracker
