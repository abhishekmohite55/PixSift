"""Stage 3: near duplicates by pHash (R3), and the tools to tune the threshold.

A pHash is a 64-bit fingerprint of how an image looks. Resized, re-compressed or lightly
edited copies get hashes that differ in only a few bits (Hamming distance).
"""
import random
from collections import defaultdict
from collections.abc import Iterable

BITS = 64


def hamming(a: int, b: int) -> int:
    """Number of bits that differ between two 64-bit hashes."""
    return (a ^ b).bit_count()


def to_bits(value: int) -> str:
    """Int hash to the '0101...' text Postgres bit(64) stores."""
    return format(value, "064b")


def from_bits(text: str) -> int:
    return int(text, 2)


def max_distance(hashes: list[int]) -> int:
    """Largest distance between any two hashes of a group (0 for fewer than two)."""
    return max((hamming(a, b) for i, a in enumerate(hashes) for b in hashes[i + 1:]), default=0)


def _pieces(value: int, n: int) -> list[int]:
    """Split the 64 bits into n pieces of (nearly) equal width."""
    cuts = [i * BITS // n for i in range(n + 1)]
    return [(value >> cuts[i]) & ((1 << (cuts[i + 1] - cuts[i])) - 1) for i in range(n)]


def _candidate_buckets(hashes: dict[int, int], n_pieces: int) -> Iterable[list[int]]:
    buckets: dict[tuple[int, int], list[int]] = defaultdict(list)
    for key, value in hashes.items():
        for i, piece in enumerate(_pieces(value, n_pieces)):
            buckets[(i, piece)].append(key)
    return (ids for ids in buckets.values() if len(ids) > 1)


def near_pairs(hashes: dict[int, int], max_distance: int) -> dict[tuple[int, int], int]:
    """Every pair of keys whose hashes are within max_distance, with its distance.

    Pigeonhole: split into max_distance + 1 pieces; two hashes that differ in at most
    max_distance bits must agree on at least one whole piece. So only keys sharing a piece
    are compared, and no pair is missed.
    """
    found: dict[tuple[int, int], int] = {}
    for ids in _candidate_buckets(hashes, max_distance + 1):
        for i, a in enumerate(ids):
            for b in ids[i + 1:]:
                pair = (a, b) if a < b else (b, a)
                if pair not in found:
                    d = hamming(hashes[a], hashes[b])
                    if d <= max_distance:
                        found[pair] = d
    return found


def join_pairs(pairs: Iterable[tuple[int, int]]) -> list[list[int]]:
    """Join pairs into groups (connected components), each group sorted, 2+ keys.

    shortcut: chains join (A~B, B~C puts A and C together even if far apart); fine for small
    thresholds, revisit if the labelled pairs show chained groups mixing different photos.
    """
    parent: dict[int, int] = {}

    def root(x):
        parent.setdefault(x, x)
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for a, b in pairs:
        parent[root(a)] = root(b)
    out: dict[int, list[int]] = defaultdict(list)
    for x in parent:
        out[root(x)].append(x)
    return sorted(sorted(g) for g in out.values())


def sample_pairs(hashes: dict[int, int], n: int, max_distance: int,
                 seed: int = 0) -> list[tuple[int, int, int]]:
    """Up to n pairs (a, b, distance), spread evenly over distances 0..max_distance.

    For labelling only: uses 4 pieces of 16 bits, so it does not find every pair (fine for
    picking samples). Big buckets are cut to a random 200 keys to stay fast.
    """
    rng = random.Random(seed)
    by_distance: dict[int, set] = defaultdict(set)
    for ids in _candidate_buckets(hashes, 4):
        if len(ids) > 200:
            ids = rng.sample(ids, 200)
        for i, a in enumerate(ids):
            for b in ids[i + 1:]:
                d = hamming(hashes[a], hashes[b])
                if d <= max_distance:
                    by_distance[d].add((min(a, b), max(a, b)))
    pools = {d: sorted(p) for d, p in by_distance.items()}
    for pool in pools.values():
        rng.shuffle(pool)
    picked: list[tuple[int, int, int]] = []
    while len(picked) < n and any(pools.values()):
        for d in sorted(pools):  # round robin: one pair per distance per turn
            if pools[d] and len(picked) < n:
                a, b = pools[d].pop()
                picked.append((a, b, d))
    return sorted(picked, key=lambda p: p[2])


def threshold_table(labels: Iterable[tuple[int, bool]], max_distance: int) -> list[dict]:
    """Precision and recall of 'distance <= t means same photo' for t = 0..max_distance.

    labels: (distance, same) from the owner. Recall counts only the labelled 'same' pairs.
    """
    labels = list(labels)
    n_same = sum(same for _, same in labels)
    rows = []
    for t in range(max_distance + 1):
        tp = sum(same for d, same in labels if d <= t)
        fp = sum(not same for d, same in labels if d <= t)
        rows.append({"threshold": t, "same": tp, "different": fp,
                     "precision": round(tp / (tp + fp), 3) if tp + fp else None,
                     "recall": round(tp / n_same, 3) if n_same else None})
    return rows
