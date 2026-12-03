"""Общая часть недельного отчёта и отчёта на ранг: прайс, логи, скрины и расчёт баллов."""
import csv
import json
import os
from collections import defaultdict
from datetime import datetime, timedelta
from pathlib import Path
from typing import NamedTuple, Optional

from duty_rules import split_duty_by_shifts

DATE_FORMAT = "%Y-%m-%d %H:%M:%S"
IMAGE_EXT = (".jpg", ".jpeg", ".png")


class Duty(NamedTuple):
    date: datetime
    kind: str                # «ПМ» / «ПМП»
    location: Optional[str]
    link: str
    duration: str            # «ЧЧ:ММ»


class Event(NamedTuple):     # прочее, инструктор, DI
    event: str
    link: str
    points: Optional[int]    # None — взять из прайса
    qty: int = 1


class Mem(NamedTuple):
    event: str
    link: str
    points: Optional[int]
    name: str
    conducted: bool


def data_dir(root: Path) -> Path:
    return root / "Scripts" / "Reporter" / "data"


def load_prices(root: Path) -> dict:
    return json.loads((data_dir(root) / "prices.json").read_text(encoding="utf-8-sig"))


def _int_or_none(text: str):
    return int(text) if text.strip().isdigit() else None


def _parse_duty(row):
    h, m = map(int, row[4].split(":"))  # битую длительность отсеиваем здесь, а не при расчёте
    return Duty(datetime.strptime(row[0], DATE_FORMAT), row[1], row[2] or None, row[3], row[4])


def _parse_event(row):
    datetime.strptime(row[0], DATE_FORMAT)
    return Event(row[1], row[2], _int_or_none(row[3]) if len(row) > 3 else None)


def _parse_di(row):
    """Поле баллов: «25» или «25,3» (база, количество)."""
    datetime.strptime(row[0], DATE_FORMAT)
    parts = row[3].split(",") if len(row) > 3 and row[3].strip() else []
    points = int(parts[0]) if parts and parts[0].isdigit() else None
    qty = int(parts[1]) if len(parts) > 1 and parts[1].isdigit() else 1
    return Event(row[1], row[2], points, qty)


def _parse_mem(row):
    datetime.strptime(row[0], DATE_FORMAT)
    name = row[4].strip() if len(row) > 4 else ""
    conducted = not (len(row) > 5 and row[5].strip().lower() in ("нет", "no", "0", "false"))
    return Mem(row[1], row[2], _int_or_none(row[3]) if len(row) > 3 else None, name, conducted)


PARSERS = {"duty": _parse_duty, "others": _parse_event, "instructor": _parse_event,
           "di": _parse_di, "mem": _parse_mem}


def row_moment(kind: str, row) -> datetime:
    """Когда сделана работа из строки журнала (МСК). Дежурство записывается по окончании,
    а относится к неделе по началу — как скрины и GOV-отчёт."""
    moment = datetime.strptime(row[0], DATE_FORMAT)
    if kind == "duty":
        h, m = map(int, row[4].split(":"))
        moment -= timedelta(hours=h, minutes=m)
    return moment


def load_log(root: Path, kind: str, suffix: str, warnings: list, window=None) -> list:
    """Читает Logs/<kind>_log<suffix>.csv. Нечитаемые строки не молча пропадают, а попадают
    в warnings."""
    path = root / "Logs" / f"{kind}_log{suffix}.csv"
    if not path.exists():
        return []
    with open(path, "r", encoding="utf-8-sig") as f:
        rows = list(csv.reader(f, delimiter=";"))[1:]
    if window is not None:
        window = tuple(moment.replace(tzinfo=None) for moment in window)
    entries, outside = [], 0
    for number, row in enumerate(rows, start=2):
        if not row:
            continue
        try:
            entry = PARSERS[kind](row)
            if window is not None and not window[0] <= row_moment(kind, row) < window[1]:
                outside += 1
                continue
            entries.append(entry)
        except (ValueError, IndexError):
            warnings.append(f"{path.name}, строка {number} не прочитана: {';'.join(row)}")
    if outside:
        warnings.append(f"{path.name}: записей другой недели пропущено — {outside}")
    return entries


def count_screens(root: Path, folder: str) -> dict:
    """{тип: {код: {"day"/"night": шт}}} по отсортированным скринам в папке folder."""
    with open(data_dir(root) / "mapping.csv", "r", encoding="utf-8-sig") as f:
        mapping = {r["name"].strip(): (r["type"].strip(), r["code"].strip()) for r in csv.DictReader(f)}
    base = root / folder
    stats = defaultdict(lambda: defaultdict(lambda: defaultdict(int)))
    for current, _, files in os.walk(base):
        parts = os.path.relpath(current, base).split(os.sep)
        if len(parts) < 2 or parts[0] not in mapping:
            continue
        category, code = mapping[parts[0]]
        shift = "night" if parts[1].lower() == "ночь" else "day"
        # один скрин может лежать и в PNG, и в JPG — считаем по имени без расширения
        shots = {os.path.splitext(name)[0] for name in files
                 if name.lower().endswith(IMAGE_EXT) and not name.lower().endswith(".tmp.png")}
        if shots:
            stats[category][code][shift] += len(shots)
    return stats


def duty_points(duty: Duty, prices: dict):
    """(часы днём, часы ночью, баллы днём, баллы ночью). Ставка — за каждые полчаса."""
    split = split_duty_by_shifts(duty.date, duty.duration)
    day_h, night_h = split["day_hours"], split["night_hours"]
    rates = prices["дежурства"].get(duty.kind, {})
    rates = rates.get(duty.location, rates)
    points_day = int(rates.get("day", 0) * (day_h / 0.5))
    points_night = int(rates.get("night", 0) * (night_h / 0.5))
    return day_h, night_h, points_day, points_night


def mem_points(entry: Mem, prices: dict) -> int:
    """Баллы вручную, иначе цена конкретного мероприятия, иначе цена вида события."""
    if entry.points is not None:
        return entry.points
    table = prices.get("MEM", {})
    default = table.get(entry.event, 0)
    return table.get("Мероприятия", {}).get(entry.name, default) if entry.name else default
