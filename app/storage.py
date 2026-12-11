"""Хранение файлов на диске (Docker volume): оригиналы и миниатюры."""
import uuid
from dataclasses import dataclass
from pathlib import Path

from fastapi import UploadFile
from PIL import Image, ImageOps, UnidentifiedImageError

from .config import settings

ALLOWED = {"JPEG": ("jpg", "image/jpeg"), "PNG": ("png", "image/png"), "WEBP": ("webp", "image/webp"),
           "GIF": ("gif", "image/gif"), "BMP": ("bmp", "image/bmp")}
THUMB_SIZE = 640
CHUNK = 1024 * 1024


class UploadError(Exception):
    pass


@dataclass
class Stored:
    key: str
    ext: str
    mime: str
    size: int
    width: int
    height: int


def original_path(user_id: int, key: str, ext: str) -> Path:
    return settings.media_dir / "originals" / str(user_id) / f"{key}.{ext}"


def thumb_path(user_id: int, key: str) -> Path:
    return settings.media_dir / "thumbs" / str(user_id) / f"{key}.webp"


async def save_upload(user_id: int, upload: UploadFile) -> Stored:
    key = uuid.uuid4().hex
    tmp = settings.media_dir / "tmp" / key
    tmp.parent.mkdir(parents=True, exist_ok=True)
    limit = settings.max_upload_mb * 1024 * 1024
    size = 0
    try:
        with tmp.open("wb") as fh:
            while chunk := await upload.read(CHUNK):
                size += len(chunk)
                if size > limit:
                    raise UploadError(f"файл больше {settings.max_upload_mb} МБ")
                fh.write(chunk)

        try:
            with Image.open(tmp) as img:
                fmt = img.format
                if fmt not in ALLOWED:
                    raise UploadError("неподдерживаемый формат")
                img = ImageOps.exif_transpose(img)
                width, height = img.size
                thumb = img.copy()
                thumb.thumbnail((THUMB_SIZE, THUMB_SIZE))
                if thumb.mode not in ("RGB", "RGBA"):
                    thumb = thumb.convert("RGBA")
                tp = thumb_path(user_id, key)
                tp.parent.mkdir(parents=True, exist_ok=True)
                thumb.save(tp, "WEBP", quality=82)
        except (UnidentifiedImageError, OSError, Image.DecompressionBombError):
            raise UploadError("это не изображение")

        ext, mime = ALLOWED[fmt]
        dest = original_path(user_id, key, ext)
        dest.parent.mkdir(parents=True, exist_ok=True)
        tmp.replace(dest)
        return Stored(key=key, ext=ext, mime=mime, size=size, width=width, height=height)
    finally:
        tmp.unlink(missing_ok=True)


def delete_files(user_id: int, key: str, ext: str) -> None:
    original_path(user_id, key, ext).unlink(missing_ok=True)
    thumb_path(user_id, key).unlink(missing_ok=True)
