import os
import csv
import json
from datetime import datetime, timedelta
from collections import defaultdict
from pathlib import Path

# === НАСТРОЙКИ ПУТЕЙ ===
CURRENT_DIR = Path(__file__).resolve().parent
BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.path.join(BASE_DIR, "Reporter", "data")
LOGS_DIR = os.path.join(CURRENT_DIR.parents[1], "Logs")
WEEK_DIR = os.path.join(CURRENT_DIR.parents[1], "Недельник")
REPORTS_DIR = os.path.join(CURRENT_DIR.parents[1], "reports")

# === АВТОСОЗДАНИЕ ПАПКИ REPORTS ===
os.makedirs(REPORTS_DIR, exist_ok=True)

# === НАСТРОЙКИ ЛОГОВ ===
USE_LOGS = {
    "duty": "duty_log_week.csv",
    "others": "others_log_week.csv",
    "instructor": "instructor_log_week.csv",
    "di": "di_log_week.csv",
    "mem": "mem_log_week.csv"
}

# === ОТДЕЛЫ ДЛЯ ОТЧЁТА ===
# Панель передаёт выбранные отделы через REPORT_DEPARTMENTS (pm,di,vvk,mem).
# Не задано — считаем всё, как раньше. "Прочее" входит в отчёт всегда.
_depts_env = os.environ.get("REPORT_DEPARTMENTS")
DEPTS = set(_depts_env.split(",")) if _depts_env else {"pm", "di", "vvk", "mem"}

# === ВСПОМОГАТЕЛЬНЫЕ ФУНКЦИИ ===
def load_json(path):
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)

def load_csv(path):
    with open(path, "r", encoding="utf-8") as f:
        return list(csv.reader(f, delimiter=";"))

def determine_day_or_night(dt):
    """Определяет день или ночь по расписанию"""
    weekday = dt.weekday()  # 0 - понедельник
    hour = dt.hour
    if weekday < 5:  # Пн–Пт
        return "day" if 10 <= hour < 20 else "night"
    else:  # Сб–Вс
        return "day" if 12 <= hour < 20 else "night"

def parse_time_to_hours(time_str):
    """Преобразует формат 01:30 в 1.5"""
    h, m = map(int, time_str.split(":"))
    return h + m / 60

# === НОВАЯ ФУНКЦИЯ: РАЗДЕЛЕНИЕ ДЕЖУРСТВА НА ДЕНЬ/НОЧЬ ===
def split_duty_by_shifts(end_time, duration_str):
    """Разделяет дежурство по дневной и ночной смене"""
    h, m = map(int, duration_str.split(":"))
    duration = timedelta(hours=h, minutes=m)
    start_time = end_time - duration

    def is_weekend(dt):
        return dt.weekday() >= 5

    def day_bounds(dt):
        if is_weekend(dt):
            return dt.replace(hour=12, minute=0, second=0), dt.replace(hour=20, minute=0, second=0)
        else:
            return dt.replace(hour=10, minute=0, second=0), dt.replace(hour=20, minute=0, second=0)

    step = timedelta(minutes=5)
    day_minutes = 0
    night_minutes = 0
    current = start_time

    while current < end_time:
        d_start, d_end = day_bounds(current)
        if d_start <= current < d_end:
            day_minutes += 5
        else:
            night_minutes += 5
        current += step

    day_hours = round(day_minutes / 60, 2)
    night_hours = round(night_minutes / 60, 2)

    # Коррекция "менее 20 мин — прибавляем соседней смене"
    if 0 < day_hours < 0.33:
        night_hours += day_hours
        day_hours = 0
    elif 0 < night_hours < 0.33:
        day_hours += night_hours
        night_hours = 0

    def round_to_half(x):
        return round(x * 2) / 2

    return {
        "day_hours": round_to_half(day_hours),
        "night_hours": round_to_half(night_hours)
    }

def bp(points, template=" ({} б.)"):
    """Баллы в тексте только если они не нулевые: ноль не пишем, но сама строка остаётся."""
    return template.format(points) if points else ""


def head(title, points):
    return f"{title} (всего {points} б.):" if points else f"{title}:"


def item_line(price_text, link):
    """Строка списка: «- 30 б. — ссылка»; без баллов — «- ссылка»; без ссылки — без висячего « — »."""
    pieces = [x for x in (price_text, link) if x]
    return "- " + " — ".join(pieces) if pieces else "- (без ссылки)"


