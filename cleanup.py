"""Очистка данных: неделя, ранг, несортированные скрины. Ранг и несортированное удаляются
безвозвратно; недельные журналы переносятся в Logs/archive."""
import csv
import re
import shutil
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path

import jsonio
import loglock
import report_data

WEEK_KINDS = ("duty", "others", "instructor", "di", "mem", "had")
_GOV_WEEK = re.compile(r"^Неделя до (\d{4}-\d\d-\d\d)$")


def _delete_file(path: Path):
    try:
        path.unlink()
    except FileNotFoundError:
        pass


def _wipe_and_recreate(path: Path):
    if path.exists():
        shutil.rmtree(path)
    path.mkdir(parents=True, exist_ok=True)


def _write_rows(path: Path, rows):
    temp = path.with_name(path.name + ".part")
    with open(temp, "w", encoding="utf-8", newline="") as f:
        csv.writer(f, delimiter=";").writerows(rows)
    jsonio.replace(temp, path)


def _read_rows(path: Path):
    with open(path, "r", encoding="utf-8-sig", newline="") as f:
        return list(csv.reader(f, delimiter=";"))


def _archive_log(logs: Path, kind: str, end: datetime):
    """Переносит строки раньше конца недели в архив; более новые и нечитаемые остаются."""
    path = logs / f"{kind}_log_week.csv"
    if not path.exists():
        return
    rows = _read_rows(path)
    if not rows:
        return
    header, old, keep = rows[0], [], []
    for row in rows[1:]:
        if not row:
            continue
        try:
            (old if report_data.row_moment(kind, row) < end else keep).append(row)
        except (ValueError, IndexError):
            keep.append(row)
    if not old:
        return
    archive = logs / "archive" / f"{end:%Y-%m-%d}" / path.name
    archive.parent.mkdir(parents=True, exist_ok=True)
    existing = _read_rows(archive) if archive.exists() else []
    # если прошлая очистка оборвалась после записи архива, те же строки второй раз не добавляем
    already = Counter(tuple(row) for row in existing[1:])
    fresh = []
    for row in old:
        if already[tuple(row)] > 0:
            already[tuple(row)] -= 1
        else:
            fresh.append(row)
    _write_rows(archive, (existing or [header]) + fresh)
    if keep:
        _write_rows(path, [header] + keep)
    else:
        path.unlink()


def delete_week(root: Path, window_end: datetime, gov_screens_folder: str = "GOV скрины", now=None):
    """Закрывает недели до window_end (МСК): чистит «Недельник» и GOV-скрины этих недель,
    а строки журналов переносит в Logs/archive. Всё более новое не трогает."""
    msk = timezone(timedelta(hours=3))
    if window_end.replace(tzinfo=window_end.tzinfo or msk) > (now or datetime.now(msk)):
        raise ValueError(f"Неделя до {window_end:%d.%m.%Y %H:%M} МСК ещё не закрыта — удалять рано")
    end = window_end.replace(tzinfo=None)
    # сначала папки: если файл занят и удаление сорвётся, журналы останутся на месте
    _wipe_and_recreate(root / "Недельник")
    gov_dir = root / gov_screens_folder
    if gov_dir.exists():
        for folder in gov_dir.iterdir():
            m = _GOV_WEEK.match(folder.name)
            if m and folder.is_dir() and m.group(1) <= f"{end:%Y-%m-%d}":
                shutil.rmtree(folder)
    _delete_file(root / "Scripts" / "Sorting" / "sorting_log.txt")
    with loglock.LOCK:
        for kind in WEEK_KINDS:
            _archive_log(root / "Logs", kind, end)


def delete_rank(root: Path):
    _delete_file(root / "Scripts" / "Sorting_Rank" / "sorting_log.txt")
    for name in ["duty_log.csv", "others_log.csv", "di_log.csv", "mem_log.csv"]:
        _delete_file(root / "Logs" / name)
    _wipe_and_recreate(root / "Повышение")


def delete_unsorting(root: Path):
    _wipe_and_recreate(root / "Не обработанные скрины")
