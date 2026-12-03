import csv
import os
import sys
from datetime import datetime
import zoneinfo
from typing import Optional

# Часовой пояс
zone = zoneinfo.ZoneInfo("Europe/Moscow")

# Пути
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
LOGS_DIR = os.path.join(BASE_DIR, "..", "Logs")
os.makedirs(LOGS_DIR, exist_ok=True)

FILENAME = os.path.join(LOGS_DIR, "di_log.csv")
FILENAMEWeek = os.path.join(LOGS_DIR, "di_log_week.csv")

# Список действий и базовые баллы
EVENTS = {
    "Собеседование": 25,
    "Проведение инструктажа": 30,
    "Подача гос. волны": 25,  # умножается на количество
    "Присутствие на подаче гос. волны": 15,
    "Рассмотрение электронной заявки на трудоустройство": 20,
    "Проведение экзамена (рассмотрение рез-в теста)": 25,
    "Проверка отчета на повышения IN": 25
}


def init_csv():
    """Создаёт CSV-файлы, если их нет."""
    for name in [FILENAME, FILENAMEWeek]:
        if not os.path.exists(name):
            with open(name, "w", newline="", encoding="utf-8") as f:
                writer = csv.writer(f, delimiter=";")
                writer.writerow(["Дата и время", "Вид события", "Ссылка на сообщение", "Баллы"])


def choose_event_type():
    """Выбор типа события."""
    options = list(EVENTS.keys())
    print("\n=== Выберите вид события ===")
    for i, opt in enumerate(options, 1):
        print(f"{i}. {opt}")
    while True:
        try:
            choice = int(input(f"Введите номер варианта (1–{len(options)}): "))
            if 1 <= choice <= len(options):
                return options[choice - 1]
        except ValueError:
            pass
        print(f"⚠️ Введите число от 1 до {len(options)}.")


def ask_datetime():
    """Запрашивает дату и время у пользователя (по МСК)."""
    while True:
        user_input = input(
            "Введите дату и время (по МСК, формат ГГГГ-ММ-ДД ЧЧ:ММ) или Enter для текущего: "
        ).strip()
        if not user_input:
            return datetime.now(zone).strftime("%Y-%m-%d %H:%M:%S")

        try:
            dt = datetime.strptime(user_input, "%Y-%m-%d %H:%M")
            return dt.strftime("%Y-%m-%d %H:%M:%S")
        except ValueError:
            print("⚠️ Неверный формат. Пример: 2025-10-15 18:30")


def log_event(дата_и_время: str, вид_события: str, ссылка: str, filename: str, баллы: str):
    with open(filename, "a", newline="", encoding="utf-8") as f:
        writer = csv.writer(f, delimiter=";")
        writer.writerow([дата_и_время, вид_события, ссылка, баллы])

    print(
        f"✅ Запись добавлена в {os.path.basename(filename)}: "
        f"{дата_и_время} | {вид_события} | {баллы}"
    )



def main():
    init_csv()
    print("=== Логгер DI-событий ===\n")

    # Проверяем аргументы
    rank_mode = "-rank" in sys.argv or "--rank" in sys.argv

    event_type = choose_event_type()
    base_points = EVENTS[event_type]

    link = input("Введите ссылку на сообщение: ").strip()
    custom_datetime = ask_datetime()

    # Особый случай — гос. волна
    if event_type == "Подача гос. волны":
        while True:
            count_input = input("Введите количество гос. волн в этой ссылке: ").strip()
            if count_input.isdigit() and int(count_input) > 0:
                count = int(count_input)
                break
            print("⚠️ Введите корректное число (1 и больше).")

        points_field = f"{base_points},{count}"
        print(f"➡️ Записано: {base_points} × {count}")
    else:
        points_field = str(base_points)

    # Запись в файлы
    if rank_mode:
        log_event(custom_datetime, event_type, link, FILENAME, points_field)
        log_event(custom_datetime, event_type, link, FILENAMEWeek, points_field)
        print("\n📘 Режим: запись в общий и недельный отчёт (rank mode).")
    else:
        log_event(custom_datetime, event_type, link, FILENAMEWeek, points_field)
        print("\n📗 Режим: запись только в недельный отчёт.")


if __name__ == "__main__":
    main()