def hours_to_str(hours):
    """Преобразует часы (например 1.5) в строку формата ЧЧ:ММ"""
    h = int(hours)
    m = int(round((hours - h) * 60))
    return f"{h:02}:{m:02}"


# === ЗАГРУЗКА ДАННЫХ ===
prices_path = os.path.join(DATA_DIR, "prices.json")
mapping_path = os.path.join(DATA_DIR, "mapping.csv")

prices = load_json(prices_path)

# === ЗАГРУЗКА МАППИНГА ===
mapping = {}
with open(mapping_path, "r", encoding="utf-8") as f:
    reader = csv.DictReader(f)
    for row in reader:
        mapping[row["name"].strip()] = {"type": row["type"].strip(), "code": row["code"].strip()}

# === ЗАГРУЗКА ЛОГОВ ===
duty_entries = []
others_entries = []

duty_log_path = os.path.join(LOGS_DIR, USE_LOGS["duty"])
others_log_path = os.path.join(LOGS_DIR, USE_LOGS["others"])

if os.path.exists(duty_log_path):
    for row in load_csv(duty_log_path)[1:]:
        try:
            date = datetime.strptime(row[0], "%Y-%m-%d %H:%M:%S")
            shift_type = row[1]
            location = row[2] if row[2] else None
            link = row[3]
            duration = row[4]
            duty_entries.append((date, shift_type, location, link, duration))
        except:
            pass
else:
    print(f'⚠️ Файл {USE_LOGS["duty"]} не найден в {LOGS_DIR}')

if os.path.exists(others_log_path):
    for row in load_csv(others_log_path)[1:]:
        try:
            date = datetime.strptime(row[0], "%Y-%m-%d %H:%M:%S")
            event = row[1]
            link = row[2]
            score = int(row[3]) if len(row) > 3 and row[3].strip().isdigit() else None
            others_entries.append((date, event, link, score))
        except Exception as e:
            print(f"⚠️ Ошибка при чтении строки others_log: {row} ({e})")
else:
    print(f'⚠️ Файл {USE_LOGS["others"]} не найден в {LOGS_DIR}')

instructor_entries = []
instructor_log_path = os.path.join(LOGS_DIR, USE_LOGS["instructor"])

if os.path.exists(instructor_log_path):
    for row in load_csv(instructor_log_path)[1:]:
        try:
            date = datetime.strptime(row[0], "%Y-%m-%d %H:%M:%S")
            event = row[1]
            link = row[2]
            score = int(row[3]) if len(row) > 3 and row[3].strip().isdigit() else None
            instructor_entries.append((date, event, link, score))
        except Exception as e:
            print(f"⚠️ Ошибка при чтении строки instructor_log: {row} ({e})")
else:
    print(f'⚠️ Файл {USE_LOGS["instructor"]} не найден в {LOGS_DIR}')

di_entries = []
di_log_path = os.path.join(LOGS_DIR, USE_LOGS["di"])

if os.path.exists(di_log_path):
    for row in load_csv(di_log_path)[1:]:
        try:
            date = datetime.strptime(row[0], "%Y-%m-%d %H:%M:%S")
            event = row[1]
            link = row[2]

            score = None
            qty = 1

            if len(row) > 3 and row[3].strip():
                parts = row[3].split(",")
                if parts[0].isdigit():
                    score = int(parts[0])
                if len(parts) > 1 and parts[1].isdigit():
                    qty = int(parts[1])

            di_entries.append((date, event, link, score, qty))
        except Exception as e:
            print(f"⚠️ Ошибка при чтении строки di_log: {row} ({e})")
else:
    print(f'⚠️ Файл {USE_LOGS["di"]} не найден в {LOGS_DIR}')

mem_entries = []
mem_log_path = os.path.join(LOGS_DIR, USE_LOGS["mem"])

if os.path.exists(mem_log_path):
    for row in load_csv(mem_log_path)[1:]:
        try:
            date = datetime.strptime(row[0], "%Y-%m-%d %H:%M:%S")
            event = row[1]
            link = row[2]
            score = int(row[3]) if len(row) > 3 and row[3].strip().isdigit() else None
            name = row[4].strip() if len(row) > 4 else ""
            conducted = not (len(row) > 5 and row[5].strip().lower() in ("нет", "no", "0", "false"))
            mem_entries.append((date, event, link, score, name, conducted))
        except Exception as e:
            print(f"⚠️ Ошибка при чтении строки mem_log: {row} ({e})")

