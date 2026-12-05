# PixSift

Find duplicate photos in a big messy folder and move the extra copies to a quarantine folder,
safely. PixSift **never deletes** anything: you empty the quarantine folder yourself.

This build covers **Stages 0-2**: setup, exact-duplicate scan, and review + quarantine + restore,
plus the Stage 2 fixes (Stop Scan, live folder cards, "where are the hashes" panel, drive and
folder browser, new look).

---

## 1. How it fits together

PixSift has two parts that run side by side on your PC:

```
 Your browser (http://localhost:8501)
        │
        ▼
 ┌──────────────────────────────┐        ┌─────────────────────────────────────┐
 │ PixSift app (Python, on your │  SQL   │ Database: PostgreSQL 17 + pgvector  │
 │ PC, inside .venv)            │ ─────▶ │ in Docker, container "pixsift-db"   │
 │  - Streamlit web UI (ui.py)  │ :5433  │ data kept in volume                 │
 │  - CLI  (pixsift ...)        │        │ "pixsift_pixsift_pg"                │
 └──────────────┬───────────────┘        └─────────────────────────────────────┘
                │ reads (scan) / renames (quarantine)
                ▼
     Your photos folder, any drive (C:, D:, USB, \\NAS\share)
```

- **The app runs directly on Windows**, not in Docker. That is why it can browse every drive on
  your PC (C:, D:, F:, USB disks) without any extra setup.
- **Only the database runs in Docker.** It stores the scan results: every file found, its size,
  its SHA-256 hash, width, height and photo date, the duplicate groups, and a log of every move.
- **Your photos never go into the database.** It stores paths and numbers only.

### What each file does

| File | Job |
|---|---|
| `pixsift/cli.py` | The `pixsift` command: `scan`, `ui`, `report`, `db-check` |
| `pixsift/ui.py` | The web app (Streamlit): Scan, Review, Quarantine & restore, Report steps |
| `pixsift/tiles.py` | Clickable image tiles on the Review page |
| `pixsift/scan.py` | Stage 1 scan: list files, size filter, SHA-256, image facts, duplicate groups |
| `pixsift/progress.py` | Live scan progress per folder (the cards) and the Stop switch |
| `pixsift/drives.py` | Drive list, folder list, breadcrumb path, image count per folder |
| `pixsift/keeper.py` | Which copy to keep: highest resolution, then largest file, then oldest date |
| `pixsift/quarantine.py` | Move copies to `_pixsift_quarantine`, restore them, write the manifest |
| `pixsift/report.py` | Numbers for a scan, and where the hashes are stored |
| `pixsift/db.py` | Table definitions and the database connection |
| `pixsift/config.py` | Every value you may want to change |
| `pixsift/migrations/` | Alembic schema migrations (run automatically on start) |
| `.streamlit/config.toml` | The app's theme (colours, fonts) |
| `docker-compose.yml` | The database service |
| `tests/` | pytest tests (database tests need the Docker database running) |
| `docs/` | `context.md` (single source of truth), requirements, design, stages, log |

### What happens during a scan

1. **List files.** Walk the folder and all sub-folders. Keep jpg, jpeg, png, webp, heic, bmp and
   gif. Skip `_pixsift_quarantine`. Record path, size and modified date.
2. **Size filter.** Only files that share their size with another file can be exact copies, so
   only those are hashed. A file with a unique size gets no hash in this stage.
3. **Hash.** SHA-256 of each same-size file, several files at a time (`PIXSIFT_WORKERS`).
4. **Image facts.** Width, height and photo date (EXIF) for every readable file. Files that
   cannot be read are listed in the Report, never skipped silently.
5. **Group.** Files with the same SHA-256 form one duplicate group.
6. **Save.** Everything is written to the database in one go. If you press **Stop** before this
   step, nothing is saved.

The scan only reads files. Nothing in your photos folder changes until you quarantine.

---

## 2. One-time setup (Windows)

You need two programs. Do this once.

1. **Python 3.12** from <https://www.python.org/downloads/>. In the installer tick
   **"Add python.exe to PATH"**.
2. **Docker Desktop** from <https://www.docker.com/products/docker-desktop/>. Install it,
   restart if asked, open it once and wait until it says **Engine running**.

