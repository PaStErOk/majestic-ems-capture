"""GOV-отчёт на выплату по шаблону матрицы выплат: по каждой работе — количество, ссылка и сумма.

* неделя закрывается в субботу в 20:00 МСК; записи вне выбранной недели в отчёт не идут;
* дежурства — только в холлах ELSH / Sandy Shores / Paleto Bay (не ПМП), каждое отдельно,
  только полные часы; минуты не округляются и между дежурствами не суммируются;
* набор = пара гос. волн; трудоустройство — одна выплата на кандидата (по статику);
* ставки и лимиты — в gov_prices.json (правятся через «Баллы GOV» в меню).
Всё, что стоит перепроверить перед отправкой, возвращается списком замечаний, а не в тексте."""
import csv
import json
import re
from collections import defaultdict
from datetime import datetime, timedelta
from pathlib import Path

DEFAULT_PERSON = "<@ВАШ_DISCORD_ID> Oliver Jagermeister | 50212"
DEFAULT_PINGS = "<@&1334630929263497306>   <@&1365394692484894831> <@&1214392747725815829>"
DATE_FORMAT = "%Y-%m-%d %H:%M:%S"

LOCATION_SHORT = {"ELSH": "ELSH", "Sandy Shores": "SH", "Paleto Bay": "PB"}
WAVE_EVENT = "Подача гос. волны"
HIRE_EVENTS = ("Собеседование", "Рассмотрение электронной заявки на трудоустройство")
TRAINING_EVENTS = ("Проведение инструктажа", "Проведение экзамена (рассмотрение рез-в теста)")
REPORT_EVENTS = ("Проверка отчета на повышения IN",)

# выплаты HAD: событие -> (ключ ссылки, ключ ставки в gov_prices.json["gov"]["had"], ставка по умолчанию)
HAD_ADMIN_DUTY = "Административное дежурство в больнице"
HAD_RADIO = "Проверка рации (переклички), брифинги"
HAD_PAYMENTS = {
    "Проверка состава на выезде": ("had_check", "Проверка состава на выезде", 7500),
    HAD_RADIO: ("had_radio", "Переклички и брифинги", 7000),
    HAD_ADMIN_DUTY: ("had_duty", "Административное дежурство (час)", 10000),
    "Проверка отчётности (брифинги, взыскания)": ("had_review", "Проверка отчётности", 5000),
}

# поля ссылок в окне отчёта; пустое поле — берётся общая ссылка
LINK_FIELDS = [
    ("duty", "Дежурства"), ("recruit", "Наборы"), ("hire", "Трудоустройство"),
    ("training", "Инструктажи и экзамены"), ("reports", "Отчёты IN"),
]
HAD_LINK_FIELDS = [
    ("had_check", "HAD: проверка состава"), ("had_radio", "HAD: переклички"),
    ("had_duty", "HAD: адм. дежурство"), ("had_review", "HAD: отчётность"),
]


def money(value) -> str:
    return f"{int(value):,}".replace(",", ".") + "$"


def _rows(path: Path):
    if not path.exists():
        return []
    with open(path, "r", encoding="utf-8") as f:
        return [row for row in list(csv.reader(f, delimiter=";"))[1:] if row]


def _naive_window(window):
    return None if window is None else tuple(moment.replace(tzinfo=None) for moment in window)


def _in_week(moment, window):
    return window is None or window[0] <= moment < window[1]