# === ФИЛЬТР ПО ВЫБРАННЫМ ОТДЕЛАМ ===
if "pm" not in DEPTS:
    duty_entries = []
if "di" not in DEPTS:
    di_entries = []
if "vvk" not in DEPTS:
    instructor_entries = []
if "mem" not in DEPTS:
    mem_entries = []




# === ОБРАБОТКА СКРИНШОТОВ ===
screenshot_stats = defaultdict(lambda: defaultdict(lambda: defaultdict(int)))

for root, dirs, files in (os.walk(WEEK_DIR) if "pm" in DEPTS else []):
    for file in files:
        if not file.lower().endswith(".jpg"):
            continue
        rel_path = os.path.relpath(root, WEEK_DIR)
        parts = rel_path.split(os.sep)
        if len(parts) < 2:
            continue
        action_folder, time_folder = parts[0], parts[1]
        if action_folder not in mapping:
            continue
        info = mapping[action_folder]
        category = info["type"]
        code = info["code"]
        time_key = "night" if time_folder.lower() == "ночь" else "day"
        screenshot_stats[category][code][time_key] += 1

# === РАСЧЁТ БАЛЛОВ ===
report_lines = []
total_points = 0

# --- ДЕЖУРСТВА ---
from collections import defaultdict

section_points = 0
total_day_hours = 0.0
total_night_hours = 0.0

# Группируем по локации
grouped_duties = defaultdict(list)

for date, shift_type, location, link, duration in duty_entries:
    key = location if location else shift_type
    grouped_duties[key].append((date, shift_type, location, link, duration))

# Жёсткий порядок вывода
order = ["ELSH", "Sandy Shores", "Paleto Bay", "ПМП"]
ordered_groups = [g for g in order if g in grouped_duties] + sorted(
    [g for g in grouped_duties.keys() if g not in order]
)

section_lines = []

for group in ordered_groups:
    entries = grouped_duties[group]
    group_points = 0
    group_day_hours = 0.0
    group_night_hours = 0.0
    group_lines = []

    for date, shift_type, location, link, duration in entries:
        split = split_duty_by_shifts(date, duration)
        day_h = split["day_hours"]
        night_h = split["night_hours"]

        rate_day = rate_night = 0
        if shift_type in prices["дежурства"]:
            if location in prices["дежурства"][shift_type]:
                rate_day = prices["дежурства"][shift_type][location]["day"]
                rate_night = prices["дежурства"][shift_type][location]["night"]
            else:
                rate_day = prices["дежурства"][shift_type]["day"]
                rate_night = prices["дежурства"][shift_type]["night"]

        points_day = int(rate_day * (day_h / 0.5)) if day_h else 0
        points_night = int(rate_night * (night_h / 0.5)) if night_h else 0
        total = points_day + points_night

        group_day_hours += day_h
        group_night_hours += night_h
        group_points += total
        section_points += total
        total_day_hours += day_h
        total_night_hours += night_h
        total_points += total

        parts = []
        if day_h:
            parts.append(f"дневная {hours_to_str(day_h)}{bp(points_day)}")
        if night_h:
            parts.append(f"ночная {hours_to_str(night_h)}{bp(points_night)}")
        total_part = f" [итого {total} б.]" if len(parts) > 1 and total else ""
        link_part = f" — {link}" if link else ""

        # Без повторов названия и локации
        group_lines.append(f"- {', '.join(parts)}{total_part}{link_part}")

    # Выводим подблок только если есть записи
    if group_lines:
        group_hours = group_day_hours + group_night_hours
        group_hours_str = hours_to_str(group_hours)
        section_lines.append(f"{group} ({bp(group_points, '{} б., ')}{group_hours_str} ч.):")
        section_lines.extend(group_lines)
        section_lines.append("")

# Подсчёт общей длительности дежурств
total_hours = total_day_hours + total_night_hours
total_hours_str = hours_to_str(total_hours)

if section_lines:
    report_lines.append(f"Дежурства ({bp(section_points, 'всего {} б., ')}{total_hours_str} ч.):")
    report_lines.extend(section_lines)
    report_lines.append("")


# --- ТАБЛЕТКИ ---
section_points = 0
section_lines = []

