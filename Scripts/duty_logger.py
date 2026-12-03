import csv
import sys
from datetime import datetime
import zoneinfo
import os

zone = zoneinfo.ZoneInfo("Europe/Moscow")

# === ПУТИ ===
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
LOGS_DIR = os.path.join(BASE_DIR, "..", "Logs")
os.makedirs(LOGS_DIR, exist_ok=True)

FILENAME = os.path.join(LOGS_DIR, "duty_log.csv")
FILENAMEWeek = os.path.join(LOGS_DIR, "duty_log_week.csv")


# === ИНИЦИАЛИЗАЦИЯ CSV ===
def init_csv():
    """Создаёт CSV-файлы с заголовками, если их нет."""
    for name in [FILENAME, FILENAMEWeek]:
        if not os.path.exists(name):
            with open(name, "w", newline="", encoding="utf-8") as f:
                writer = csv.writer(f, delimiter=";")
                writer.writerow([
                    "Дата и время",
                    "Дежурство",
                    "Тип дежурства",
                    "Ссылка на сообщение",
                    "Отстоял (часы:минуты)"
                ])


# === ВЫБОР ДЕЖУРСТВА ===
def choose_duty():
    """Выбор типа дежурства (ПМ или ПМП) и подтипа, если нужно."""
    while True:
        duty = input("Выберите дежурство (ПМ / ПМП): ").strip().upper()
        if duty in ["ПМ", "ПМП"]:
            break
        print("⚠️ Неверный ввод. Введите ПМ или ПМП.")

    duty_type = ""
    if duty == "ПМ":
        options = ["ELSH", "Sandy Shores", "Paleto Bay"]
        print("\nДоступные типы для ПМ:")
        for i, opt in enumerate(options, 1):
            print(f"{i}. {opt}")
        while True:
            try:
                choice = int(input("Выберите тип (1–3): "))
                if 1 <= choice <= len(options):
                    duty_type = options[choice - 1]
                    break
            except ValueError:
                pass
            print("⚠️ Введите число от 1 до 3.")

    return duty, duty_type


# === ЗАПРОС ДАТЫ/ВРЕМЕНИ ===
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


# === ЗАПИСЬ В CSV ===
def log_duty(дата_и_время: str, дежурство: str, тип: str, ссылка: str, часы: int, минуты: int, filename: str):
    """Записывает данные в указанный CSV."""
    duration = f"{часы:02d}:{минуты:02d}"
    with open(filename, "a", newline="", encoding="utf-8") as f:
        writer = csv.writer(f, delimiter=";")
        writer.writerow([дата_и_время, дежурство, тип, ссылка, duration])
    print(f"✅ Запись добавлена: {дата_и_время} | {дежурство} ({тип if тип else '—'}) | {duration}")


# === ОСНОВНОЙ ЗАПУСК ===
if __name__ == "__main__":
    init_csv()

    print("=== Логгер дежурств ===\n")

    # Проверка аргумента -rank
    rank_mode = "-rank" in sys.argv

    duty, duty_type = choose_duty()
    link = input("Введите ссылку на сообщение: ").strip()

    while True:
        try:
            hours = int(input("Введите количество часов: "))
            minutes = int(input("Введите количество минут: "))
            break
        except ValueError:
            print("⚠️ Введите числа для часов и минут.")

    custom_datetime = ask_datetime()

    if rank_mode:
        # Режим с -rank → в оба файла
        log_duty(custom_datetime, duty, duty_type, link, hours, minutes, FILENAME)
        log_duty(custom_datetime, duty, duty_type, link, hours, minutes, FILENAMEWeek)
    else:
        # Без -rank → только недельник
        log_duty(custom_datetime, duty, duty_type, link, hours, minutes, FILENAMEWeek)
