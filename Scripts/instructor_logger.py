import csv
import os
from datetime import datetime
import zoneinfo

# === Настройки ===
zone = zoneinfo.ZoneInfo("Europe/Moscow")

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
LOGS_DIR = os.path.join(BASE_DIR, "..", "Logs")
os.makedirs(LOGS_DIR, exist_ok=True)

FILENAME = os.path.join(LOGS_DIR, "instructor_log_week.csv")


def init_csv():
    """Создаёт CSV-файл, если его нет."""
    if not os.path.exists(FILENAME):
        with open(FILENAME, "w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f, delimiter=";")
            writer.writerow(["Дата и время", "Вид события", "Ссылка на сообщение", "Баллы"])


def choose_event_type():
    """Выбор типа события для инструктора."""
    options = {
        "Проверка отчёта на повышение сотрудников PM": 25,
        "Проверка дежурства сотрудников PM": 10,
        "Подача гос. волны": 15,
        "Сбор брифинга отдела PM": 15
    }

    print("\n=== Выберите вид события ===")
    for i, opt in enumerate(options.keys(), 1):
        print(f"{i}. {opt} — {options[opt]} б.")

    while True:
        try:
            choice = int(input("Введите номер варианта (1–4): "))
            if 1 <= choice <= len(options):
                selected = list(options.items())[choice - 1]
                return selected  # (название, баллы)
        except ValueError:
            pass
        print("⚠️ Неверный ввод. Введите число от 1 до 4.")


def ask_datetime():
    """Запрашивает дату и время у пользователя (по МСК)."""
    while True:
        user_input = input("Введите дату и время (по МСК, формат ГГГГ-ММ-ДД ЧЧ:ММ) или Enter для текущего: ").strip()
        if not user_input:
            return datetime.now(zone).strftime("%Y-%m-%d %H:%M:%S")

        try:
            dt = datetime.strptime(user_input, "%Y-%m-%d %H:%M")
            return dt.strftime("%Y-%m-%д %H:%M:%S")
        except ValueError:
            print("⚠️ Неверный формат. Пример: 2025-10-15 18:30")


def log_event(дата_и_время: str, вид_события: str, ссылка: str, баллы: int):
    """Добавляет запись в CSV."""
    with open(FILENAME, "a", newline="", encoding="utf-8") as f:
        writer = csv.writer(f, delimiter=";")
        writer.writerow([дата_и_время, вид_события, ссылка, баллы])
    print(f"✅ Запись добавлена: {дата_и_время} | {вид_события} | {баллы} б.")


def main():
    init_csv()
    print("=== Логгер активности инструктора ===\n")

    event_type, default_points = choose_event_type()
    link = input("Введите ссылку на сообщение: ").strip()
    custom_datetime = ask_datetime()

    # --- Ввод баллов вручную (с возможностью оставить по умолчанию) ---
    points_input = input(f"Введите количество баллов (Enter = {default_points}): ").strip()
    if points_input.isdigit():
        points = int(points_input)
    elif points_input == "":
        points = default_points
    else:
        print("⚠️ Введено некорректное значение, использованы стандартные баллы.")
        points = default_points

    log_event(custom_datetime, event_type, link, points)
    print("\n📗 Запись добавлена в instructor_log_week.csv.")


if __name__ == "__main__":
    main()