Then open **PowerShell** and run these commands one at a time.

**Step 1. Go to the project folder.**

```powershell
cd F:\PixSift
```

**Step 2. Create a private Python environment** (a `.venv` folder, so PixSift's libraries do not
mix with anything else on your PC).

```powershell
py -3.12 -m venv .venv
```

Expected: no output, and a new `.venv` folder.

**Step 3. Turn the environment on** for this window.

```powershell
.venv\Scripts\Activate.ps1
```

Expected: your prompt now starts with `(.venv)`.
If PowerShell says *running scripts is disabled*, run this once, then repeat Step 3:

```powershell
Set-ExecutionPolicy -Scope CurrentUser RemoteSigned
```

(In Command Prompt instead of PowerShell, the command is `.venv\Scripts\activate.bat`.)

**Step 4. Install PixSift and its libraries.**

```powershell
pip install -e ".[dev]"
```

Expected: ends with `Successfully installed ... pixsift-0.2.0 ...`. The `-e` means the
`pixsift` command always runs the code in this folder, so code changes need no reinstall.

**Step 5. Start the database** (see section 3 for what this does).

```powershell
docker compose up -d --wait
```

Expected: `Container pixsift-db  Healthy`.

**Step 6. Check PixSift can reach the database** and create its tables.

```powershell
pixsift db-check
```

Expected: `Database OK: postgresql+psycopg://pixsift:***@127.0.0.1:5433/pixsift`.

**Step 7. Create the test database once** (only needed to run the tests).

```powershell
docker exec pixsift-db createdb -U pixsift pixsift_test
```

Expected: no output. If it says `already exists`, that is fine.

**Step 8. Run the tests.**

```powershell
pytest -q
```

Expected: `28 passed`. If Docker is not running, the 4 database tests show as `skipped`.

---

## 3. The database service (Docker Compose)

`docker-compose.yml` defines one service, `db`:

| Setting | Value |
|---|---|
| Image | `pgvector/pgvector:pg17` (PostgreSQL 17 with the pgvector extension for Stage 4) |
| Container name | `pixsift-db` |
| Address | `127.0.0.1:5433` (only your PC can connect; 5433 avoids clashing with another Postgres on 5432) |
| Database / user / password | `pixsift` / `pixsift` / `pixsift` |
| Data | Docker volume `pixsift_pixsift_pg` (kept when the container stops) |

There are no other services. The app itself is not in Docker.

Run these from `F:\PixSift` (Docker Desktop must be running):

| Command | What it does |
|---|---|
| `docker compose up -d --wait` | Start the database in the background and wait until it is ready |
| `docker compose ps` | Show whether it is running. Expect `pixsift-db ... Up ... (healthy)` |
| `docker compose logs db --tail 50` | Last 50 lines of the database log, if something is wrong |
| `docker compose stop` | Pause the database (data kept) |
| `docker compose down` | Stop and remove the container (data kept in the volume) |
| `docker compose down -v` | **Erase** PixSift's database (scans, groups, move log). Your photos are not touched |
| `docker exec -it pixsift-db psql -U pixsift -d pixsift` | Open a SQL prompt inside the database. Type `\q` to leave |

The container has `restart: unless-stopped`, so it starts again with Docker Desktop.

---

## 4. Start the app (every time)

Open PowerShell and run:

```powershell
cd F:\PixSift
```

```powershell
.venv\Scripts\Activate.ps1
```

```powershell
docker compose up -d --wait
```

```powershell
pixsift ui
```

Expected: `You can now view your Streamlit app in your browser. Local URL: http://localhost:8501`,
and your browser opens that page. To stop the app, press **Ctrl+C** in that PowerShell window.

`pixsift ui` is a short way of running Streamlit from the project folder. The same thing by hand:

```powershell
streamlit run pixsift\ui.py
```

Run it from `F:\PixSift`, so Streamlit finds the theme in `.streamlit\config.toml`.

`run-pixsift.bat` does Steps 3-5 of this section in one double-click, if you prefer that later.

---

## 5. Using the app

### Scan tab

1. **Pick a drive** in the *Drive* row (free space is shown). Plugged in a USB disk? Press
   **Refresh**.
