"""Общая часть недельного отчёта и отчёта на ранг: прайс, логи, скрины и расчёт баллов."""
import csv
import json
import os
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from typing import NamedTuple, Optional

from duty_rules import split_duty_by_shifts

DATE_FORMAT = "%Y-%m-%d %H:%M:%S"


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
    return json.loads((data_dir(root) / "prices.json").read_text(encoding="utf-8"))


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


def load_log(root: Path, kind: str, suffix: str, warnings: list) -> list:
    """Читает Logs/<kind>_log<suffix>.csv. Нечитаемые строки не молча пропадают, а попадают
    в warnings."""
    path = root / "Logs" / f"{kind}_log{suffix}.csv"
    if not path.exists():
        return []
    with open(path, "r", encoding="utf-8") as f:
        rows = list(csv.reader(f, delimiter=";"))[1:]
    entries = []
    for number, row in enumerate(rows, start=2):
        if not row:
            continue
        try:
            entries.append(PARSERS[kind](row))
        except (ValueError, IndexError):
            warnings.append(f"{path.name}, строка {number} не прочитана: {';'.join(row)}")
    return entries


def count_screens(root: Path, folder: str) -> dict:
    """{тип: {код: {"day"/"night": шт}}} по отсортированным скринам в папке folder."""
    with open(data_dir(root) / "mapping.csv", "r", encoding="utf-8") as f:
        mapping = {r["name"].strip(): (r["type"].strip(), r["code"].strip()) for r in csv.DictReader(f)}
    base = root / folder
    stats = defaultdict(lambda: defaultdict(lambda: defaultdict(int)))
    for current, _, files in os.walk(base):
        parts = os.path.relpath(current, base).split(os.sep)
        if len(parts) < 2 or parts[0] not in mapping:
            continue
        category, code = mapping[parts[0]]
        shift = "night" if parts[1].lower() == "ночь" else "day"
        for name in files:
            if name.lower().endswith(".jpg"):
                stats[category][code][shift] += 1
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
