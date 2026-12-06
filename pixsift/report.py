"""R11 report: images, groups, GB reclaimable, time per stage."""
from sqlalchemy import func, select, text

from pixsift import config
from pixsift.db import embeddings, files, groups, scans

GB = 1024 ** 3


def seconds(value: float | None) -> float | str:
    """Seconds for a step, or "off" when the step was switched off (no time stored)."""
    return "off" if value is None else round(value, 1)


def scan_report(engine, scan_id: int) -> dict:
    with engine.connect() as conn:
        s = conn.execute(select(scans).where(scans.c.id == scan_id)).one()
        by_kind = {k: (n, b) for k, n, b in conn.execute(
            select(groups.c.kind, func.count(),
                   func.coalesce(func.sum(groups.c.reclaimable_bytes), 0))
            .where(groups.c.scan_id == scan_id).group_by(groups.c.kind)
        ).all()}
        status_counts = dict(conn.execute(
            select(files.c.status, func.count()).where(files.c.scan_id == scan_id)
            .group_by(files.c.status)
        ).all())
        with_vectors = conn.execute(
            select(func.count()).select_from(files)
            .join(embeddings, embeddings.c.sha256 == files.c.sha256)
            .where(files.c.scan_id == scan_id, embeddings.c.model == config.CLIP_MODEL_NAME)
        ).scalar()
    seen = s.files_seen or 0
    skipped = None  # stays None when the exact (SHA-256) check was switched off for this scan
    if s.seconds_hash is not None:
        skipped = round(1 - (s.files_hashed or 0) / seen, 3) if seen else 0
    return {
        "scan_id": s.id,
        "root": s.root,
        "finished_at": s.finished_at,
        "images": seen,
        "gb_scanned": round((s.bytes_seen or 0) / GB, 3),
        "exact_groups": by_kind.get("exact", (0, 0))[0],
        "near_groups": by_kind.get("near", (0, 0))[0],
        "gb_reclaimable_exact": round(by_kind.get("exact", (0, 0))[1] / GB, 3),
        "gb_reclaimable_near": round(by_kind.get("near", (0, 0))[1] / GB, 3),
        "similar_groups": by_kind.get("similar", (0, 0))[0],
        "gb_reclaimable_similar": round(by_kind.get("similar", (0, 0))[1] / GB, 3),
        # Similar shots are different photos, so they are not counted as reclaimable duplicates.
        "gb_reclaimable": round(sum(b for k, (_, b) in by_kind.items() if k != "similar") / GB,
                                3),
        "files_hashed": s.files_hashed,
        "files_reused": s.files_reused,  # None: full scan (or a scan from before Stage 5)
        "share_skipped_by_size_filter": skipped,
        "unreadable": status_counts.get("unreadable", 0),
        "quarantined": status_counts.get("quarantined", 0),
        "images_with_vectors": with_vectors,
        "clip": clip_numbers(s),
        "seconds": {
            "inventory": round(s.seconds_inventory or 0, 1),
            "reuse": seconds(s.seconds_reuse),
            "hash": seconds(s.seconds_hash),
            "image_facts": round(s.seconds_facts or 0, 1),
            "phash": seconds(s.seconds_phash),
            "clip": seconds(s.seconds_embed),
        },
    }


def clip_numbers(s) -> dict | None:
    """CLIP speed of the last run that made new vectors for this scan (None: never run).
    read = time the GPU waited for files (disk + decode), gpu = time inside the model."""
    if not s.images_embedded:
        return None
    return {"images": s.images_embedded,
            "images_per_second": round(s.images_embedded / s.seconds_embed, 1),
            "gpu_images_per_second": round(s.images_embedded / s.seconds_embed_gpu, 1)
            if s.seconds_embed_gpu else None,
            "seconds_waiting_for_files": round(s.seconds_embed_read, 1),
            "seconds_gpu": round(s.seconds_embed_gpu, 1)}


def latest_scan_id(engine) -> int | None:
    with engine.connect() as conn:
        return conn.execute(select(func.max(scans.c.id))).scalar()


def format_report(r: dict) -> str:
    sec = r["seconds"]
    return "\n".join([
        f"Scan #{r['scan_id']}: {r['root']}",
        f"Images: {r['images']:,}  ({r['gb_scanned']} GB)",
        f"Exact duplicate groups: {r['exact_groups']:,}  ({r['gb_reclaimable_exact']} GB)",
        f"Near duplicate groups: {r['near_groups']:,}  ({r['gb_reclaimable_near']} GB)",
        f"Similar shot groups (CLIP): {r['similar_groups']:,}  ({r['gb_reclaimable_similar']} GB)",
        f"Reclaimable (exact + near): {r['gb_reclaimable']} GB",
        f"Hashed: {r['files_hashed']:,}  (skipped by size filter: "
        f"{r['share_skipped_by_size_filter']:.1%})" if r["share_skipped_by_size_filter"] is not None
        else "Exact check (SHA-256): off",
        f"Taken from earlier scans (unchanged): {r['files_reused']:,}"
        if r["files_reused"] is not None else "Full scan (no earlier results reused)",
        f"Unreadable: {r['unreadable']:,}   Quarantined: {r['quarantined']:,}",
        clip_line(r),
        "Time: " + ", ".join(f"{k} {v}" if v == "off" else f"{k} {v}s" for k, v in sec.items()),
    ])


def clip_line(r: dict) -> str:
    c = r["clip"]
    if c is None:
        return f"CLIP: not run (images with vectors: {r['images_with_vectors']:,})"
    return (f"CLIP: {c['images']:,} images at {c['images_per_second']} images/s "
            f"(GPU alone {c['gpu_images_per_second']}/s; waited {c['seconds_waiting_for_files']}"
            f" s for files, {c['seconds_gpu']} s on the GPU)")


def storage_info(engine, scan_id: int | None = None) -> dict:
    """Where the hashes live: backend, server, database, and how many hashes are stored."""
    with engine.connect() as conn:
        version = conn.execute(text("SELECT version()")).scalar() or ""
        hashed_all = conn.execute(
            select(func.count()).where(files.c.sha256.is_not(None))).scalar()
        hashed_scan = None
        if scan_id is not None:
            hashed_scan = conn.execute(select(func.count()).where(
                files.c.sha256.is_not(None), files.c.scan_id == scan_id)).scalar()
    url = engine.url
    return {
        "backend": engine.dialect.name,
        "version": " ".join(version.split()[:2]),  # e.g. "PostgreSQL 17.5"
        "host": f"{url.host}:{url.port}",
        "database": url.database,
        "user": url.username,
        "url": url.render_as_string(hide_password=True),
        "hashes_total": hashed_all,
        "hashes_in_scan": hashed_scan,
        "scan_id": scan_id,
    }
