# PixSift

**Find duplicate and look-alike photos in a big, messy photo folder, see where every copy lives,
and move the extras to a quarantine folder you can restore from at any time.**
PixSift runs on your own PC. Your photos never leave it, and PixSift never deletes anything.

---

## Results on a real library

Measured on the author's own photo folder (Windows PC, NVIDIA GTX 1050 Ti):

![PixSift Report page for a full scan of 43,265 photos](assets/report.png)


| | |
|---|---|
| Photos scanned | **43,265** photos, **73.5 GB**, 83 sub-folders |
| Space that can be freed | **12.786 GB** (exact + near duplicates) |
| Exact duplicate groups | **1,886** (0.922 GB) |
| Near duplicate groups (resized, re-saved, lightly edited) | **7,982** (11.864 GB) |
| Similar-shot groups (bursts, same scene) | **191** |
| Files skipped by the size filter (no hashing needed) | **86.4%** (only 5,903 of 43,265 hashed) |
| Full scan | **54 min 24 s** |
| Re-scan of the same folder (only new or changed files are read) | **about 15 s**, roughly 220x faster |
| AI similarity (CLIP) | **33.7 photos/s** end to end, **115.8 photos/s** on the GPU alone |
| Text search ("sunset at the beach") | **25 of 25** test queries had a right photo in the top 5 |

---

## What it does

- **Exact duplicates:** byte-for-byte identical copies, wherever they are.
- **Near duplicates:** the same photo resized, re-compressed or lightly edited.
- **Similar shots:** different photos of the same moment, such as bursts.
- **Text search:** type what is in a photo ("dog on a beach") and find it.
- **Safe clean-up:** extras are moved to a `_pixsift_quarantine` folder, never deleted.
  Restore one file or all of them with one click.
- **Fast re-scans:** unchanged files are taken from the earlier scan, so a re-scan takes seconds.

### How it finds duplicates (in plain words)

1. Files with a size no other file has cannot be exact copies, so they are skipped.
2. **Exact:** the remaining files get a fingerprint of their bytes (SHA-256). Same fingerprint, same file.
3. **Near:** every photo gets a small "looks like" fingerprint (pHash). Photos whose fingerprints
   differ by only a few bits are near copies.
4. **Similar + search:** an AI model (CLIP) turns each photo into 512 numbers that describe what is
   in it. Photos with close numbers are similar shots, and a text query is matched the same way.
5. In each group a ★ keeper is suggested: highest resolution, then largest file, then oldest date.

---

## Setup (once, Windows)

All commands run in **PowerShell**.

### 1. Install two programs

- **Docker Desktop** from <https://www.docker.com/products/docker-desktop/>. Open it once and wait
  for **Engine running**. PixSift keeps its scan results in a small database that runs in Docker.
- **uv**, the tool that installs Python and every package for you:

  ```powershell
  powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
  ```

  Close and reopen PowerShell afterwards so the `uv` command is found.

You do not need to install Python yourself. An NVIDIA GPU is optional: it makes the AI similarity
step much faster.

### 2. Get PixSift

```powershell
git clone https://github.com/abhishekmohite55/PixSift.git
cd PixSift
```

Or download the ZIP from the green **Code** button on GitHub, unzip it and open PowerShell in
that folder. All commands below run inside the PixSift folder.

### 3. Install everything

```powershell
uv sync
```

This creates the `.venv` folder with Python 3.12, PixSift and every package it needs, including
the GPU build of PyTorch (CUDA 12.6, which still supports older cards such as the GTX 10xx series).
The first run downloads about 2.5 GB.

### 4. Activate the environment

```powershell
.venv\Scripts\Activate.ps1
```

Your prompt now starts with `(pixsift)`. If PowerShell says *running scripts is disabled*, run
`Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` once, then activate again.

### 5. Create your `.env` file

```powershell
Copy-Item .env.example .env
notepad .env
```

Choose a database user, password and name, and fill in every line. The file explains the format.
`.env` stays on your PC.

### 6. Start the database

```powershell
docker compose up -d --wait
```

Expected: `Container pixsift-db  Healthy`.

### 7. Check the database

```powershell
pixsift db-check
```

Expected: `Database OK: ...`. This also creates the tables on the first run.

### 8. Start the app

```powershell
pixsift ui
```

Your browser opens <http://localhost:8501>. Press **Ctrl+C** in PowerShell to stop the app.

---

## Run the app (every time)