if "таблетки" in screenshot_stats:
    for code, times in screenshot_stats["таблетки"].items():
        d = times.get("day", 0)
        n = times.get("night", 0)
        if not d and not n:
            continue
        dp = d * prices["таблетки"][code]["day"] if d else 0
        np = n * prices["таблетки"][code]["night"] if n else 0
        total = dp + np
        section_points += total
        total_points += total

        parts = []
        if d:
            parts.append(f"День {d} шт.{bp(dp)}")
        if n:
            parts.append(f"Ночь {n} шт.{bp(np)}")

        total_part = f" [{total} б.]" if len(parts) > 1 and total else ""
        section_lines.append(f"- {code}: {' / '.join(parts)}{total_part}")

if "ПМП" in screenshot_stats:
    pmp_code = "Выдача таблетки на выезде ПМП"
    if pmp_code in screenshot_stats["ПМП"]:
        times = screenshot_stats["ПМП"][pmp_code]
        d = times.get("day", 0)
        n = times.get("night", 0)
        if d or n:
            dp = d * prices["ПМП"][pmp_code]["day"] if d else 0
            np = n * prices["ПМП"][pmp_code]["night"] if n else 0
            total = dp + np
            section_points += total
            total_points += total

            parts = []
            if d:
                parts.append(f"День {d} шт.{bp(dp)}")
            if n:
                parts.append(f"Ночь {n} шт.{bp(np)}")
            total_part = f" [{total} б.]" if len(parts) > 1 and total else ""
            section_lines.append(f"- {pmp_code}: {' / '.join(parts)}{total_part}")

if section_lines:
    report_lines.append(head("Таблетки", section_points))
    report_lines.extend(section_lines)
    report_lines.append("")


# --- ВАКЦИНАЦИЯ ---
section_points = 0
section_lines = []

if "вакцинация" in screenshot_stats:
    for code, times in screenshot_stats["вакцинация"].items():
        d = times.get("day", 0)
        n = times.get("night", 0)
        if not d and not n:
            continue
        dp = d * prices["вакцинация"][code]["day"] if d else 0
        np = n * prices["вакцинация"][code]["night"] if n else 0
        total = dp + np
        section_points += total
        total_points += total

        parts = []
        if d:
            parts.append(f"День {d} шт.{bp(dp)}")
        if n:
            parts.append(f"Ночь {n} шт.{bp(np)}")

        total_part = f" [{total} б.]" if len(parts) > 1 and total else ""
        section_lines.append(f"- {code}: {' / '.join(parts)}{total_part}")

if "ПМП" in screenshot_stats:
    pmp_code = "Вакцинация на выезде ПМП"
    if pmp_code in screenshot_stats["ПМП"]:
        times = screenshot_stats["ПМП"][pmp_code]
        d = times.get("day", 0)
        n = times.get("night", 0)
        if d or n:
            dp = d * prices["ПМП"][pmp_code]["day"] if d else 0
            np = n * prices["ПМП"][pmp_code]["night"] if n else 0
            total = dp + np
            section_points += total
            total_points += total

            parts = []
            if d:
                parts.append(f"День {d} шт.{bp(dp)}")
            if n:
                parts.append(f"Ночь {n} шт.{bp(np)}")
            total_part = f" [{total} б.]" if len(parts) > 1 and total else ""
            section_lines.append(f"- {pmp_code}: {' / '.join(parts)}{total_part}")

if section_lines:
    report_lines.append(head("Вакцинация", section_points))
    report_lines.extend(section_lines)
    report_lines.append("")


# --- ВЫЗОВЫ (ПМП) ---
section_points = 0
day_calls = night_calls = canceled_calls = 0
day_points = night_points = canceled_points = 0

if "ПМП" in screenshot_stats:
    for code, times in screenshot_stats["ПМП"].items():
        d = times.get("day", 0)
        n = times.get("night", 0)
        if code == "Отмена ПМП":
            canceled_calls += d + n
            canceled_points += (
                d * prices["ПМП"][code]["day"] + n * prices["ПМП"][code]["night"]
            )
        else:
            day_calls += d
            night_calls += n
            day_points += d * prices["ПМП"][code]["day"]
            night_points += n * prices["ПМП"][code]["night"]

section_points = day_points + night_points + canceled_points
total_points += section_points

calls_lines = []
if day_calls:
    calls_lines.append(f"- Дневные вызовы: {day_calls} шт.{bp(day_points)}")
if night_calls:
    calls_lines.append(f"- Ночные вызовы: {night_calls} шт.{bp(night_points)}")
