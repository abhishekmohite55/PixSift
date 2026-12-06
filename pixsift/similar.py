"""Stage 4: similar shots (bursts, same scene) from CLIP vectors (R8).

The score of two photos is the cosine of their CLIP vectors (1.0 = look identical).
After CLIP, every pair scoring at least similar.pair_floor is stored with its score
(only each photo's top_k closest are kept, so one huge cluster cannot explode).
Groups are then built from those pairs at the chosen strictness (similar.min_cosine,
the Review slider): each group has a centre photo and every member matches the centre
directly, so a chain of slightly different shots (A~B, B~C) cannot pull A and C together.
"""
from collections import defaultdict

import numpy as np
from sqlalchemy import delete, insert, select

from pixsift import config
from pixsift.db import embeddings, files, group_members, groups, similar_pairs
from pixsift.keeper import pick_keeper
from pixsift.store import replace_similar_groups


def close_pairs(vectors: np.ndarray, min_cosine: float, top_k: int,
                chunk: int = 1024) -> list[tuple[int, int, float]]:
    """Row pairs (i, j, cosine), i < j, with j among i's top_k closest rows and
    cosine >= min_cosine.

    vectors: one unit-length row per image, so a matrix product gives every cosine.
    Done in chunks of rows to keep memory small (43k photos: about 10 s on the CPU).
    """
    n = len(vectors)
    k = min(top_k, n - 1)
    pairs: dict[tuple[int, int], float] = {}
    for start in range(0, n if k > 0 else 0, chunk):
        sims = vectors[start:start + chunk] @ vectors.T
        rows = np.arange(len(sims))
        sims[rows, start + rows] = -1.0  # a photo is not similar to itself
        best = np.argpartition(-sims, k - 1, axis=1)[:, :k]
        scores = np.take_along_axis(sims, best, 1)
        for r, j in zip(*np.nonzero(scores >= min_cosine), strict=True):
            i, other = start + int(r), int(best[r, j])
            pairs[(min(i, other), max(i, other))] = float(scores[r, j])
    return [(a, b, c) for (a, b), c in sorted(pairs.items())]


def centre_groups(pairs, min_cosine: float) -> list[list]:
    """Groups from scored pairs (a, b, cosine) at a strictness, without chaining.

    The photo with the most matches becomes a centre; it and its matches that are not in a
    group yet form a group. Repeat. Every member matches its centre at >= min_cosine.
    Each group is sorted, with 2+ members, centre first in the sort order of the keys.
    """
    near: dict = defaultdict(set)
    for a, b, c in pairs:
        if c >= min_cosine:
            near[a].add(b)
            near[b].add(a)
    taken: set = set()
    out = []
    for centre in sorted(near, key=lambda k: (-len(near[k]), k)):
        if centre in taken:
            continue
        members = {centre} | (near[centre] - taken)
        if len(members) > 1:
            taken |= members
            out.append(sorted(members))
    return sorted(out)


def lowest_cosine(vectors: list) -> float:
    """Smallest cosine between any two vectors of a group (1.0 for fewer than two)."""
    v = np.asarray(vectors, dtype=np.float32)
    return float((v @ v.T).min()) if len(v) > 1 else 1.0


def representatives(rows, extras: set[int]) -> list:
    """One file per sha256, skipping files that are a non-keeper copy in an exact or near
    group (they take part through their keeper), so a file is counted once."""
    seen: set[str] = set()
    reps = []
    for r in rows:
        if r.id in extras or r.sha256 in seen:
            continue
        seen.add(r.sha256)
        reps.append(r)
    return reps


def find_similar_groups(engine, scan_id: int) -> int:
    """After CLIP: store the scan's scored pairs, then build groups at the current
    strictness. Returns how many groups."""
    with engine.connect() as conn:
        rows = conn.execute(
            select(files.c.id, files.c.sha256, embeddings.c.embedding)
            .join(embeddings, embeddings.c.sha256 == files.c.sha256)
            .where(files.c.scan_id == scan_id, files.c.status == "ok",
                   embeddings.c.model == config.CLIP_MODEL_NAME)
            .order_by(files.c.path)).all()
        extras = set(conn.execute(
            select(group_members.c.file_id).join(groups, groups.c.id == group_members.c.group_id)
            .where(groups.c.scan_id == scan_id, groups.c.kind != "similar",
                   group_members.c.is_keeper.is_(False))).scalars())
    reps = representatives(rows, extras)
    pairs = []
    if len(reps) > 1:
        vectors = np.asarray([r.embedding for r in reps], dtype=np.float32)
        pairs = [{"scan_id": scan_id, "file_a": reps[i].id, "file_b": reps[j].id, "cosine": c}
                 for i, j, c in close_pairs(vectors, config.SIMILAR_PAIR_FLOOR,
                                            config.SIMILAR_TOP_K)]
    with engine.begin() as conn:
        conn.execute(delete(similar_pairs).where(similar_pairs.c.scan_id == scan_id))
        for start in range(0, len(pairs), 5000):
            conn.execute(insert(similar_pairs), pairs[start:start + 5000])
    return regroup(engine, scan_id, config.SIMILAR_MIN_COSINE)


def has_pairs(engine, scan_id: int) -> bool:
    with engine.connect() as conn:
        first = conn.execute(select(similar_pairs.c.file_a)
                             .where(similar_pairs.c.scan_id == scan_id).limit(1)).first()
    return first is not None


def regroup(engine, scan_id: int, min_cosine: float) -> int:
    """Rebuild the scan's Similar groups from its stored pairs (no CLIP). Returns how many."""
    with engine.connect() as conn:
        pairs = conn.execute(select(similar_pairs.c.file_a, similar_pairs.c.file_b,
                                    similar_pairs.c.cosine)
                             .where(similar_pairs.c.scan_id == scan_id)).all()
        by_id = {r.id: r for r in conn.execute(select(files).where(
            files.c.scan_id == scan_id))} if pairs else {}
    found = []
    for member_ids in centre_groups(pairs, min_cosine):
        members = [by_id[i] for i in member_ids]
        found.append((members, pick_keeper(members, kind="similar")))
    replace_similar_groups(engine, scan_id, found)
    return len(found)
