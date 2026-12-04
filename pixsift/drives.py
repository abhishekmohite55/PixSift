"""Folder picking that works on any drive: C:, D:, F:, USB disks, network shares."""
import os
import re
import shutil
import string


def list_drives() -> list[str]:
    """Drive roots that exist right now. Windows: 'C:\\', 'D:\\', ...; other systems: '/'."""
    if os.name != "nt":
        return ["/"]
    drives = []
    for letter in string.ascii_uppercase:
        root = f"{letter}:\\"
        try:
            if os.path.exists(root):
                drives.append(root)
        except OSError:  # e.g. a card reader with no card
            pass
    return drives


def list_subfolders(path: str) -> list[str]:
    """Names of visible sub-folders, sorted. Folders we cannot open are left out."""
    try:
        with os.scandir(path) as entries:
            names = [e.name for e in entries
                     if not e.name.startswith(("$", ".")) and _is_dir(e)]
    except OSError:
        return []
    return sorted(names, key=str.lower)


def _is_dir(entry) -> bool:
    try:
        return entry.is_dir()
    except OSError:
        return False


def parent_folder(path: str) -> str:
    parent = os.path.dirname(os.path.normpath(path))
    return parent or path


def clean_path(text: str) -> str:
    """Tidy a typed or pasted path: strip spaces and quotes (Windows 'Copy as path' adds quotes)."""
    text = text.strip().strip('"').strip("'").strip()
    if len(text) == 2 and text[1] == ":":  # 'F:' means the drive root, not the current dir
        text += "\\"
    return os.path.normpath(text) if text else ""


def drive_label(root: str) -> str:
    """Drive root plus free space, for the drive picker. Just the root if size is unreadable."""
    try:
        free = shutil.disk_usage(root).free
    except OSError:
        return root
    return f"{root}  ·  {free / 1024 ** 3:,.0f} GB free"


def path_crumbs(path: str) -> list[tuple[str, str]]:
    """Breadcrumb steps for a folder, drive first: [(label, full path), ...]."""
    path = os.path.normpath(path)
    crumbs = []
    while True:
        parent = os.path.dirname(path)
        crumbs.append((os.path.basename(path) or path, path))
        if not parent or parent == path:
            break
        path = parent
    return crumbs[::-1]


def count_images(path: str, extensions: set[str]) -> int:
    """Images directly inside this folder (not sub-folders). 0 if the folder cannot be read."""
    try:
        with os.scandir(path) as entries:
            return sum(1 for e in entries if os.path.splitext(e.name)[1].lower() in extensions)
    except OSError:
        return 0


def md_text(text: str) -> str:
    """Button and pill labels are Markdown: escape it so names like my_pics_2019 show as-is."""
    return re.sub(r"([\\`*_{}\[\]()#+\-.!|~<>$:])", r"\\\1", text)