if canceled_calls:
    calls_lines.append(f"- Отменённые вызовы: {canceled_calls} шт.{bp(canceled_points)}")

if calls_lines:
    report_lines.append("Вызовы (ПМП):")
    report_lines.extend(calls_lines)
    if section_points:
        report_lines.append(f"Итого по вызовам: {section_points} б.")
    report_lines.append("")


# --- МЕДКАРТЫ ---
section_points = 0
section_lines = []

if "медкарты" in screenshot_stats:
    for code, times in screenshot_stats["медкарты"].items():
        d = times.get("day", 0)
        n = times.get("night", 0)
        if not d and not n:
            continue
        dp = d * prices["медкарты"][code]["day"] if d else 0
        np = n * prices["медкарты"][code]["night"] if n else 0
        total = dp + np
        section_points += total
        total_points += total

        parts = []
        if d:
            parts.append(f"День {d} шт.{bp(dp)}")
        if n:
            parts.append(f"Ночь {n} шт.{bp(np)}")
        total_part = f" [{total} б.]" if len(parts) > 1 and total else ""
        section_lines.append(f"- {code}: {' / '.join(parts)}{total_part}")

if section_lines:
    report_lines.append(head("Мед. карты", section_points))
    report_lines.extend(section_lines)
    report_lines.append("")


# --- ПРОЧЕЕ ---
section_points = 0
section_lines = []

# Группировка событий по типу
grouped_others = defaultdict(list)
for date, event, link, score in others_entries:
    grouped_others[event].append((date, link, score))

for event, records in grouped_others.items():
    group_points = 0
    group_lines = []
    for date, link, score in records:
        points = score if score is not None else prices["прочее"].get(event, 0)
        group_points += points
        section_points += points
        total_points += points
        # Без повторов названия события; ноль баллов — строка остаётся, но без «0 б.»
        group_lines.append(item_line(f"{points} б." if points else "", link))

    if group_lines:
        section_lines.append(f"{event} [итого {group_points} б.]:" if group_points else f"{event}:")
        section_lines.extend(group_lines)
        section_lines.append("")

if section_lines:
    report_lines.append(head("Прочее", section_points))
    report_lines.extend(section_lines)
    report_lines.append("")

# --- РАБОТА DI ---
section_points = 0
section_lines = []

grouped_di = defaultdict(list)
for date, event, link, score, qty in di_entries:
    grouped_di[event].append((link, score, qty))

for event, records in grouped_di.items():
    group_points = 0
    group_lines = []

    base_price = prices.get("DI", {}).get(event, 0)

    for link, score, qty in records:
        unit_price = score if score is not None else base_price
        total = unit_price * qty

        group_points += total
        section_points += total
        total_points += total

        if total:
            price_text = f"{unit_price} б. × {qty} = {total} б." if qty > 1 else f"{unit_price} б."
        else:
            price_text = f"{qty} шт." if qty > 1 else ""
        group_lines.append(item_line(price_text, link))

    if group_lines:
        section_lines.append(f"{event} [итого {group_points} б.]:" if group_points else f"{event}:")
        section_lines.extend(group_lines)
        section_lines.append("")

if section_lines:
    report_lines.append(head("Работа DI", section_points))
    report_lines.extend(section_lines)
    report_lines.append("")


# --- ИНСТРУКТОР ---
section_points = 0
section_lines = []

grouped_instructor = defaultdict(list)
for date, event, link, score in instructor_entries:
    grouped_instructor[event].append((date, link, score))

for event, records in grouped_instructor.items():
    group_points = 0
    group_lines = []
    for date, link, score in records:
        points = score if score is not None else prices["инструктор"].get(event, 0)
        group_points += points
        section_points += points
        total_points += points
        group_lines.append(item_line(f"{points} б." if points else "", link))

    if group_lines:
        section_lines.append(f"{event} [итого {group_points} б.]:" if group_points else f"{event}:")
        section_lines.extend(group_lines)
        section_lines.append("")

if section_lines:
    report_lines.append(head("Работа ВВК", section_points))
    report_lines.extend(section_lines)
    report_lines.append("")


# --- РАБОТА MEM ---
section_points = 0
section_lines = []

mem_prices = prices.get("MEM", {})

grouped_mem = defaultdict(list)
not_conducted = defaultdict(list)  # название -> [ссылки]
for date, event, link, score, name, conducted in mem_entries:
    if conducted:
        grouped_mem[event].append((link, score, name))
    else:
        not_conducted[f"«{name}»" if name else event].append(link)


