"""GOV-отчёт в новом формате (нумерованная шапка, дежурства по дням, категории «N шт - X$»).

Правила расчёта перенесены из Scripts/Reporter/gov_week_report.py (набор = волны // 2,
трудоустройство/инструктажи/отчёты по ставкам из gov_prices.json, лимиты min/max). Отличия по
решению владельца: дежурства считаются по каждому отдельно, целыми часами вниз, и только
городские (ELSH / Sandy Shores / Paleto Bay) — дежурство ПМП в GOV не входит.
Ставки берутся ТОЛЬКО из gov_prices.json (правятся через «Баллы GOV» в меню)."""
import csv
import json
from collections import defaultdict
from datetime import datetime
from pathlib import Path

DEFAULT_PERSON = "<@ВАШ_DISCORD_ID> Oliver Jagermeister | 50212"
DEFAULT_PINGS = "<@&1334630929263497306>   <@&1365394692484894831> <@&1214392747725815829>"

# событие в di_log -> ключ ставки в gov_prices.json["gov"]["di"]
DI_MAPPING = {
    "Собеседование": "Трудоустройство сотрудника",
    "Рассмотрение электронной заявки на трудоустройство": "Трудоустройство сотрудника",
    "Проведение экзамена (рассмотрение рез-в теста)": "Инструктажи и экзамены",
    "Проверка отчета на повышения IN": "Отчёты на повышение IN",
}
# как категория называется в готовом отчёте
DISPLAY_TITLES = {
    "Проведение набора": "Проведение набора",
    "Трудоустройство сотрудника": "Трудоустройство сотрудника в отдел",
    "Инструктажи и экзамены": "Инструктажи и экзамены",
    "Отчёты на повышение IN": "Проверка отчётности",
}
SECTION_ORDER = ["Проведение набора", "Трудоустройство сотрудника", "Инструктажи и экзамены", "Отчёты на повышение IN"]
LOCATION_SHORT = {"ELSH": "ELSH", "Sandy Shores": "SH", "Paleto Bay": "PB"}


def _load_csv(path: Path):
    if not path.exists():
        return []
    with open(path, "r", encoding="utf-8") as f:
        return list(csv.reader(f, delimiter=";"))[1:]


def _whole_hours(duration: str) -> int:
    h, m = map(int, duration.split(":"))
    return h  # целые часы вниз: минуты дежурства не считаются


def calculate(logs_dir: Path, prices_path: Path):
    """Возвращает (строки дежурств [(дата, место, часы, деньги)], категории [(название, шт, деньги)],
    сумма до лимитов, итог после лимитов, лимиты)."""
    with open(prices_path, "r", encoding="utf-8") as f:
        prices = json.load(f)["gov"]
    di_prices = prices["di"]
    duty_rate = prices["common"]["Активное дежурство (час)"]
    limits = prices["limits"]

    # --- DI: счётчики по событиям (как в старом скрипте: "25,3" -> 3 шт.) ---
    counts = defaultdict(int)
    for row in _load_csv(logs_dir / "di_log_week.csv"):
        try:
            event = row[1]
            count = 1
            if len(row) >= 4 and "," in row[3]:
                _, count_str = row[3].split(",", 1)
                if count_str.isdigit():
                    count = int(count_str)
            counts[event] += count
        except Exception:
            pass

    categories = []  # (ключ ставки, шт, деньги)
    waves = counts.get("Подача гос. волны", 0) // 2
    if waves > 0:
        categories.append(("Проведение набора", waves, waves * di_prices["Проведение набора"]))
    by_title = defaultdict(int)
    for event, title in DI_MAPPING.items():
        if counts.get(event):
            by_title[title] += counts[event]
    for title in SECTION_ORDER[1:]:
        if by_title.get(title):
            categories.append((title, by_title[title], by_title[title] * di_prices[title]))

    # --- дежурства: только городские, каждое отдельно, целые часы вниз ---
    duty_lines = []
    for row in _load_csv(logs_dir / "duty_log_week.csv"):
        try:
            if row[1] != "ПМ" or row[2] not in LOCATION_SHORT:
                continue
            hours = _whole_hours(row[4])
            if hours <= 0:
                continue
            date = datetime.strptime(row[0], "%Y-%m-%d %H:%M:%S").strftime("%d.%m.%y")
            duty_lines.append((date, LOCATION_SHORT[row[2]], hours, hours * duty_rate))
        except Exception:
            pass

    total = sum(m for *_, m in duty_lines) + sum(m for _, _, m in categories)
    final = min(max(total, limits["min"]), limits["max"])
    return duty_lines, categories, total, final, limits


def build(logs_dir: Path, prices_path: Path, number: str, department: str, work_link: str,
          person: str = DEFAULT_PERSON, pings: str = DEFAULT_PINGS) -> str:
    duty_lines, categories, total, final, limits = calculate(logs_dir, prices_path)

    lines = [
        f"1. № {number}",
        f"2. {person}",
        f"3. Отдел: {department}",
        f"4. Проделанная работа: {work_link}",
    ]
    if duty_lines:
        lines += ["", "**Дежурства:**"]
        lines += [f"{date} {place} {hours}ч - {money}$" for date, place, hours, money in duty_lines]
    for title, count, money in categories:
        lines += ["", f"**{DISPLAY_TITLES[title]}:**", f"{count} шт - {money}$"]
    lines += ["", f"5. {final}$", f"6. {pings}"]
    if final != total:
        bound = "минимум" if total < limits["min"] else "максимум"
        lines += ["", f"[служебно, не копировать: сумма до лимитов {total}$, применён {bound} {final}$]"]
    return "\n".join(lines)
