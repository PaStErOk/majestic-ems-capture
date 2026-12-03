import os
import shutil
import json
import csv
import logging
from datetime import datetime, time
from pathlib import Path
from tzlocal import get_localzone
from zoneinfo import ZoneInfo

# -------------------------------
#  Настройка логирования
# -------------------------------
logging.basicConfig(
    filename="sorting_log.txt",
    level=logging.INFO,
    format="%(asctime)s - %(levelname)s - %(message)s"
)

def load_config(config_path: Path):
    """Загрузка конфигурации из JSON."""
    with open(config_path, "r", encoding="utf-8") as f:
        return json.load(f)

def load_mapping(csv_path: Path):
    """Загрузка CSV с переименованиями папок."""
    mapping = {}
    if csv_path.exists():
        with open(csv_path, "r", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            for row in reader:
                mapping[row["code"]] = row["name"]
    return mapping

def get_file_creation_time(path: Path):
    """Получение времени создания файла (UTC)."""
    return datetime.fromtimestamp(path.stat().st_ctime)

def convert_to_moscow_time(local_dt, local_tz):
    """Перевод времени из локального в московское."""
    msk_tz = ZoneInfo("Europe/Moscow")
    if local_dt.tzinfo is None:
        local_dt = local_dt.replace(tzinfo=local_tz)
    return local_dt.astimezone(msk_tz)


def is_weekend(msk_datetime):
    """Проверка: выходной ли день (Сб или Вс)."""
    return msk_datetime.weekday() >= 5

def get_shift(msk_datetime):
    """Определяет смену (день/ночь) по московскому времени."""
    hour = msk_datetime.time()
    weekend = is_weekend(msk_datetime)

    if weekend:
        # Выходные
        if time(12, 0) <= hour < time(20, 0):
            return "День"
        else:
            return "Ночь"
    else:
        # Будни
        if time(10, 0) <= hour < time(20, 0):
            return "День"
        else:
            return "Ночь"

def process_files(config, mapping):
    """Основная логика сортировки."""
    source = Path(config["source_dir"]).resolve()
    output = Path(config["output_dir"]).resolve()
    move_files = config.get("move_files", False)

    # Определяем локальный часовой пояс
    if config.get("auto_detect_timezone", True):
        local_tz = get_localzone()
    else:
        tz_name = config.get("timezone_local", "UTC")
        local_tz = ZoneInfo(tz_name)

    logging.info(f"Используется локальный часовой пояс: {local_tz}")

    for root, dirs, files in os.walk(source):
        for file in files:
            if not file.lower().endswith(".png"):
                continue  # только PNG

            src_path = Path(root) / file
            folder_name = Path(root).name
            target_folder_name = mapping.get(folder_name, folder_name)

            try:
                created_local = datetime.fromtimestamp(src_path.stat().st_ctime)
                msk_time = convert_to_moscow_time(created_local, local_tz)
                shift = get_shift(msk_time)

                # Создание пути для копирования
                relative_path = Path(root).relative_to(source)
                new_root = output / relative_path.parent / target_folder_name / shift
                new_root.mkdir(parents=True, exist_ok=True)
                dst_path = new_root / file

                if move_files:
                    shutil.move(src_path, dst_path)
                    action = "Перемещён"
                else:
                    shutil.copy2(src_path, dst_path)
                    action = "Скопирован"

                logging.info(f"{action}: {src_path} → {dst_path} ({shift}, {msk_time})")

            except Exception as e:
                logging.error(f"Ошибка при обработке {src_path}: {e}")

def main():
    config_path = Path(__file__).parent / "config.json"
    mapping_path = Path(__file__).parent / "mapping.csv"

    config = load_config(config_path)
    mapping = load_mapping(mapping_path)

    logging.info("=== Начало сортировки скриншотов ===")
    process_files(config, mapping)
    logging.info("=== Завершено ===")

if __name__ == "__main__":
    main()
