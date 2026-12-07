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

### 1. Install two programs

- **Python 3.12** from <https://www.python.org/downloads/>. In the installer tick
  **"Add python.exe to PATH"**.
- **Docker Desktop** from <https://www.docker.com/products/docker-desktop/>. Open it once and wait
  for **Engine running**. PixSift keeps its scan results in a small database that runs in Docker.

An NVIDIA GPU is optional. It makes the AI similarity step much faster.

### 2. Get PixSift

Download the ZIP from the green **Code** button on GitHub and unzip it, or run:

```powershell
git clone https://github.com/abhishekmohite55/PixSift.git
cd PixSift
```

All commands below run in **PowerShell**, inside the PixSift folder.

### 3. Create a Python environment and install

```powershell
py -3.12 -m venv .venv
.venv\Scripts\Activate.ps1
pip install "torch<2.15" torchvision --index-url https://download.pytorch.org/whl/cu126
pip install -e .
```

- If PowerShell says *running scripts is disabled*, run
  `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` once, then activate again.
- The PyTorch line downloads about 2.5 GB. Install it before PixSift: a plain `pip install torch`
  on Windows gets a version without GPU support. CUDA 12.6 builds still support older GPUs such
  as the GTX 10xx series.
- Check the GPU is found (optional):
  `python -c "import torch; print(torch.cuda.is_available())"` should print `True`.
  `False` means the AI step runs on the CPU, which works but is slower.

### 4. Create your `.env` file

```powershell
Copy-Item .env.example .env
notepad .env
```

Choose a database user, password and name, and fill in every line. The file explains the format.
`.env` stays on your PC.

### 5. Start the database and check it

```powershell
docker compose up -d --wait
pixsift db-check
```

Expected: `Container pixsift-db  Healthy`, then `Database OK: ...`.

---

## Run the app (every time)

Double-click **`run-pixsift.bat`**, or in PowerShell:

```powershell
.venv\Scripts\Activate.ps1
docker compose up -d --wait
pixsift ui
```

Your browser opens <http://localhost:8501>. Press **Ctrl+C** in PowerShell to stop the app.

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

### Command line (optional)

| Command | What it does |
|---|---|
| `pixsift scan "D:\Photos"` | Scan a folder (add `--full` to read every file again) |
| `pixsift embed` | Run the AI similarity step on the latest scan |
| `pixsift report` | Show the numbers for the latest scan |
| `pixsift delete-scan 2 3` | Delete saved scans 2 and 3 (photos are not touched) |
| `pixsift ui` | Start the web app |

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
- **`pixsift` is not recognized:** run `.venv\Scripts\Activate.ps1` first.
- **Port 5433 is in use:** change `5433` in `docker-compose.yml` and in the URLs in `.env`.
- **The app looks plain:** start it from the PixSift folder (`pixsift ui` does this).

---

Built with Python, Streamlit, PostgreSQL + pgvector, PyTorch and OpenCLIP.

---

MIT License, see [LICENSE](LICENSE).