2. **Go to your photos folder.** Click a folder in the list to go into it. Click
   **.. (up one level)** to go back, or click any part of the **Path** above the list. Type in the
   filter box to find a folder in a long list. For a network share without a drive letter, open
   **Network share (NAS)** and type the address (for example `\\NAS\photos`).
3. The right-hand panel shows the folder, how many images sit directly in it, and how many
   sub-folders it has. Press **Scan this folder**. All sub-folders are included.
4. **While it scans**, under the progress bar you see:
   - totals: images found, folders with images, hashed, size and date read, time;
   - **Working on now**: the folder being read at this moment;
   - **Folder cards**: one card per sub-folder (each card counts everything below it), with
     images found, hashing progress, image-facts progress and a status:
     *Listing / Listed → Queued / Hashing / Hashed → Reading / Done*, or *Stopped*. The amber card
     is the one being worked on. Press **Open** on a card to see its sub-folders; click the path
     above the cards to go back up.
   - **Stop scan** ends the scan within a moment. A stopped scan saves nothing.
5. **Where are the hashes stored?** The panel at the bottom of the Scan tab shows the storage
   (PostgreSQL 17 in container `pixsift-db`, `127.0.0.1:5433`, database `pixsift`, table `files`,
   column `sha256`), how many hashes are stored, and copy-ready commands to read or export them
   (see section 7).

### Review duplicates tab

When a scan finishes, the app opens this page by itself and shows a "Scan complete" banner.
(The tabs are a step switcher at the top, so the app can change page for you.)

- The top line shows the number of duplicate groups, images, extra copies and space to free.
- **Groups per page**: 10, 25, 50 or 100 (default 25). Move with **◀ Previous**, the
  **Page x of y** list, or **Next ▶** (top and bottom of the page).
- Groups with the biggest saving come first. ★ marks the suggested keeper (highest
  resolution, then largest file, then oldest date).
- **Click an image** (or its box) to mark it for quarantine: red border, ✓ and
  "Will be quarantined". Click again to undo. The selection is kept when you change pages.
- **Select suggested extras on this page** marks every copy except the ★ keeper.
  **Clear selection** unmarks everything.
- **Quarantine selected (N)** (top and bottom) asks you to confirm, moves the files, and keeps
  you on the same page so you can carry on. A group where every copy is selected is skipped:
  PixSift always keeps one copy.
- Quarantined images show greyed out with a **Restore** button.

### Quarantine & restore tab

Every moved file, with **Restore** per file or **Restore all**.

### Report tab

Images, GB scanned, duplicate groups, GB reclaimable, seconds per step, unreadable files.

### Where do quarantined files go?

Into `_pixsift_quarantine\` **inside the folder you scanned**, keeping the same sub-folders.
Example: scan `D:\Photos`, quarantine `D:\Photos\2019\Goa\IMG_1.jpg` and it goes to
`D:\Photos\_pixsift_quarantine\2019\Goa\IMG_1.jpg`. Same drive, so it is a quick rename, not a copy.
`manifest.jsonl` in that folder logs every move and restore. Later scans skip this folder.

### Safety checks

- The scan only reads files. Stop during a scan saves nothing and changes nothing.
- Before each move, PixSift re-hashes the file and the keeper. If anything changed since the scan,
  it stops and moves nothing more (re-scan first).
- The keeper can never be quarantined, so every group keeps one copy.
- It never overwrites: not when moving into quarantine, not when restoring.

---

## 6. Command line (CLI)

With the environment on (`.venv\Scripts\Activate.ps1`) and the database running:

| Command | What it does | Expected output |
|---|---|---|
| `pixsift --help` | List the commands | `usage: pixsift [-h] {scan,ui,report,db-check} ...` |
| `pixsift db-check` | Connect, create or upgrade the tables | `Database OK: ...` |
| `pixsift scan "D:\Photos"` | Scan a folder from the terminal (read-only) | Live counts per step, then the report |
| `pixsift report` | Numbers for the latest scan | `Scan #N: ...`, images, groups, reclaimable GB, times |
| `pixsift report --scan-id 3` | Numbers for scan 3 | Same, for that scan |
| `pixsift ui` | Start the web app | `Local URL: http://localhost:8501` |

