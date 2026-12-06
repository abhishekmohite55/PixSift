"""Live scan progress: per-folder counts the UI shows while a scan runs, plus the Stop switch.

The scan thread writes to a ScanTracker; the UI reads it about once a second. A lock keeps the
counts consistent because the hashing and image-facts steps run on several threads.
"""
import os
import threading
import time
from dataclasses import dataclass, field

PHASE_LABELS = {
    "inventory": "Listing files",
    "reuse": "Taking unchanged files from earlier scans",
    "hash": "Hashing same-size files",
    "facts": "Reading image size and date",
    "phash": "Fingerprinting images (pHash)",
    "save": "Saving results to the database",
    "embed": "CLIP: reading photos and making image vectors",
    "similar": "CLIP: finding similar shots",
}


class ScanStopped(Exception):
    """Raised inside the scan when the owner pressed Stop. Nothing is written to the database."""


@dataclass
class FolderCount:
    images: int = 0
    hash_total: int = 0
    hash_done: int = 0
    facts_total: int = 0
    facts_done: int = 0
    phash_total: int = 0
    phash_done: int = 0
    embed_total: int = 0
    embed_done: int = 0

    def add(self, other: "FolderCount") -> None:
        self.images += other.images
        self.hash_total += other.hash_total
        self.hash_done += other.hash_done
        self.facts_total += other.facts_total
        self.facts_done += other.facts_done
        self.phash_total += other.phash_total
        self.phash_done += other.phash_done
        self.embed_total += other.embed_total
        self.embed_done += other.embed_done


@dataclass
class FolderCard:
    """One card in the live view: a folder and everything under it."""
    name: str
    path: str
    count: FolderCount
    status: str
    is_current: bool
    has_children: bool


@dataclass
class ScanTracker:
    root: str
    phase: str = "inventory"
    state: str = "running"  # running / done / stopped / failed
    current_folder: str = ""
    scan_id: int | None = None
    error: str | None = None
    started: float = field(default_factory=time.time)
    finished: float | None = None
    folders: dict[str, FolderCount] = field(default_factory=dict)
    steps: dict[str, bool] = field(default_factory=dict)  # {"hash": on?, "phash": on?}
    reused: int = 0  # scan: files taken from earlier scans
    resumed_from: int = 0  # CLIP: images that already had a vector when the run started
    _stop: threading.Event = field(default_factory=threading.Event, repr=False)
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False)

    def __post_init__(self):
        self.root = os.path.abspath(self.root)
        self.current_folder = self.current_folder or self.root

    # ---- written by the scan
    def stop(self) -> None:
        self._stop.set()

    @property
    def stop_requested(self) -> bool:
        return self._stop.is_set()

    def check_stop(self) -> None:
        if self._stop.is_set():
            raise ScanStopped("Scan stopped by you. Nothing was saved.")

    def enter_folder(self, folder: str) -> None:
        self.current_folder = folder

    def found(self, path: str) -> None:
        folder = os.path.dirname(path)
        with self._lock:
            self.folders.setdefault(folder, FolderCount()).images += 1

    def plan(self, phase: str, paths: list[str]) -> None:
        with self._lock:
            self.phase = phase
            for path in paths:
                count = self.folders.setdefault(os.path.dirname(path), FolderCount())
                setattr(count, f"{phase}_total", getattr(count, f"{phase}_total") + 1)

    def done_one(self, phase: str, path: str) -> None:
        folder = os.path.dirname(path)
        with self._lock:
            count = self.folders.setdefault(folder, FolderCount())
            setattr(count, f"{phase}_done", getattr(count, f"{phase}_done") + 1)
            self.current_folder = folder

    def set_phase(self, phase: str) -> None:
        self.phase = phase

    def finish(self, state: str, scan_id: int | None = None, error: str | None = None) -> None:
        self.state, self.scan_id, self.error = state, scan_id, error
        self.finished = time.time()

    # ---- read by the UI
    @property
    def running(self) -> bool:
        return self.state == "running"

    def elapsed(self) -> float:
        return (self.finished or time.time()) - self.started

    def totals(self) -> FolderCount:
        total = FolderCount()
        with self._lock:
            for count in self.folders.values():
                total.add(count)
        return total

    def cards(self, under: str | None = None) -> tuple[FolderCard | None, list[FolderCard]]:
        """Cards for `under` (default: the scanned folder): its own images, then one card per
        sub-folder that holds images somewhere below it. Each card adds up its whole subtree."""
        under = os.path.abspath(under or self.root)
        own = FolderCount()
        children: dict[str, FolderCount] = {}
        deeper: set[str] = set()
        with self._lock:
            snapshot = list(self.folders.items())
        for folder, count in snapshot:
            rel = relative_inside(under, folder)
            if rel is None:
                continue
            if rel == "":
                own.add(count)
                continue
            parts = rel.split(os.sep)
            children.setdefault(parts[0], FolderCount()).add(count)
            if len(parts) > 1:
                deeper.add(parts[0])
        own_card = None
        if own.images:
            own_card = FolderCard("(files in this folder)", under, own,
                                  self._status(own, under, exact=True),
                                  self.current_folder == under, False)
        cards = [FolderCard(name, os.path.join(under, name), count,
                            self._status(count, os.path.join(under, name)),
                            relative_inside(os.path.join(under, name), self.current_folder)
                            is not None, name in deeper)
                 for name, count in children.items()]
        cards.sort(key=lambda c: (not c.is_current, -c.count.images, c.name.lower()))
        return own_card, cards

    def _status(self, count: FolderCount, path: str, exact: bool = False) -> str:
        if exact:
            here = self.current_folder == path
        else:
            here = relative_inside(path, self.current_folder) is not None
        return folder_status(self.state, self.phase, count, here)


def relative_inside(parent: str, path: str) -> str | None:
    """Path of `path` relative to `parent`: '' if they are the same, None if outside parent."""
    path = os.path.abspath(path)
    parent_key, path_key = os.path.normcase(os.path.abspath(parent)), os.path.normcase(path)
    if path_key == parent_key:
        return ""
    prefix = parent_key if parent_key.endswith(os.sep) else parent_key + os.sep
    if not path_key.startswith(prefix):
        return None
    return path[len(prefix):]  # original case, so folder names show as they are on disk


def folder_status(state: str, phase: str, count: FolderCount, is_current: bool) -> str:
    """One-word status for a folder card."""
    finished = (count.facts_total and count.facts_done >= count.facts_total
                and count.hash_done >= count.hash_total)
    if state == "done":
        return "Done"
    if state in ("stopped", "failed"):
        return "Done" if finished else "Stopped"
    if phase == "inventory":
        return "Listing" if is_current else "Listed"
    if phase == "reuse":
        return "Listed"
    if phase == "hash":
        if count.hash_done < count.hash_total:
            return "Hashing" if count.hash_done else "Queued"
        return "Hashed"
    if phase == "facts":
        if count.facts_done < count.facts_total:
            return "Reading" if count.facts_done else "Queued"
        return "Read"
    if phase == "phash":
        if count.phash_done < count.phash_total:
            return "Fingerprinting" if count.phash_done else "Queued"
        return "Done"
    return "Saving" if phase == "save" else "Done"


def fraction(done: int, total: int) -> float:
    return min(1.0, done / total) if total else 0.0
