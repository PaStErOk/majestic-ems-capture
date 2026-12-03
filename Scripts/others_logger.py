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

FILENAME = os.path.join(LOGS_DIR, "others_log.csv")
FILENAMEWeek = os.path.join(LOGS_DIR, "others_log_week.csv")


def init_csv():
    """Создаёт CSV-файлы, если их нет."""
    for name in [FILENAME, FILENAMEWeek]:
        if not os.path.exists(name):
            with open(name, "w", newline="", encoding="utf-8") as f:
                writer = csv.writer(f, delimiter=";")
                writer.writerow(["Дата и время", "Вид события", "Ссылка на сообщение", "Баллы"])


def choose_event_type():
    """Выбор типа события."""
    options = [
        "Выполненные поручения от ГВ / ЗГВ",
        "Участие в МП/крафт/поставке",
        "Обследование пациента на выезде в КПЗ"
    ]
    print("\n=== Выберите вид события ===")
    for i, opt in enumerate(options, 1):
        print(f"{i}. {opt}")
    while True:
        try:
            choice = int(input("Введите номер варианта (1–3): "))
            if 1 <= choice <= len(options):
                return options[choice - 1]
        except ValueError:
            pass
        print("⚠️ Неверный ввод. Введите число от 1 до 3.")


def ask_datetime():
    """Запрашивает дату и время у пользователя (по МСК)."""
    while True:
        user_input = input("Введите дату и время (по МСК, формат ГГГГ-ММ-ДД ЧЧ:ММ) или Enter для текущего: ").strip()
        if not user_input:
            return datetime.now(zone).strftime("%Y-%m-%d %H:%M:%S")

        try:
            dt = datetime.strptime(user_input, "%Y-%m-%d %H:%M")
            return dt.strftime("%Y-%m-%d %H:%M:%S")
        except ValueError:
            print("⚠️ Неверный формат. Пример: 2025-10-15 18:30")


def log_event(дата_и_время: str, вид_события: str, ссылка: str, filename: str, баллы: Optional[int] = None):
    """Добавляет запись в CSV. Если баллы не указаны — пишет пусто (week_report сам рассчитает)."""
    with open(filename, "a", newline="", encoding="utf-8") as f:
        writer = csv.writer(f, delimiter=";")
        writer.writerow([дата_и_время, вид_события, ссылка, баллы if баллы is not None else ""])
    print(f"✅ Запись добавлена в {os.path.basename(filename)}: {дата_и_время} | {вид_события} | {баллы if баллы is not None else 'авто'} б.")


def main():
    init_csv()
    print("=== Логгер прочих событий ===\n")

    # Проверяем аргументы
    rank_mode = "-rank" in sys.argv or "--rank" in sys.argv

    event_type = choose_event_type()
    link = input("Введите ссылку на сообщение: ").strip()
    custom_datetime = ask_datetime()

    # --- Новый шаг: указание баллов (по желанию) ---
    points_input = input("Введите количество баллов (или Enter, чтобы рассчитать автоматически): ").strip()
    points = int(points_input) if points_input.isdigit() else None

    # --- Запись в файлы ---
    if rank_mode:
        log_event(custom_datetime, event_type, link, FILENAME, points)
        log_event(custom_datetime, event_type, link, FILENAMEWeek, points)
        print("\n📘 Режим: запись в общий и недельный отчёт (rank mode).")
    else:
        log_event(custom_datetime, event_type, link, FILENAMEWeek, points)
        print("\n📗 Режим: запись только в недельный отчёт.")


if __name__ == "__main__":
    main()
