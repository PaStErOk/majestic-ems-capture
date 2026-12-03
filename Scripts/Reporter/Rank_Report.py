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
WEEK_DIR = os.path.join(CURRENT_DIR.parents[1], "Повышение")
REPORTS_DIR = os.path.join(CURRENT_DIR.parents[1], "reports")

# === АВТОСОЗДАНИЕ ПАПКИ REPORTS ===
os.makedirs(REPORTS_DIR, exist_ok=True)

# === НАСТРОЙКИ ЛОГОВ ===
USE_LOGS = {
    "duty": "duty_log.csv",
    "others": "others_log.csv",
    "mem": "mem_log.csv",
    "di": "di_log.csv"
}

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
            others_entries.append((date, event, link))
        except:
            pass
else:
    print(f'⚠️ Файл {USE_LOGS["others"]} не найден в {LOGS_DIR}')

di_entries = []
di_log_path = os.path.join(LOGS_DIR, USE_LOGS["di"])
if os.path.exists(di_log_path):
    for row in load_csv(di_log_path)[1:]:
        try:
            date = datetime.strptime(row[0], "%Y-%m-%d %H:%M:%S")
            event = row[1]
            link = row[2]

            # поле баллов: "25" или "25,3" (база, количество) — как в недельном отчёте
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

# === ОБРАБОТКА СКРИНШОТОВ ===
screenshot_stats = defaultdict(lambda: defaultdict(lambda: defaultdict(int)))

for root, dirs, files in os.walk(WEEK_DIR):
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
duty_lines = []
for date, shift_type, location, link, duration in duty_entries:
    split = split_duty_by_shifts(date, duration)
    day_h = split["day_hours"]
    night_h = split["night_hours"]

    points_day = points_night = 0
    rate_day = rate_night = 0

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
    total_points += total

    parts = []
    if day_h:
        parts.append(f"дневная {day_h:.2f} ч" + (f" {{{points_day} баллов}}" if points_day else ""))
    if night_h:
        parts.append(f"ночная {night_h:.2f} ч" + (f" {{{points_night} баллов}}" if points_night else ""))
    total_text = f" — итого {total} баллов" if total else ""
    link_part = f" — {link}" if link else ""

    # ноль баллов — строка остаётся, но без «0 баллов»
    duty_lines.append(
        f"{shift_type} {location or ''}: {', '.join(parts)}{total_text}{link_part}"
    )

if duty_lines:
    report_lines.append("Дежурства:")
    report_lines.extend(duty_lines)
    report_lines.append("===========================")

# --- ТАБЛЕТКИ, ПМП, ВАКЦИНАЦИЯ, МЕДКАРТЫ ---
order = ["таблетки", "ПМП", "вакцинация", "медкарты"]

for section in order:
    if section not in screenshot_stats:
        continue
    section_lines = []
    for code, times in screenshot_stats[section].items():
        day_count = times.get("day", 0)
        night_count = times.get("night", 0)
        if not day_count and not night_count:
            continue
        day_points = day_count * prices[section][code]["day"] if day_count else 0
        night_points = night_count * prices[section][code]["night"] if night_count else 0
        total_points += day_points + night_points
        parts = []
        if day_count:
            parts.append(f"День {{{day_count} - {day_points} баллов}}" if day_points else f"День {{{day_count}}}")
        if night_count:
            parts.append(f"Ночь {{{night_count} - {night_points} баллов}}" if night_points else f"Ночь {{{night_count}}}")
        section_lines.append(f"{code}: " + " | ".join(parts))
    if section_lines:
        report_lines.append(section.capitalize() + ":")
        report_lines.extend(section_lines)
        report_lines.append("===========================")

# --- ПРОЧЕЕ ---
others_lines = []
for date, event, link in others_entries:
    score = prices["прочее"].get(event, 0)
    total_points += score
    others_lines.append(
        (f"{event} {{{score} баллов}}" if score else event) + (f" — {link}" if link else ""))
if others_lines:
    report_lines.append("Прочее:")
    report_lines.extend(others_lines)
    report_lines.append("===========================")

# --- DI ---
di_lines = []
for date, event, link, score, qty in di_entries:
    unit_price = score if score is not None else prices.get("DI", {}).get(event, 0)
    points = unit_price * qty
    total_points += points
    link_part = f" — {link}" if link else ""
    if not points:
        di_lines.append(f"{event}" + (f" {{{qty} шт.}}" if qty > 1 else "") + link_part)
    elif qty > 1:
        di_lines.append(f"{event} {{{unit_price} × {qty} = {points} баллов}}{link_part}")
    else:
        di_lines.append(f"{event} {{{points} баллов}}{link_part}")
if di_lines:
    report_lines.append("DI:")
    report_lines.extend(di_lines)
    report_lines.append("===========================")

# --- MEM ---
mem_prices = prices.get("MEM", {})
mem_lines = []
mem_not_conducted = []
conducted_total = 0
for date, event, link, score, name, conducted in mem_entries:
    label = f"{event}: «{name}»" if name else event
    if not conducted:
        mem_not_conducted.append(f"{label} — {link}")
        continue
    if score is not None:
        points = score
    elif name:
        points = mem_prices.get("Мероприятия", {}).get(name, mem_prices.get(event, 0))
    else:
        points = mem_prices.get(event, 0)
    total_points += points
    conducted_total += 1
    mem_lines.append(f"{label} {{{points} баллов}} — {link}" if points else f"{label} — {link}")
if mem_lines:
    report_lines.append(f"MEM (проведено мероприятий: {conducted_total}):")
    report_lines.extend(mem_lines)
    report_lines.append("===========================")
if mem_not_conducted:
    report_lines.append(f"Не проведённые мероприятия MEM ({len(mem_not_conducted)}, баллы не начисляются):")
    report_lines.extend(mem_not_conducted)
    report_lines.append("===========================")

# --- ИТОГО ---
report_lines.append(f"Всего баллов: {total_points}")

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
    filename = f"Rank_Report_{datetime.now().strftime('%Y-%m-%d')}.txt"
    filepath = os.path.join(REPORTS_DIR, filename)
    with open(filepath, "w", encoding="utf-8") as f:
        f.write("\n".join(report_lines))
    print(f"\n✅ Отчёт сохранён: {filepath}")
else:
    print("\n❌ Отчёт не сохранён.")
