# PixSift — Requirements

> Detail of scope. `context.md` is the single source of truth; if this file differs, `context.md` wins. Changes need the owner's yes and a line in `00-project-log.md`.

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
