# PixSift — Context (single memory file)

> Paste this file into any new chat (Claude, Claude Code) or add it to the Claude Project to give full context.
> **Single source of truth.** If another doc disagrees, this file wins; newest decisions win over older ones. Last updated: 5 Dec 2026.
> Docs in this folder: `01-requirements.md`, `02-design.md`, `03-stages.md`, `00-project-log.md`.
> Full plan (requirements, stack, stages): https://claude.ai/artifact/RzvrH3aQa3jXVfvxssXhq7

## What PixSift is

A local app that scans a messy 50+ GB photo folder (many sub-folders, same images copied in several places), finds exact, near and similar duplicates, shows where every copy lives, and lets the owner keep one and quarantine the rest. Second purpose: a public portfolio project for AI Engineer roles, with real measured numbers from the owner's own folder.

Owner: Abhishek Mohite. Runs on the owner's Windows laptop (GTX 1050 Ti 4 GB, 16 GB RAM). Near-zero budget.

## Safety rules (never broken)

- Scan is read-only.
- The app never deletes a file. "Remove" moves it to `_pixsift_quarantine/` on the same drive, keeping its folder path.
- Every move is written to a manifest first, so it can be undone.
- A group can never lose its last copy.
- The owner empties the quarantine folder by hand.

## Requirements (v1)

| ID | Requirement | Priority |
|---|---|---|
| R1 | Scan root + sub-folders; jpg, jpeg, png, webp, heic, bmp, gif | Must |
| R2 | Exact duplicates (same bytes) | Must |
| R3 | Near duplicates (resized, re-compressed, lightly edited) | Must |
| R4 | Groups side by side: path, size, resolution, date | Must |
| R5 | Suggest keeper: highest resolution, then largest file, then oldest date; owner overrides | Must |
| R6 | Quarantine + one-click restore | Must |
| R7 | "Where is this image": every folder holding a copy | Must |
| R8 | Similar shots (bursts, same scene) by CLIP embeddings | Should |
| R9 | Text search over images | Should |
| R10 | Re-scan only new or changed files | Should |
| R11 | Report: images, groups, GB reclaimable, time per stage | Must |

Out of scope v1: videos, RAW files, cloud storage, face recognition, auto-delete, multi-user.

## Stack

Python 3.12 · SHA-256 with size pre-filter · imagehash pHash (64-bit, Hamming distance) · CLIP ViT-B/32 via open_clip on CUDA · PostgreSQL 17 + pgvector in Docker (HNSW cosine index for embeddings, `bit(64)` Hamming for pHash) · Pillow + pillow-heif · Streamlit review UI · concurrent.futures · pytest, Ruff, GitHub Actions · CLI `pixsift scan | embed | ui | report`.

## Pipeline

1. Inventory: walk folder; path, size, modified date. Skip `_pixsift_quarantine/`.
2. Exact: hash only files sharing a size; same SHA-256 = one group. A file with a unique size cannot have an exact copy, so its `sha256` stays empty after Stage 1; Stage 4 hashes those before embedding (one embedding per sha256).
3. Image facts: width, height, EXIF date for every file in Stage 1 (the Stage 2 keeper rule needs them); pHash added in Stage 3. Unreadable files listed, never silently skipped.
4. Near: pHash Hamming distance <= 6 (tune on 100 labelled pairs).
5. Embeddings: CLIP once per unique image, batched on GPU.
6. Similar: cosine >= 0.93 (tune) via pgvector.
7. Review: Streamlit, biggest saving first, suggested keeper marked, quarantine owner's picks.

Tables: `files`, `embeddings` (one per sha256), `groups`, `group_members`, `actions` (move log for undo), `scans` (timings).

## Stages

| Stage | Builds | Done when |
|---|---|---|
| 0 Setup | Repo, pyproject, Docker Postgres + pgvector, Alembic, CI | `pixsift --help` runs; CI green |
| 1 Inventory + exact | Walk, size filter, SHA-256, image facts (width, height, EXIF date), exact groups, report | Real folder scanned; report shows GB reclaimable; fixture tests |
| 2 Review + quarantine | Streamlit view, keeper rule, quarantine, restore | 20 hand-checked groups quarantined and restored, no loss |
| 3 Near duplicates | pHash, near-duplicate grouping | Threshold chosen from 100 labelled pairs |
| 4 AI similarity + search | CLIP, pgvector, similar groups, text search | Images/sec measured; 20 queries checked |
| 5 Polish + publish | Incremental scan, README, screenshots, GIF | Public repo with real numbers |

