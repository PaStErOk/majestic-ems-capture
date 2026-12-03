"""Чтение и запись JSON: читаем и с BOM (Блокнот), пишем через временный файл, чтобы сбой
посреди записи не оставил битый файл."""
import json
import os
from pathlib import Path


def read_json(path: Path):
    with open(path, "r", encoding="utf-8-sig") as f:
        return json.load(f)


def write_json(path: Path, data, indent=2):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + ".part")
    with open(temp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=indent)
    os.replace(temp, path)
