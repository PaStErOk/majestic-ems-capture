import csv
import os
from datetime import datetime
from pathlib import Path

SCREENSHOT_LOG_HEADER = [
    "Дата и время", "Категория", "Режим", "Действие",
    "Файл", "Статус", "Распознанный текст",
]


def make_filename(category: str, now: datetime = None) -> str:
    now = now or datetime.now()
    ms = now.microsecond // 1000
    return f"{category}-{now.strftime('%Y-%m-%d-%H-%M-%S')}-[{ms:03d}].png"


def save_screenshot(image, category: str, unsorted_dir: Path, now: datetime = None) -> Path:
    folder = unsorted_dir / category
    folder.mkdir(parents=True, exist_ok=True)
    filename = make_filename(category, now)
    path = folder / filename
    # пишем во временный файл и переименовываем: сортировка идёт параллельно и не должна
    # увидеть недописанный PNG
    temp = path.with_suffix(".part")
    image.save(temp, format="PNG")
    os.replace(temp, path)
    return path


def append_screenshot_log(logs_dir: Path, row: dict, now: datetime = None):
    now = now or datetime.now()
    logs_dir.mkdir(parents=True, exist_ok=True)
    log_path = logs_dir / "screenshot_log.csv"
    is_new = not log_path.exists()
    with open(log_path, "a", newline="", encoding="utf-8") as f:
        writer = csv.writer(f, delimiter=";")
        if is_new:
            writer.writerow(SCREENSHOT_LOG_HEADER)
        writer.writerow([
            now.strftime("%Y-%m-%d %H:%M:%S"),
            row.get("category", ""),
            row.get("mode", ""),
            row.get("action", ""),
            row.get("file", ""),
            row.get("status", ""),
            row.get("text", "").replace("\n", " ").replace(";", ","),
        ])
