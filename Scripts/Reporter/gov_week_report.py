import os
import csv
import json
from datetime import datetime
from pathlib import Path
from collections import defaultdict

# === ПУТИ ===
CURRENT_DIR = Path(__file__).resolve().parent
BASE_DIR = CURRENT_DIR.parents[1]

LOGS_DIR = os.path.join(CURRENT_DIR.parents[1], "Logs")
REPORTS_DIR = os.path.join(BASE_DIR, "reports")
DATA_DIR = os.path.join(CURRENT_DIR, "data")

os.makedirs(REPORTS_DIR, exist_ok=True)

# === ФАЙЛЫ ===
DI_LOG = os.path.join(LOGS_DIR, "di_log_week.csv")
DUTY_LOG = os.path.join(LOGS_DIR, "duty_log_week.csv")
PRICES_PATH = os.path.join(DATA_DIR, "gov_prices.json")

# === ЗАГРУЗКА ЦЕН ===
with open(PRICES_PATH, "r", encoding="utf-8") as f:
    PRICES = json.load(f)["gov"]

DI_PRICES = PRICES["di"]
DUTY_PRICE = PRICES["common"]["Активное дежурство (час)"]
MIN_PAYOUT = PRICES["limits"]["min"]
MAX_PAYOUT = PRICES["limits"]["max"]

# === ВСПОМОГАТЕЛЬНЫЕ ===
def load_csv(path):
    if not os.path.exists(path):
        return []
    with open(path, "r", encoding="utf-8") as f:
        return list(csv.reader(f, delimiter=";"))[1:]


def parse_duration(duration):
    h, m = map(int, duration.split(":"))
    return h + m / 60


# === ЗАГРУЗКА ДАННЫХ ===
di_events = defaultdict(lambda: {"count": 0, "links": []})
duty_hours = 0
duty_links = []

# --- DI ---
for row in load_csv(DI_LOG):
    try:
        event = row[1]
        link = row[2]

        count = 1
        if len(row) >= 4 and "," in row[3]:
            _, count_str = row[3].split(",", 1)
            if count_str.isdigit():
                count = int(count_str)

        di_events[event]["count"] += count
        di_events[event]["links"].append(link)
    except:
        pass


# --- DUTY ---
for row in load_csv(DUTY_LOG):
    try:
        hours = parse_duration(row[4])
        duty_hours += hours
        duty_links.append(row[3])
    except:
        pass


# === ФОРМИРОВАНИЕ ОТЧЁТА ===
report_lines = []
total_money = 0

report_lines.append("Выплаты DI:\n")

# --- ПРОВЕДЕНИЕ НАБОРА (ГОС. ВОЛНЫ) ---
if "Подача гос. волны" in di_events:
    total_waves = di_events["Подача гос. волны"]["count"]
    payouts = total_waves // 2

    if payouts > 0:
        money = payouts * DI_PRICES["Проведение набора"]
        total_money += money

        report_lines.append(f"Проведение набора — {money}$:")
        for i, link in enumerate(di_events["Подача гос. волны"]["links"], 1):
            report_lines.append(f"{i} {link}")
        report_lines.append("")

# --- ОСТАЛЬНЫЕ DI ---
DI_MAPPING = {
    "Собеседование": "Трудоустройство сотрудника",
    "Рассмотрение электронной заявки на трудоустройство": "Трудоустройство сотрудника",
    "Проведение экзамена (рассмотрение рез-в теста)": "Инструктажи и экзамены",
    "Проверка отчета на повышения IN": "Отчёты на повышение IN"
}

for csv_event, title in DI_MAPPING.items():
    if csv_event not in di_events:
        continue

    cnt = di_events[csv_event]["count"]
    money = cnt * DI_PRICES[title]
    total_money += money

    report_lines.append(f"{title} — {money}$:")
    for i, link in enumerate(di_events[csv_event]["links"], 1):
        report_lines.append(f"{i} {link}")
    report_lines.append("")

# --- ДЕЖУРСТВА ---
if duty_hours >= 1:
    duty_money = int(duty_hours) * DUTY_PRICE
    total_money += duty_money

    report_lines.append(
        f"Активное дежурство ({int(duty_hours)} ч.) — {duty_money}$:"
    )
    for i, l in enumerate(duty_links, 1):
        report_lines.append(f"{i} {l}")
    report_lines.append("")

# === ПРЕДВАРИТЕЛЬНАЯ СВОДКА ===
print("\n=== ПРЕДВАРИТЕЛЬНАЯ СВОДКА ===")
print(f"Сумма до лимитов: {total_money}$")

final_money = total_money
if final_money < MIN_PAYOUT:
    print(f"Минимум не достигнут → будет {MIN_PAYOUT}$")
    final_money = MIN_PAYOUT
elif final_money > MAX_PAYOUT:
    print(f"Превышен максимум → будет {MAX_PAYOUT}$")
    final_money = MAX_PAYOUT

print(f"ИТОГО К ВЫПЛАТЕ: {final_money}$")

confirm = input("\nСформировать и сохранить отчёт? [Enter / n]: ").strip().lower()
if confirm in ("n", "no", "нет"):
    print("❌ Отчёт не сохранён.")
    exit()

# === РЕГЛАМЕНТ ===
report_lines.append("Регламент:")
report_lines.append("- Один отчет за неделю")
report_lines.append(f"- Минимальная выплата: {MIN_PAYOUT}$")
report_lines.append(f"- Максимальная выплата: {MAX_PAYOUT}$\n")
report_lines.append(f"ИТОГО К ВЫПЛАТЕ: {final_money}$")

# === СОХРАНЕНИЕ ===
filename = f"Gov_Week_Report_{datetime.now().strftime('%Y-%m-%d')}.txt"
filepath = os.path.join(REPORTS_DIR, filename)

with open(filepath, "w", encoding="utf-8") as f:
    f.write("\n".join(report_lines))

print(f"\n✅ Gov-отчёт сформирован: {filepath}")