def _count_total(count, points):
    """«[2 шт., итого 60 б.]» — баллы в скобках только если они не нулевые."""
    parts = [f"{count} шт."]
    if points:
        parts.append(f"итого {points} б.")
    return "[" + ", ".join(parts) + "]"


for event, records in grouped_mem.items():
    group_points = 0
    by_name = defaultdict(list)
    for link, score, name in records:
        if score is not None:
            points = score
        elif name:
            points = mem_prices.get("Мероприятия", {}).get(name, mem_prices.get(event, 0))
        else:
            points = mem_prices.get(event, 0)
        group_points += points
        section_points += points
        total_points += points
        by_name[name].append((points, link))

    section_lines.append(f"{event} {_count_total(len(records), group_points)}:")
    for name, items in by_name.items():
        if name:
            section_lines.append(f"«{name}» {_count_total(len(items), sum(p for p, _ in items))}:")
        for points, link in items:
            section_lines.append(item_line(f"{points} б." if points else "", link))
    section_lines.append("")

if section_lines:
    report_lines.append(head("Работа MEM", section_points))
    report_lines.extend(section_lines)
    report_lines.append("")

if not_conducted:
    report_lines.append("Не проведённые мероприятия MEM (баллы не начисляются):")
    for title, links in not_conducted.items():
        report_lines.append(f"{title} [{len(links)} шт.]:")
        report_lines.extend(item_line("", link) for link in links)
        report_lines.append("")


# --- ИТОГО ---
report_lines.append(f"Общее количество баллов: {total_points}")



# === УКОРОЧЕННЫЙ ВЫВОД В КОНСОЛЬ ===
print("Дежурства:")
for date, shift_type, location, link, duration in duty_entries:
    split = split_duty_by_shifts(date, duration)
    day_h = split["day_hours"]
    night_h = split["night_hours"]

    points_day = points_night = 0
    if shift_type in prices["дежурства"]:
        if location in prices["дежурства"][shift_type]:
            rate_day = prices["дежурства"][shift_type][location]["day"]
            rate_night = prices["дежурства"][shift_type][location]["night"]
        else:
            rate_day = prices["дежурства"][shift_type]["day"]
            rate_night = prices["дежурства"][shift_type]["night"]

    if day_h:
        points_day = int(rate_day * (day_h / 0.5))
    if night_h:
        points_night = int(rate_night * (night_h / 0.5))

    total = points_day + points_night
    print(f"{shift_type} {location or ''}: дневная {day_h:.2f} ч {{{points_day} баллов}}, "
          f"ночная {night_h:.2f} ч {{{points_night} баллов}} — итого {total} — {link}")

print("===========================")

# === СОКРАЩЁННАЯ СВОДКА ===
def total_from_section(name):
    count = 0
    pts = 0
    if name not in screenshot_stats:
        return 0, 0
    for code, times in screenshot_stats[name].items():
        if name == "ПМП" and code == "Отмена ПМП":
            continue  # исключаем отменённые вызовы
        for time_key, c in times.items():
            if c == 0:
                continue
            val = prices[name][code][time_key]
            count += c
            pts += c * val
    return count, pts

tab_count, tab_pts = total_from_section("таблетки")
pmp_count, pmp_pts = total_from_section("ПМП")
vax_count, vax_pts = total_from_section("вакцинация")
med_count, med_pts = total_from_section("медкарты")

print(f"Таблеток {tab_count} шт — {tab_pts} баллов, "
      f"вакцин {vax_count} шт — {vax_pts} баллов, "
      f"ПМП {pmp_count} шт — {pmp_pts} баллов (без отменённых), "
      f"карт {med_count} шт — {med_pts} баллов")

print("===========================")
print(f"ИТОГО: {total_points} баллов")

# === СПРОСИТЬ ПРО СОХРАНЕНИЕ ===
answer = input("\nСформировать отчёт в файл? (y/n): ").strip().lower()
if answer == "y":
    filename = f"Week_Report_{datetime.now().strftime('%Y-%m-%d')}.txt"
    filepath = os.path.join(REPORTS_DIR, filename)
    with open(filepath, "w", encoding="utf-8") as f:
        f.write("\n".join(report_lines))
    print(f"\n✅ Отчёт сохранён: {filepath}")
else:
    print("\n❌ Отчёт не сохранён.")
