"""Сбор скринов недели для GOV-отчёта в «GOV скрины/Неделя до <суббота>/…»:
* скрины этапов городских дежурств (из папок смен);
* скрины режима «Гос. волна»;
* то, что вручную положено в «Проверка действий дискорд» (по подпапкам видов работ).
Копии сжатые, оригиналы остаются на месте."""
import json
import re
import shutil
import threading
from datetime import datetime
from pathlib import Path

import compress
import departments
import reprimand

DISCORD_FOLDERS = {
    "di": ["Наборы", "Трудоустройство", "Инструктажи и экзамены", "Отчёты IN"],
    "had": ["Проверка состава", "Переклички и брифинги", "Адм. дежурство", "Проверка отчётности"],
}
_IMAGE_EXT = {".png", ".jpg", ".jpeg"}
_STAGE_SHOT = re.compile(r"^\d+-\d\d (Встал|Продолжил|Закончил) ")
_SHIFT_DIR = re.compile(r"^(\d{4}-\d\d-\d\d \d\d-\d\d) (.+)$")
_lock = threading.Lock()


def _images(folder: Path):
    if not folder.is_dir():
        return []
    return sorted(p for p in folder.iterdir() if p.is_file() and p.suffix.lower() in _IMAGE_EXT)


def discord_root(cfg, root: Path) -> Path:
    return root / cfg.get("gov_discord_folder", "Проверка действий дискорд")


def ensure_discord_folders(cfg, root: Path, sections) -> Path:
    base = discord_root(cfg, root)
    for section in sorted(sections):
        for name in DISCORD_FOLDERS.get(section, []):
            (base / name).mkdir(parents=True, exist_ok=True)
    return base


def wave_shots(cfg, unsorted_dir: Path, window) -> list:
    start, end = (moment.replace(tzinfo=None) for moment in window)
    folder = unsorted_dir / departments.SIMPLE_MODES[departments.WAVE_MODE]
    return [p for p in _images(folder) if start <= reprimand.file_time(p) < end]


def _duty_shots(cfg, unsorted_dir: Path, window):
    """[(папка смены, [скрины этапов])] городских смен, начатых на этой неделе."""
    start, end = (moment.replace(tzinfo=None) for moment in window)
    base = unsorted_dir / cfg.get("duty_shift_folder", "Дежурства по сменам")
    result = []
    for folder in sorted(base.iterdir()) if base.is_dir() else []:
        m = _SHIFT_DIR.match(folder.name)
        if not m or not folder.is_dir() or m.group(2) == "ПМП":
            continue
        if start <= datetime.strptime(m.group(1), "%Y-%m-%d %H-%M") < end:
            shots = [p for p in _images(folder) if _STAGE_SHOT.match(p.name)]
            if shots:
                result.append((folder.name, shots))
    return result


def collect(cfg, root: Path, unsorted_dir: Path, logs_dir: Path, window, extra_target=None):
    """Возвращает (папка недели, {"duty": n, "waves": n, "discord": n}, замечания)."""
    quality = cfg.get("copy_jpeg_quality", compress.DEFAULT_QUALITY)
    week = f"Неделя до {window[1]:%Y-%m-%d}"
    week_dir = root / cfg.get("gov_screens_folder", "GOV скрины") / week
    counts, warnings = {"duty": 0, "waves": 0, "discord": 0}, []

    def copy(src, sub, stem=None):
        try:
            compress.save_copy(src, week_dir / sub, quality, stem)
            return True
        except Exception as e:
            warnings.append(f"Не скопирован скрин {src.name}: {e}")
            return False

    with _lock:
        week_dir.mkdir(parents=True, exist_ok=True)
        for shift, shots in _duty_shots(cfg, unsorted_dir, window):
            counts["duty"] += sum(copy(p, Path("Дежурства") / shift) for p in shots)
        counts["waves"] = sum(copy(p, "Гос. волны") for p in wave_shots(cfg, unsorted_dir, window))

        # из Discord: дату по файлу не узнать, поэтому берём всё, что не ушло в другую неделю
        used_path = logs_dir / "gov_discord_used.json"
        try:
            used = json.loads(used_path.read_text(encoding="utf-8"))
        except Exception:
            used = {}
        base = discord_root(cfg, root)
        folders = [base] + sorted(p for p in base.iterdir() if p.is_dir()) if base.is_dir() else []
        for folder in folders:
            sub = "Разное" if folder == base else folder.name
            for p in _images(folder):
                size = p.stat().st_size
                key = f"{sub}/{p.name}/{size}"
                if used.get(key, week) != week:
                    continue
                if copy(p, Path("Discord") / sub, f"{p.stem}_{size}"):
                    used[key] = week
                    counts["discord"] += 1
        if counts["discord"]:
            logs_dir.mkdir(parents=True, exist_ok=True)
            used_path.write_text(json.dumps(used, ensure_ascii=False, indent=0), encoding="utf-8")

        if extra_target is not None:
            try:
                shutil.copytree(week_dir, Path(extra_target) / week, dirs_exist_ok=True)
            except Exception as e:  # диск отключён и т. п. — основная папка уже собрана
                warnings.append(f"В выбранную папку скопировать не удалось: {e}")
    return week_dir, counts, warnings


def summary(counts: dict) -> str:
    return f"дежурства: {counts['duty']}, гос. волны: {counts['waves']}, из Discord: {counts['discord']}"
