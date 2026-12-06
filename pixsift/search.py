"""Stage 4: text search over a scan's photos (R9), and the owner's 20-query check."""
import json

from sqlalchemy import select

from pixsift import config
from pixsift.db import embeddings, files


def search(engine, scan_id: int, text: str, limit: int) -> list:
    """The scan's photos closest to the text, best first, one per sha256 (row.score = cosine)."""
    from pixsift.clip import text_vector

    distance = embeddings.c.embedding.cosine_distance(text_vector(text))
    with engine.connect() as conn:
        rows = conn.execute(
            select(files, (1 - distance).label("score"))
            .join(embeddings, embeddings.c.sha256 == files.c.sha256)
            .where(files.c.scan_id == scan_id, files.c.status == "ok",
                   embeddings.c.model == config.CLIP_MODEL_NAME)
            .order_by(distance).limit(limit * 3)).all()  # extra rows: exact copies are dropped
    seen, hits = set(), []
    for r in rows:
        if r.sha256 not in seen:
            seen.add(r.sha256)
            hits.append(r)
    return hits[:limit]


def load_checks(scan_id: int) -> dict[str, bool]:
    """Owner's answers for a scan: {query: right photo in the top N?}."""
    try:
        saved = json.loads(config.SEARCH_CHECKS_FILE.read_text(encoding="utf-8"))
        return saved.get(str(scan_id), {})
    except (OSError, ValueError, AttributeError):
        return {}


def save_check(scan_id: int, query: str, good: bool) -> None:
    try:
        saved = json.loads(config.SEARCH_CHECKS_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        saved = {}
    saved.setdefault(str(scan_id), {})[query.strip()] = good
    config.SEARCH_CHECKS_FILE.write_text(json.dumps(saved, indent=1), encoding="utf-8")
