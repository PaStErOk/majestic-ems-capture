"""Сжатые копии скринов для выгрузки (выговоры, GOV). JPEG качества 90 без цветового сжатия
(subsampling=0): файл примерно в 4 раза меньше PNG, а мелкий текст остаётся чётким.
Оригиналы не трогаем."""
import os
import shutil
from pathlib import Path

from PIL import Image

DEFAULT_QUALITY = 90


def save_copy(src: Path, dst_dir: Path, quality=DEFAULT_QUALITY, stem=None) -> Path:
    """Кладёт копию src в dst_dir. quality — 1..100 (JPEG); 0/None — обычная копия без сжатия.
    Если копия уже есть — не перезаписывает. Возвращает путь копии."""
    dst_dir.mkdir(parents=True, exist_ok=True)
    stem = stem or src.stem
    if not quality:
        dst = dst_dir / f"{stem}{src.suffix}"
        if not dst.exists():
            shutil.copy2(src, dst)
        return dst

    dst = dst_dir / f"{stem}.jpg"
    if dst.exists():
        return dst
    img = Image.open(src)
    if img.mode in ("RGBA", "LA"):
        background = Image.new("RGB", img.size, (255, 255, 255))
        background.paste(img, mask=img.split()[-1])
        img = background
    else:
        img = img.convert("RGB")
    img.save(dst, format="JPEG", quality=int(quality), optimize=True, subsampling=0)
    st = src.stat()
    os.utime(dst, (st.st_atime, st.st_mtime))  # время файла как у оригинала
    return dst