def calculate(logs_dir: Path, prices_path: Path, window=None):
    """Возвращает (работы, сумма до лимитов, итог, замечания). Работа — словарь
    {key, title, money, details}."""
    prices = json.loads(Path(prices_path).read_text(encoding="utf-8"))["gov"]
    di, limits = prices["di"], prices["limits"]
    window = _naive_window(window)
    warnings, items, outside = [], [], 0

    def add(key, title, amount, details=()):
        items.append({"key": key, "title": title, "money": amount, "details": list(details)})

    # --- дежурства ---
    duty_rate = prices["common"]["Активное дежурство (час)"]
    duty_details, duty_hours = [], 0
    for row in _rows(logs_dir / "duty_log_week.csv"):
        try:
            if row[1] != "ПМ" or row[2] not in LOCATION_SHORT:
                continue
            end = datetime.strptime(row[0], DATE_FORMAT)
            h, m = map(int, row[4].split(":"))
        except (ValueError, IndexError):
            warnings.append(f"Не прочитана строка дежурства: {';'.join(row)}")
            continue
        start = end - timedelta(hours=h, minutes=m)  # неделя определяется по началу смены
        if not _in_week(start, window):
            outside += 1
            continue
        label = f"{start:%d.%m.%y} {LOCATION_SHORT[row[2]]}"
        if len(row) > 5 and row[5].strip():
            warnings.append(f"Дежурство {label}: перерыв между скринами больше нормы ({row[5].strip()})")
        if h <= 0:
            warnings.append(f"Дежурство {label} ({row[4]}) короче часа — в выплату не вошло")
            continue
        duty_hours += h
        duty_details.append(f"{label} — {h} ч.")
    if duty_hours:
        add("duty", f"Активное дежурство в холле ({duty_hours} ч.)", duty_hours * duty_rate, duty_details)

    # --- DI ---
    counts, candidates, anonymous = defaultdict(int), set(), 0
    for row in _rows(logs_dir / "di_log_week.csv"):
        try:
            moment = datetime.strptime(row[0], DATE_FORMAT)
            event = row[1]
        except (ValueError, IndexError):
            warnings.append(f"Не прочитана строка DI: {';'.join(row)}")
            continue
        if not _in_week(moment, window):
            outside += 1
            continue
        parts = row[3].split(",") if len(row) > 3 else []
        counts[event] += int(parts[1]) if len(parts) > 1 and parts[1].isdigit() else 1
        if event in HIRE_EVENTS:
            candidate = row[4].strip() if len(row) > 4 else ""
            if candidate:
                candidates.add(candidate)
            else:
                anonymous += 1

    packs = counts[WAVE_EVENT] // 2
    if packs:
        add("recruit", f"Проведение набора ({packs * 2} гос. волны)", packs * di["Проведение набора"])
    if counts[WAVE_EVENT] % 2:
        warnings.append("Осталась одна гос. волна без пары — в набор не вошла")
    hired = len(candidates) + anonymous
    if hired:
        add("hire", f"Трудоустройство сотрудника в отдел ({hired} чел.)",
            hired * di["Трудоустройство сотрудника"])
    if anonymous:
        warnings.append(f"Трудоустройство без статика кандидата: {anonymous} — проверьте, нет ли повторов")
    for key, title, events, price in (
            ("training", "Проведение инструктажей, лекций и экзаменов", TRAINING_EVENTS, "Инструктажи и экзамены"),
            ("reports", "Рассмотрение отчётов на повышение от интернов", REPORT_EVENTS, "Отчёты на повышение IN")):
        count = sum(counts[e] for e in events)
        if count:
            add(key, f"{title} ({count})", count * di[price])

    # --- HAD ---
    had = defaultdict(int)
    for row in _rows(logs_dir / "had_log_week.csv"):
        try:
            moment = datetime.strptime(row[0], DATE_FORMAT)
            event, amount = row[1], int(row[3])
            if event not in HAD_PAYMENTS:
                raise ValueError(event)
        except (ValueError, IndexError):
            warnings.append(f"Не прочитана строка HAD: {';'.join(row)}")
            continue
        if not _in_week(moment, window):
            outside += 1
            continue
        had[event] += amount if event == HAD_ADMIN_DUTY else 1
    for event, (key, price_key, default) in HAD_PAYMENTS.items():
        if had[event]:
            unit = " ч." if event == HAD_ADMIN_DUTY else ""
            add(key, f"{event} ({had[event]}{unit})", had[event] * prices.get("had", {}).get(price_key, default))

    if outside:
        warnings.append(f"Записей из другой недели пропущено: {outside}")
    total = sum(item["money"] for item in items)
    final = min(max(total, limits["min"]), limits["max"])
    if total < limits["min"]:
        warnings.append(f"Сумма работ {money(total)} меньше минимальной: в отчёте указан минимум "
                        f"{money(final)}. Проверьте, стоит ли подавать")
    elif total > limits["max"]:
        warnings.append(f"Сумма работ {money(total)} больше максимальной: указано {money(final)}")
    return items, total, final, warnings


def build(logs_dir: Path, prices_path: Path, number: str, department: str, links: dict,
          person: str = DEFAULT_PERSON, pings: str = DEFAULT_PINGS, window=None):
    """links — {"default": общая ссылка, ключ работы: своя ссылка}. Возвращает (текст, замечания)."""
    items, _, final, warnings = calculate(logs_dir, prices_path, window)
    person = re.sub(r"^(<@!?[^>]*>)\s*(?!\|)(?=\S)", r"\1 | ", person.strip())
    lines = [f"1. № {number}", f"2. {person}", f"3. Отдел: {department}", "4. Проделанная работа:"]
    for item in items:
        link = links.get(item["key"]) or links.get("default", "")
        if not link:
            warnings.append(f"Нет ссылки на скрины: {item['title']}")
        lines.append(" — ".join(x for x in (item["title"], link, money(item["money"])) if x))
        lines += [f"   {detail}" for detail in item["details"]]
    lines += [f"5. Итого: {money(final)}", f"6. {pings}"]
    text = "\n".join(lines)
    if len(text) > 2000:
        warnings.append(f"Отчёт длиннее 2000 символов ({len(text)}) — может не поместиться в одно сообщение Discord")
    return text, warnings