Open PowerShell in the PixSift folder and make sure Docker Desktop is running, then:

```powershell
.venv\Scripts\Activate.ps1
docker compose up -d --wait
pixsift ui
```

**Update PixSift later:** `git pull`, then `uv sync`.

---

## Using the app

1. **Scan:** pick a drive, click through to your photos folder (or type a network share such as
   `\\NAS\photos`), choose the checks (Exact, Near, Similar shots) and press **Scan this folder**.
   All sub-folders are included, and the scan only reads files. **Stop scan** ends it at any time.
   **Full re-scan** reads every file again instead of reusing the last scan.
2. **Review duplicates:** groups with the biggest saving come first. Click a photo to mark it,
   or press **Select suggested extras** to mark everything except the ★ keeper. 🔍 opens a large
   side-by-side preview. Then press **Quarantine selected**. Use **Show** to switch between Exact,
   Near and Similar groups.
3. **Quarantine & restore:** every moved file, with **Restore** per file or **Restore all**.
4. **Search:** type what is in a photo and see the best matches.
5. **Report:** space that can be freed, group counts and the time each step took.
6. **Tune near (optional):** label photo pairs as same or different to choose how strict the
   near check is.

**Where do quarantined files go?** Into `_pixsift_quarantine` inside the folder you scanned,
with the same sub-folders. It is on the same drive, so moving is instant. When you are sure,
delete that folder yourself.

**Safety:** before each move PixSift checks the file has not changed since the scan. The keeper
is never moved, so every group keeps one copy. Nothing is ever overwritten.

### Command line

Every command runs with the environment activated (`.venv\Scripts\Activate.ps1`).
`pixsift --help` lists them, and `pixsift <command> --help` shows the options of one.

| Command | What it does |
|---|---|
| `pixsift ui` | Opens the PixSift app in your browser (<http://localhost:8501>). Everything below can also be done from the app. |
| `pixsift db-check` | Checks PixSift can reach its database, and creates or upgrades the tables. Run it after setup or when the app says it cannot reach the database. |
| `pixsift scan "D:\Photos"` | Scans a folder and all its sub-folders for exact and near duplicates, then prints the report. Only reads files, never changes them. Unchanged files reuse results from earlier scans, so a re-scan takes seconds. |
| `pixsift scan "D:\Photos" --full` | Same, but reads every file again instead of reusing earlier results. |
| `pixsift scan "D:\Photos" --no-exact` | Skips the exact (SHA-256) check. |
| `pixsift scan "D:\Photos" --no-near` | Skips the near (pHash) check. |
| `pixsift embed` | Runs the AI step (CLIP) on the latest scan: finds similar shots and enables text search. The first run downloads the model (about 600 MB). If stopped, it continues where it left off. |
| `pixsift embed --scan-id 3` | Same, for scan 3. |
| `pixsift report` | Prints the numbers for the latest scan: photos, groups, space that can be freed, time per step. |
| `pixsift report --scan-id 3` | Same, for scan 3. |
| `pixsift delete-scan 2 3` | Deletes saved scans 2 and 3 from the database after you type `yes`. Your photos, the quarantine folder and the AI vectors are kept. |

---

## Settings

`config.yaml` holds every setting, each with a comment. The ones you are most likely to change:

- `scan.workers`: files read at once. 1 or 2 for a slow USB disk, 8 for an SSD.
- `near.max_distance`: how different two photos may look and still count as near copies.
- `clip.batch_size`: photos per GPU batch. Lower it if the GPU runs out of memory.

Restart the app after editing. Passwords live in `.env`, never in `config.yaml`.

---

## Troubleshooting

- **"PixSift cannot reach its database":** open Docker Desktop, wait for *Engine running*, run
  `docker compose up -d --wait`, then refresh the page.
- **`pixsift` is not recognized:** run `.venv\Scripts\Activate.ps1` first (inside the PixSift folder).
- **`uv` is not recognized:** close and reopen PowerShell after installing uv.
- **The AI step is slow:** check the GPU is found with
  `python -c "import torch; print(torch.cuda.is_available())"`. `False` means it runs on the
  CPU, which works but is slower.
- **Port 5433 is in use:** change `5433` in `docker-compose.yml` and in the URLs in `.env`.
- **The app looks plain:** start it from the PixSift folder (`pixsift ui` does this).

---

Built with Python, Streamlit, PostgreSQL + pgvector, PyTorch and OpenCLIP.

---

MIT License, see [LICENSE](LICENSE).
