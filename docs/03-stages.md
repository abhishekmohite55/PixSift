# PixSift — Stages

> `context.md` is the single source of truth; if this file differs, `context.md` wins.

## Stages

| Stage | Builds | Done when |
|---|---|---|
| 0 Setup | Repo, pyproject, Docker Postgres + pgvector, Alembic, CI | `pixsift --help` runs; CI green |
| 1 Inventory + exact | Walk, size filter, SHA-256, image facts (width, height, EXIF date), exact groups, report | Real folder scanned; report shows GB reclaimable; fixture tests |
| 2 Review + quarantine | Streamlit view, keeper rule, quarantine, restore | 20 hand-checked groups quarantined and restored, no loss |
| 3 Near duplicates | pHash, near-duplicate grouping | Threshold chosen from 100 labelled pairs |
| 4 AI similarity + search | CLIP, pgvector, similar groups, text search | Images/sec measured; 20 queries checked |
| 5 Polish + publish | Incremental scan, README, screenshots, GIF | Public repo with real numbers |

## Status

- Stage 0, 1, 2: built 4 Dec 2026. Owner to run checks: `pytest`, a real folder scan, 20 groups quarantined and restored with no loss.
- GitHub repo (owner, 5 Dec 2026): https://github.com/abhishekmohite55/PixSift. First push: empty commit on `main`, then branch `stage-2` with all code, PR into `main`.
- Stage 2 fixes (owner, 5 Dec 2026, built 5 Dec, owner to test): Stop Scan; live folder cards under the progress bar; "where are the hashes" panel; drive + folder browser instead of paste-a-path; polished UI; README with every manual command. Stage 2 is signed off only when these pass too.

## Numbers to capture (become resume bullets)

Images + GB scanned; time per stage; exact / near / similar groups; GB reclaimable and reclaimed; share of files skipped by the size filter; CLIP images/sec on the 1050 Ti; pHash precision at the chosen threshold; text-search hits out of 20.

## Stage checklist (every stage)

1. Plan the stage (what, which files, why, checks); owner approves.
2. Build on a new branch.
3. Owner runs the checks and sees real output.
4. PR into `main`; merge only with CI green.
5. Update `context.md`, this file and `00-project-log.md`.
