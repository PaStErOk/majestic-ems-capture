"""Сбор скринов для закрытия выговора: берёт скрины из папок категорий начиная с заданных
даты и времени (по МСК, как в недельнике), считает по каждой категории «есть из нормы» и копирует нужное количество
в отдельную папку «Выговор от …» (оригиналы не трогаем)."""
import json
import re
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from tzlocal import get_localzone

import compress

# в имени файла время съёмки записано до миллисекунд: «Категория-2026-11-10-18-06-05-[105].png»
_NAME_TS = re.compile(r"-(\d{4})-(\d{2})-(\d{2})-(\d{2})-(\d{2})-(\d{2})-\[\d{3}\]")
_IMAGE_EXT = {".png", ".jpg", ".jpeg"}
_DATE_FORMATS = ("%d.%m.%Y %H:%M:%S", "%d.%m.%Y %H:%M", "%d.%m.%Y",
                 "%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d")


def parse_since(text: str) -> datetime:
    text = " ".join(text.split())
    for fmt in _DATE_FORMATS:
        try:
            return datetime.strptime(text, fmt)
        except ValueError:
            continue
    raise ValueError("Не понял дату. Формат: 10.11.2026 18:00")


def file_time(path: Path) -> datetime:
    """Время съёмки по МСК (без tzinfo): имя файла хранит локальное время ПК, пересчитываем."""
    m = _NAME_TS.search(path.name)
    local = datetime(*(int(g) for g in m.groups())) if m else datetime.fromtimestamp(path.stat().st_mtime)
    return local.replace(tzinfo=get_localzone()).astimezone(ZoneInfo("Europe/Moscow")).replace(tzinfo=None)


def _images(folder: Path):
    return [p for p in folder.iterdir() if p.is_file() and p.suffix.lower() in _IMAGE_EXT]


def list_groups(unsorted_dir: Path, skip=(), groups_cfg=None):
    """Группы для выговора: [(название, [папки], файлов всего)]. Группы из groups_cfg
    («Таблетки» = город + Палето + Сэнди и т. п.) идут первыми; остальные папки с файлами —
    каждая сама по себе. Служебные папки (skip) не берём, пустые группы не показываем."""
    if not unsorted_dir.exists():
        return []
    counts = {p.name: len(_images(p)) for p in unsorted_dir.iterdir() if p.is_dir() and p.name not in skip}
    result, taken = [], set()
    for name, folders in (groups_cfg or {}).items():
        present = [f for f in folders if counts.get(f)]
        taken.update(folders)
        if present:
            result.append((name, present, sum(counts[f] for f in present)))
    for folder in sorted(counts):
        if folder not in taken and counts[folder]:
            result.append((folder, [folder], counts[folder]))
    return result


def load_used(used_path: Path) -> dict:
    try:
        return json.loads(used_path.read_text(encoding="utf-8"))
    except Exception:
        return {}


def collect(unsorted_dir: Path, category: str, since: datetime, used=None, run_key=""):
    """Скрины категории не раньше since, от старых к новым: ([(время, путь)], сколько пропущено).
    Скрины, уже ушедшие в ДРУГУЮ сборку выговора (used: «категория/файл» -> ключ сборки), не берём;
    свои же, собранные этим запуском раньше, остаются — их досчитывают при повторном запуске."""
    folder = unsorted_dir / category
    if not folder.exists():
        return [], 0
    used = used or {}
    found, skipped = [], 0
    for p in _images(folder):
        t = file_time(p)
        if t < since:
            continue
        if used.get(f"{category}/{p.name}", run_key) != run_key:
            skipped += 1
            continue
        found.append((t, p))
    return sorted(found), skipped


def run(unsorted_dir: Path, out_root: Path, since: datetime, norms: dict, used_path: Path, groups: dict,
        quality=compress.DEFAULT_QUALITY):
    """norms: {группа: сколько нужно}; groups: {группа: [папки]}. По каждой группе берёт скрины
    всех её папок после since (от старых к новым), считает «есть из нормы» и копирует первые norm
    в «Выговор от <дата>/<группа>» (сжатыми JPEG, см. compress.py; quality=0 — без сжатия). Скопированные запоминаются как использованные для этого
    выговора (в другие выговоры они не пойдут; в недельнике оригиналы работают как раньше).
    Возвращает (текст отчёта, путь к «Итог.txt»)."""
    run_key = since.strftime("%Y-%m-%d %H:%M")
    used = load_used(used_path)
    out_dir = out_root / f"Выговор от {since.strftime('%Y-%m-%d %H-%M')}"
    out_dir.mkdir(parents=True, exist_ok=True)

    lines = [f"Скрины для выговора — начиная с {since.strftime('%d.%m.%Y %H:%M')} (МСК)", ""]
    missing_total = 0
    for group, need in norms.items():
        folders = groups.get(group, [group])
        items, skipped, per_folder = [], 0, {}
        for folder in folders:
            found, skip_n = collect(unsorted_dir, folder, since, used, run_key)
            skipped += skip_n
            per_folder[folder] = len(found)
            items += [(t, p, folder) for t, p in found]
        items.sort(key=lambda x: (x[0], x[1].name))
        have = len(items)
        chosen = items[:need]
        if chosen:
            target = out_dir / group
            for _, src, folder in chosen:
                compress.save_copy(src, target, quality)
                used[f"{folder}/{src.name}"] = run_key
        parts = f" [{', '.join(f'{f}: {n}' for f, n in per_folder.items())}]" if len(folders) > 1 else ""
        skip_note = f" (уже использованы в другом выговоре: {skipped})" if skipped else ""
        if have >= need:
            extra = f" (лишних: {have - need}, не копировались)" if have > need else ""
            lines.append(f"✅ {group}: {have} из {need} — норма выполнена{extra}{parts}{skip_note}")
        else:
            missing_total += need - have
            lines.append(f"❌ {group}: {have} из {need} — не хватает {need - have}{parts}{skip_note}")

    used_path.parent.mkdir(parents=True, exist_ok=True)
    used_path.write_text(json.dumps(used, ensure_ascii=False, indent=0), encoding="utf-8")

    lines.append("")
    lines.append("Всё собрано — выговор можно закрывать." if missing_total == 0
                 else f"Не хватает ещё {missing_total} скрин(ов).")
    lines.append(f"Копии: {out_dir}")
    text = "\n".join(lines)
    summary = out_dir / "Итог.txt"
    summary.write_text(text, encoding="utf-8")
    return text, summary
