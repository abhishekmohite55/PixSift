"""R11 report: images, groups, GB reclaimable, time per stage."""
from sqlalchemy import func, select, text

from pixsift.db import files, groups, scans

GB = 1024 ** 3


def scan_report(engine, scan_id: int) -> dict:
    with engine.connect() as conn:
        s = conn.execute(select(scans).where(scans.c.id == scan_id)).one()
        n_groups, reclaim = conn.execute(
            select(func.count(), func.coalesce(func.sum(groups.c.reclaimable_bytes), 0))
            .where(groups.c.scan_id == scan_id)
        ).one()
        status_counts = dict(conn.execute(
            select(files.c.status, func.count()).where(files.c.scan_id == scan_id)
            .group_by(files.c.status)
        ).all())
    seen = s.files_seen or 0
    return {
        "scan_id": s.id,
        "root": s.root,
        "finished_at": s.finished_at,
        "images": seen,
        "gb_scanned": round((s.bytes_seen or 0) / GB, 3),
        "exact_groups": n_groups,
        "gb_reclaimable": round(reclaim / GB, 3),
        "files_hashed": s.files_hashed,
        "share_skipped_by_size_filter": round(1 - (s.files_hashed or 0) / seen, 3) if seen else 0,
        "unreadable": status_counts.get("unreadable", 0),
        "quarantined": status_counts.get("quarantined", 0),
        "seconds": {
            "inventory": round(s.seconds_inventory or 0, 1),
            "hash": round(s.seconds_hash or 0, 1),
            "image_facts": round(s.seconds_facts or 0, 1),
        },
    }


def latest_scan_id(engine) -> int | None:
    with engine.connect() as conn:
        return conn.execute(select(func.max(scans.c.id))).scalar()


def format_report(r: dict) -> str:
    sec = r["seconds"]
    return "\n".join([
        f"Scan #{r['scan_id']}: {r['root']}",
        f"Images: {r['images']:,}  ({r['gb_scanned']} GB)",
        f"Exact duplicate groups: {r['exact_groups']:,}",
        f"Reclaimable: {r['gb_reclaimable']} GB",
        f"Hashed: {r['files_hashed']:,}  (skipped by size filter: "
        f"{r['share_skipped_by_size_filter']:.1%})",
        f"Unreadable: {r['unreadable']:,}   Quarantined: {r['quarantined']:,}",
        f"Time: inventory {sec['inventory']}s, hash {sec['hash']}s, "
        f"image facts {sec['image_facts']}s",
    ])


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
