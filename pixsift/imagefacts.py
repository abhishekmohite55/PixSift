"""Readers for one image file: is it an image, its SHA-256, size, EXIF date and pHash.

Read-only: files are opened for reading only.
"""
import hashlib
import os
from datetime import datetime

import imagehash
from PIL import Image

from pixsift import config

try:  # HEIC support (iPhone photos)
    from pillow_heif import register_heif_opener

    register_heif_opener()
except ImportError:  # pragma: no cover
    pass

EXIF_DATETIME_ORIGINAL = 36867
EXIF_DATETIME = 306
EXIF_IFD = 0x8769


def is_image(name: str) -> bool:
    return os.path.splitext(name)[1].lower() in config.IMAGE_EXTENSIONS


def sha256_file(path: str) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        while chunk := fh.read(config.HASH_CHUNK_BYTES):
            digest.update(chunk)
    return digest.hexdigest()


def parse_exif_date(value) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.strptime(str(value).strip("\x00 ")[:19], "%Y:%m:%d %H:%M:%S")
    except ValueError:
        return None


def read_image_facts(path: str) -> tuple[int, int, datetime | None]:
    """Width, height and EXIF date. Reads the header only, not the full pixels."""
    with Image.open(path) as img:
        width, height = img.size
        exif = img.getexif()
        taken = parse_exif_date(exif.get_ifd(EXIF_IFD).get(EXIF_DATETIME_ORIGINAL))
        return width, height, taken or parse_exif_date(exif.get(EXIF_DATETIME))


def image_phash(path: str) -> int:
    """64-bit pHash as an int. JPEGs are decoded small first (draft), which is much faster."""
    with Image.open(path) as img:
        img.draft("RGB", (config.PHASH_DECODE_PX, config.PHASH_DECODE_PX))
        return int(str(imagehash.phash(img)), 16)
