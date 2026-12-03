"""GOV-отчёт на выплату по шаблону матрицы выплат: по каждой работе — количество, ссылка и сумма.

* неделя закрывается в субботу в 20:00 МСК; записи вне выбранной недели в отчёт не идут;
* дежурства — только в холлах ELSH / Sandy Shores / Paleto Bay (не ПМП), каждое отдельно,
  только полные часы; минуты не округляются и между дежурствами не суммируются;
* набор = пара гос. волн; трудоустройство — одна выплата на кандидата (по статику, если указан);
* количества берутся из журналов, но их можно задать вручную; меньше минимума — отчёта нет;
* ставки и лимиты — в gov_prices.json (правятся через «Баллы GOV» в меню).
Всё, что стоит перепроверить перед отправкой, возвращается списком замечаний, а не в тексте."""
import csv
import json
import re
from collections import defaultdict
from datetime import datetime, timedelta
from pathlib import Path

DEFAULT_PERSON = "<@ВАШ_DISCORD_ID> Имя Фамилия | 00000"
DEFAULT_PINGS = "<@&ID_РОЛИ_1> <@&ID_РОЛИ_2> <@&ID_РОЛИ_3>"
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

# строки окна отчёта: (ключ, подпись, раздел). Количество и ссылку можно задать вручную.
FIELDS = [
    ("duty", "Дежурства в холле, часов", None),
    ("recruit", "Наборы (пара гос. волн)", "di"),
    ("hire", "Трудоустроено человек", "di"),
    ("training", "Инструктажи, лекции, экзамены", "di"),
    ("reports", "Отчёты на повышение IN", "di"),
    ("had_check", "Проверки состава на выезде", "had"),
    ("had_radio", "Переклички/брифинги (от 5 запросов)", "had"),
    ("had_duty", "Адм. дежурство в больнице, часов", "had"),
    ("had_review", "Проверки отчётности", "had"),
]


class BelowMinimum(ValueError):
    pass


def below_minimum_message(total, minimum) -> str:
    return f"Минимальная норма в {money(minimum)} не достигнута (набрано {money(total)})"


def money(value) -> str:
    return f"{int(value):,}".replace(",", ".") + "$"


def _rows(path: Path):
    if not path.exists():
        return []
    with open(path, "r", encoding="utf-8-sig") as f:
        return [row for row in list(csv.reader(f, delimiter=";"))[1:] if row]


def _naive_window(window):
    return None if window is None else tuple(moment.replace(tzinfo=None) for moment in window)


def _in_week(moment, window):
    return window is None or window[0] <= moment < window[1]


def _count_logs(logs_dir: Path, window):
    """Что набралось по журналам за неделю: (количества по ключам, строки дежурств, замечания)."""
    window = _naive_window(window)
    warnings, outside = [], 0
    qty = {key: 0 for key, _, _ in FIELDS}

    # --- дежурства ---
    duty_details = []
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
        qty["duty"] += h
        duty_details.append(f"{label} — {h} ч.")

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
    qty["recruit"] = counts[WAVE_EVENT] // 2
    if counts[WAVE_EVENT] % 2:
        warnings.append("В журнале DI осталась одна гос. волна без пары")
    qty["hire"] = len(candidates) + anonymous
    qty["training"] = sum(counts[e] for e in TRAINING_EVENTS)
    qty["reports"] = sum(counts[e] for e in REPORT_EVENTS)

    # --- HAD ---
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
        qty[HAD_PAYMENTS[event][0]] += amount if event == HAD_ADMIN_DUTY else 1

    if outside:
        warnings.append(f"Записей из другой недели пропущено: {outside}")
    return qty, duty_details, warnings


def logged_waves(logs_dir: Path, window=None) -> int:
    """Сколько гос. волн записано в журнале DI за неделю."""
    window = _naive_window(window)
    total = 0
    for row in _rows(logs_dir / "di_log_week.csv"):
        try:
            if row[1] != WAVE_EVENT or not _in_week(datetime.strptime(row[0], DATE_FORMAT), window):
                continue
        except (ValueError, IndexError):
            continue
        parts = row[3].split(",") if len(row) > 3 else []
        total += int(parts[1]) if len(parts) > 1 and parts[1].isdigit() else 1
    return total


def auto_quantities(logs_dir: Path, window=None) -> dict:
    return _count_logs(logs_dir, window)[0]


def load_prices(prices_path: Path) -> dict:
    return json.loads(Path(prices_path).read_text(encoding="utf-8-sig"))["gov"]


def make_items(prices: dict, qty: dict, duty_details=()):
    """Строки отчёта по количествам. Работа — словарь {key, title, money, details}."""
    di, had = prices["di"], prices.get("had", {})
    table = {
        "duty": ("Активное дежурство в холле ({n} ч.)", prices["common"]["Активное дежурство (час)"]),
        "recruit": ("Проведение набора ({waves} гос. волны)", di["Проведение набора"]),
        "hire": ("Трудоустройство сотрудника в отдел ({n} чел.)", di["Трудоустройство сотрудника"]),
        "training": ("Проведение инструктажей, лекций и экзаменов ({n})", di["Инструктажи и экзамены"]),
        "reports": ("Рассмотрение отчётов на повышение от интернов ({n})", di["Отчёты на повышение IN"]),
    }
    for event, (key, price_key, default) in HAD_PAYMENTS.items():
        unit = " ч." if event == HAD_ADMIN_DUTY else ""
        table[key] = (event + " ({n}" + unit + ")", had.get(price_key, default))
    items = []
    for key, _, _ in FIELDS:
        n = qty.get(key, 0)
        if n > 0:
            title, rate = table[key]
            items.append({"key": key, "title": title.format(n=n, waves=n * 2), "money": n * rate,
                          "details": list(duty_details) if key == "duty" else []})
    return items


def calculate(logs_dir: Path, prices_path: Path, window=None, quantities=None):
    """Возвращает (работы, сумма, итог с учётом максимума, замечания). quantities — количества,
    заданные вручную; без них всё берётся из журналов."""
    prices = load_prices(prices_path)
    auto, details, warnings = _count_logs(logs_dir, window)
    qty = auto if quantities is None else quantities
    if qty.get("duty", 0) != auto["duty"]:
        details = []  # часы поправлены вручную — список смен из журнала уже не совпадает
        warnings.append(f"Часы дежурств указаны вручную: {qty.get('duty', 0)} (по журналу {auto['duty']})")
    items = make_items(prices, qty, details)
    total = sum(item["money"] for item in items)
    maximum = prices["limits"]["max"]
    final = min(total, maximum)
    if total > maximum:
        warnings.append(f"Сумма работ {money(total)} больше максимальной: указано {money(final)}")
    return items, total, final, warnings


def build(logs_dir: Path, prices_path: Path, number: str, department: str, links: dict,
          person: str = DEFAULT_PERSON, pings: str = DEFAULT_PINGS, window=None, quantities=None):
    """links — {"default": общая ссылка, ключ работы: своя ссылка}. Возвращает (текст, замечания).
    Если сумма меньше минимальной, отчёт не формируется (BelowMinimum)."""
    items, total, final, warnings = calculate(logs_dir, prices_path, window, quantities)
    minimum = load_prices(prices_path)["limits"]["min"]
    if total < minimum:
        raise BelowMinimum(below_minimum_message(total, minimum))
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