## Process rules (carried over from CarLens)

- Plan approved before code; one branch + one PR per stage; merge only with CI green.
- No scope creep: new tables, libraries or endpoints need the owner's yes.
- Never claim it works without real output; "done" = owner saw the expected result.
- Coding standards: plain names, one job per function, each new pure function gets a small test, changeable values in config.
- Record real numbers after each stage (see below). Never invent figures.

## Numbers to capture (become resume bullets)

Images + GB scanned; time per stage; exact / near / similar groups; GB reclaimable and reclaimed; share of files skipped by the size filter; CLIP images/sec on the 1050 Ti; pHash precision at the chosen threshold; text-search hits out of 20.

## Open questions

- [x] Photos folder: not fixed. The owner picks it in the app each run, on any drive (C:, D:, F:, USB, network path).
- [x] Project folder: `F:\PixSift` (created 4 Dec 2026)
- [x] GitHub repo (owner, 5 Dec 2026): https://github.com/abhishekmohite55/PixSift (`main` changes only through PRs; first code PR from branch `stage-2`)
- [ ] RAW files or videos in the folder?
- [ ] HDD or SSD?
- [ ] Keep the name PixSift?

## Decisions (4 Dec 2026)

- Database: Postgres 17 + pgvector in Docker (`docker-compose.yml`, port 5433 on localhost). Owner chose Docker over SQLite.
- Photos folder chosen in the UI. Superseded 5 Dec 2026 (owner, Stage 2 fixes): pick a drive, then click through folders (breadcrumb, filter); paste-a-path removed; a "Network share (NAS)" box stays for UNC paths. Nothing hardcoded.
- Quarantine lives at `<scanned folder>\_pixsift_quarantine\`, keeping sub-folders; always the same drive, so a move is a rename. `manifest.jsonl` there logs every move and restore before it happens.
- Before each move the file and the keeper are re-hashed; a changed file is refused (re-scan first). Restore never overwrites.
- Image facts (width, height, EXIF date) moved from Stage 3 to Stage 1; pHash stays in Stage 3.
- Unique-size files are not hashed in Stage 1 (size filter); Stage 4 hashes them.
- Each scan is stored with its own files and groups (`scan_id`), so the owner can scan different folders.

## Working rules (owner, 5 Dec 2026)

- Follow the owner's global workflow (`C:\Users\abhis\.claude\CLAUDE.md`) for every task.
- No code change without a plan the owner has approved in chat. Never proceed without asking.
- Claude does not run the app, tests, git, pip or docker unless the owner says so. Claude writes code, checks it compiles, and gives a check list.
- Handoff files (`handoff/stage-NN-prompt.md`, `-report.md`) only when the owner asks.
- Docs are always kept current. This file is the one shared context for every chat.

## Stage 2 fixes (owner request, 5 Dec 2026): built, owner to test

Owner request after running Stages 0-2: (1) Stop Scan + live folder cards under the progress bar (current folder, sub-folders, file counts, hashing progress, status) + a panel showing where hashes are stored and how to read them; (2) replace paste-a-path with drive + folder browsing, and a more polished UI; (3) README documenting every manual command (setup, Docker Compose, UI, CLI, workflow).

- Decided (owner, 5 Dec 2026): built as **Stage 2 fixes** (option A), not a new stage. Stage 2 done-when grows to cover these items (see `03-stages.md`).
- Plan approved (owner, 5 Dec 2026); earlier 5 files kept. Built 5 Dec 2026: scan runs on a background thread with Stop (stopped scan saves nothing); live folder cards (`pixsift/progress.py`); hashes panel (`storage_info` in `report.py`); drive + folder browser; dark theme in `.streamlit/config.toml`; README rewritten with every manual command. Claude ran only ruff + py_compile (both pass). Owner to run the check list.

## Status

- Stages 0-2 built, plus Stage 2 fixes (5 Dec 2026). Waiting for the owner to run the Stage 2 fixes check list, then 20 groups quarantined + restored on a real folder.

## Original next steps (done)

1. Create the project folder with `docs/context.md` (this file), `docs/01-requirements.md`, `docs/02-design.md`, `docs/03-stages.md`, `docs/00-project-log.md`.
2. Scan the photos folder read-only for counts and size only (no changes).
3. Start Stage 0.