The CLI scan has no Stop button. Press **Ctrl+C** to cancel it: nothing is saved, but it may take a while to exit while files already queued finish.
Quarantine and restore are only in the web app, so you always see the photos first.

---

## 7. Reading the hashes yourself

Open a SQL prompt inside the database container:

```powershell
docker exec -it pixsift-db psql -U pixsift -d pixsift
```

Then, for example (replace `1` with your scan number from the Report tab):

```sql
-- every hashed file in scan 1
SELECT path, size_bytes, sha256 FROM files
WHERE scan_id = 1 AND sha256 IS NOT NULL ORDER BY sha256;

-- hashes that appear more than once (exact duplicates)
SELECT sha256, count(*) AS copies FROM files
WHERE scan_id = 1 AND sha256 IS NOT NULL
GROUP BY sha256 HAVING count(*) > 1 ORDER BY copies DESC;
```

Type `\q` to leave. To save the hashes of scan 1 to `hashes.csv` in the current folder:

```powershell
docker exec pixsift-db psql -U pixsift -d pixsift -c "\copy (SELECT path, size_bytes, sha256 FROM files WHERE scan_id = 1 AND sha256 IS NOT NULL) TO STDOUT WITH CSV HEADER" | Out-File -Encoding utf8 hashes.csv
```

Tables: `scans` (one row per scan, with timings), `files` (every file found), `groups` and
`group_members` (duplicate groups and the suggested keeper), `actions` (every quarantine move,
for restore). Files with a unique size have an empty `sha256` in Stage 1.

---

## 8. Workflow: first real run

1. Make a **small test folder**: copy a few photos, and copy some of them again into sub-folders.
2. Start the database and the app (section 4).
3. Scan the test folder. Try **Stop scan** once, then scan it fully.
4. Check the hashes panel shows a count, and the Report shows images and GB reclaimable.
5. Review: quarantine a few groups. Check the files are in `_pixsift_quarantine`.
6. Restore all. Check every file is back where it was.
7. Then do the same on the real photos folder.

| Stage | Check |
|---|---|
| 0 Setup | `pixsift --help` works; `pixsift db-check` prints Database OK; `pytest -q` shows `27 passed` |
| 1 Scan | Pick a folder on another drive by clicking, scan it; the Report tab shows images, GB and GB reclaimable |
| 2 Review | Quarantine 20 groups, check the files are in `_pixsift_quarantine`, press Restore all, check every file is back |
| 2 fixes | Cards update live on a big folder; Stop ends it and no new scan appears in Report; hashes panel shows the count |

---

## 9. Settings

Changeable values are in `pixsift/config.py`. Two can be set as environment variables
(PowerShell, for the current window):

```powershell
$env:PIXSIFT_WORKERS = "2"
```

- `PIXSIFT_WORKERS` (default 4): parallel file readers. Use 1 or 2 for a slow USB hard disk.
- `PIXSIFT_DATABASE_URL`: a different Postgres.

Others in `config.py`: `SCAN_REFRESH_SECONDS` (how often the live cards update, default 1),
`MAX_FOLDER_CARDS` (24), `MAX_BROWSER_FOLDERS` (300), `GROUPS_PER_PAGE` (10), `THUMBNAIL_PX` (320).

---

## 10. Troubleshooting

- **"PixSift cannot reach its database"**: open Docker Desktop, wait for *Engine running*, run
  `docker compose up -d --wait` in `F:\PixSift`, refresh the page.
- **`pixsift` is not recognized**: the environment is off. Run `.venv\Scripts\Activate.ps1`.
- **Port 5433 in use**: change `5433` in `docker-compose.yml` and set `PIXSIFT_DATABASE_URL`.
- **The app looks plain (no dark theme)**: start it from `F:\PixSift` (`pixsift ui` does this).
- **Very long Windows paths** (over 260 characters) may fail to move; PixSift shows the error
  and moves nothing more.

**CI:** `ci.yml` is the GitHub Actions workflow. When you create the GitHub repo, move it to
`.github\workflows\ci.yml` (it could not be written there from this session).
