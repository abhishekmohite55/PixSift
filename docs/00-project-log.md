# PixSift — Project log

Append only, newest at the bottom.

## 2026-12-03
- Idea: find and safely remove duplicate images in a 50+ GB folder; also a portfolio project for AI Engineer roles.
- Plan written (requirements, stack, pipeline, stages): https://claude.ai/artifact/RzvrH3aQa3jXVfvxssXhq7
- Decisions: local only; never delete (quarantine + undo); Postgres + pgvector; CLIP ViT-B/32; Streamlit review UI.

## 2026-12-04
- Project folder `F:\PixSift` created; docs added: context, requirements, design, stages, log.
- Next: answer open questions in `context.md`, then Stage 0.
- Stages 0-2 built: Postgres in Docker (owner's choice), Alembic, `pixsift scan | ui | report | db-check`, Streamlit review with folder picker for any drive, keeper rule, quarantine + restore with manifest. 17 tests pass (fixture folder).
- Doc fixes: image facts moved to Stage 1; unique-size files not hashed until Stage 4 (noted); `context.md` named the single source of truth in every doc.

## 2026-12-05
- Owner request: Stop Scan + live folder cards + hash storage panel; drive/folder browser instead of paste-a-path; polished UI; README with every manual command.
- Claude started backend changes without an approved plan (progress.py, scan.py, drives.py, config.py, report.py). Owner stopped it: never proceed without asking.
- Owner rules: follow the global workflow for every task; handoff files only on request; docs always kept current; `docs/context.md` is the shared context for all chats.
- Open: Stage 2 fixes (A) or new Stage 2.5 "Usability" (B); keep or revert the 5 changed files.
- Decided (owner): the usability request is built as Stage 2 fixes (option A). Plan to be approved next.
- Owner approved the Stage 2 fixes plan; keep the 5 earlier files and build on them.
- Stage 2 fixes built: background scan + Stop (stopped scan saves nothing), live folder cards, "where are the hashes" panel, drive + folder browser (paste box removed, NAS box kept), dark theme (`.streamlit/config.toml`), `pixsift ui` runs from the project folder, README rewritten (architecture + every manual command). Helpers take settings as parameters. 10 new tests (27 total). Claude ran only ruff + py_compile (pass); owner to run pytest and the app.
- GitHub repo chosen (owner): https://github.com/abhishekmohite55/PixSift. Plan: empty first commit on `main`, all code on branch `stage-2`, PR into `main`; `ci.yml` moves to `.github/workflows/`.
