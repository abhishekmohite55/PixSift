# PixSift — Design

> Detail of the design. `context.md` is the single source of truth; if this file differs, `context.md` wins.

## Stack

Python 3.12 (3.10+ works) · SQLAlchemy Core + Alembic · SHA-256 with size pre-filter · imagehash pHash (64-bit, Hamming distance) · CLIP ViT-B/32 via open_clip on CUDA · PostgreSQL 17 + pgvector in Docker (HNSW cosine index for embeddings, `bit(64)` Hamming for pHash) · Pillow + pillow-heif · Streamlit review UI · concurrent.futures · pytest, Ruff, GitHub Actions · CLI `pixsift scan | embed | ui | report`.

## Pipeline

1. Inventory: walk folder; path, size, modified date. Skip `_pixsift_quarantine/`.
2. Exact: hash only files sharing a size; same SHA-256 = one group. A file with a unique size cannot have an exact copy, so its `sha256` stays empty after Stage 1; Stage 4 hashes those before embedding (one embedding per sha256).
3. Image facts: width, height, EXIF date for every file in Stage 1 (the Stage 2 keeper rule needs them); pHash added in Stage 3. Unreadable files listed, never silently skipped.
4. Near: pHash Hamming distance <= 6 (tune on 100 labelled pairs).
5. Embeddings: CLIP once per unique image, batched on GPU.
6. Similar: cosine >= 0.93 (tune) via pgvector.
7. Review: Streamlit, biggest saving first, suggested keeper marked, quarantine owner's picks.

Tables: `files`, `embeddings` (one per sha256), `groups`, `group_members`, `actions` (move log for undo), `scans` (timings).

## Data model (Postgres)

| Table | Key columns |
|---|---|
| `files` | id, scan_id, path, size_bytes, modified_at, sha256 (empty for unique sizes until Stage 4), width, height, taken_at, phash `bit(64)` (Stage 3), status (ok / unreadable / quarantined), error |
| `embeddings` | sha256 (one per unique image), vector `vector(512)` |
| `groups` | id, scan_id, kind (exact / near / similar), reclaimable_bytes |
| `group_members` | group_id, file_id, is_keeper |
| `actions` | id, file_id, from_path, to_path, done_at, undone_at |
| `scans` | id, root, started_at, finished_at, files_seen, bytes_seen, files_hashed, seconds per stage (inventory, hash, facts) |

## Thresholds (to tune, not final)

- Near duplicate: pHash Hamming distance <= 6, chosen from 100 labelled pairs in Stage 3.
- Similar shot: CLIP cosine >= 0.93, checked by hand in Stage 4.
