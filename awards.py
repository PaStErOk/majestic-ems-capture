"""Грамота имени Гиппократа и медаль «Спаситель жизней»: сбор скринов ПМП и текст запроса.
Минимумы настраиваются в config.json -> "awards"."""
import json
import re
from datetime import datetime
from pathlib import Path

import compress
import reprimand

GRAMOTA, MEDAL = "gramota", "medal"
TITLES = {GRAMOTA: "Грамоты имени Гиппократа", MEDAL: "Медали Спаситель жизней"}
FOLDERS = {GRAMOTA: "Грамота Гиппократа", MEDAL: "Медаль Спаситель жизней"}
DEFAULTS = {"min_pmp": 20, "min_tenure": 10, "folders": ["ПМП", "ПМП с интерном"],
            "roles": []}  # ID ролей для пинга задаются в config.local.json


def settings(cfg: dict) -> dict:
    return {**DEFAULTS, **cfg.get("awards", {})}


def collect(cfg: dict, unsorted_dir: Path, out_root: Path, used_path: Path, kind: str, number: str):
    """Копирует нужное число самых старых скринов ПМП в «Награды/<награда> № N» и запоминает их,
    чтобы в следующий запрос той же награды они не попали. Возвращает (папка, скопировано,
    есть ли скрин планшета). Если скринов не хватает — ValueError, ничего не копируется."""
    options = settings(cfg)
    need = int(options["min_pmp"])
    try:
        used = json.loads(used_path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        used = {}
    taken = used.get(kind, {})
    found = []
    for folder in options["folders"]:
        items, _ = reprimand.collect(unsorted_dir, folder, datetime.min.replace(year=2000), taken, str(number))
        found += [(moment, path, folder) for moment, path in items]
    found.sort(key=lambda item: (item[0], item[1].name))
    if len(found) < need:
        raise ValueError(f"Скринов ПМП пока {len(found)} из {need}")
    out_dir = out_root / f"{FOLDERS[kind]} № {number}"
    for _, path, folder in found[:need]:
        compress.save_copy(path, out_dir, cfg.get("copy_jpeg_quality", compress.DEFAULT_QUALITY))
        taken[f"{folder}/{path.name}"] = str(number)
    tablets = sorted((unsorted_dir / cfg.get("tablet_folder", "Скрин планшета")).glob("*.png"),
                     key=reprimand.file_time)
    if tablets:
        compress.save_copy(tablets[-1], out_dir, cfg.get("copy_jpeg_quality", compress.DEFAULT_QUALITY))
    used[kind] = taken
    used_path.parent.mkdir(parents=True, exist_ok=True)
    used_path.write_text(json.dumps(used, ensure_ascii=False, indent=0), encoding="utf-8")
    return out_dir, need, bool(tablets)


def build_text(cfg: dict, kind: str, number: str, user_id: str, identity: str, position: str,
               link: str, tenure: str = "") -> str:
    """identity — «Имя Фамилия | ID-карты». Для грамоты проверяется выслуга."""
    options = settings(cfg)
    if not (number and user_id and position and link):
        raise ValueError("Заполни номер, Discord ID, должность и ссылку")
    if not options["roles"]:
        raise ValueError("Не заданы ID ролей: Меню → Мой профиль → Грамота и медаль")
    lines = [f"1. Запрос на получение {TITLES[kind]} № {number}",
             "2. " + " | ".join(x for x in (f"<@{user_id}>", identity) if x),
             f"3. {position}", f"4. {link}"]
    if kind == GRAMOTA:
        match = re.match(r"\s*(\d+)", tenure)
        if not match:
            raise ValueError("Укажи выслугу лет числом")
        if int(match.group(1)) < int(options["min_tenure"]):
            raise ValueError(f"Выслуга меньше минимальной ({options['min_tenure']})")
        lines.append(f"5. {match.group(1)} лет")
    roles = " ".join(f"<@&{role}>" for role in options["roles"])
    lines.append(f"{len(lines) + 1}. {roles}")
    return "\n".join(lines)
