import os
import shutil
import json
import csv
import logging
from datetime import datetime, time
from pathlib import Path
from tzlocal import get_localzone
from zoneinfo import ZoneInfo
from PIL import Image

# -------------------------------
#  Логирование
# -------------------------------
logging.basicConfig(
    filename="sorting_log.txt",
    level=logging.INFO,
    format="%(asctime)s - %(levelname)s - %(message)s"
)

def load_config(config_path: Path):
    with open(config_path, "r", encoding="utf-8") as f:
        return json.load(f)

def load_mapping(csv_path: Path):
    mapping = {}
    if csv_path.exists():
        with open(csv_path, "r", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            for row in reader:
                mapping[row["code"]] = row["name"]
    return mapping

def convert_to_moscow_time(local_dt, local_tz):
    msk_tz = ZoneInfo("Europe/Moscow")
    if local_dt.tzinfo is None:
        local_dt = local_dt.replace(tzinfo=local_tz)
    return local_dt.astimezone(msk_tz)

def is_weekend(msk_datetime):
    return msk_datetime.weekday() >= 5

def get_shift(msk_datetime):
    hour = msk_datetime.time()
    weekend = is_weekend(msk_datetime)
    if weekend:
        return "День" if time(12, 0) <= hour < time(20, 0) else "Ночь"
    else:
        return "День" if time(10, 0) <= hour < time(20, 0) else "Ночь"

def compress_or_convert_image(image_path: Path, convert_to_jpeg=False, jpeg_quality=85, delete_original_png=False):
    """🗜️ Сжатие PNG или создание JPEG-копии. PNG можно удалить по желанию."""
    try:
        img = Image.open(image_path)

        if convert_to_jpeg:
            # конвертируем в RGB и убираем прозрачность
            if img.mode in ("RGBA", "LA"):
                bg = Image.new("RGB", img.size, (255, 255, 255))
                bg.paste(img, mask=img.split()[-1])
                img = bg
            else:
                img = img.convert("RGB")

            new_path = image_path.with_suffix(".jpg")
            img.save(new_path, format="JPEG", quality=jpeg_quality, optimize=True)
            logging.info(f"Создан JPEG ({jpeg_quality}%): {new_path}")

            # при необходимости удаляем PNG
            if delete_original_png:
                try:
                    os.remove(image_path)
                    logging.info(f"Удалён оригинальный PNG: {image_path}")
                except Exception as e:
                    logging.error(f"Не удалось удалить PNG {image_path}: {e}")

        else:
            # просто сжимаем PNG
            if img.mode not in ("RGB", "RGBA"):
                img = img.convert("RGBA")
            temp_path = image_path.with_suffix(".tmp.png")
            img.save(temp_path, format="PNG", optimize=True, compress_level=9)
            os.replace(temp_path, image_path)
            logging.info(f"Сжатие PNG выполнено: {image_path}")

    except Exception as e:
        logging.error(f"Ошибка при обработке {image_path}: {e}")

def process_files(config, mapping):
    source = Path(config["source_dir"]).resolve()
    output = Path(config["output_dir"]).resolve()
    move_files = config.get("move_files", False)
    convert_to_jpeg = config.get("convert_to_jpeg", False)
    jpeg_quality = config.get("jpeg_quality", 85)
    delete_original_png = config.get("delete_original_png", False)

    if config.get("auto_detect_timezone", True):
        local_tz = get_localzone()
    else:
        tz_name = config.get("timezone_local", "UTC")
        local_tz = ZoneInfo(tz_name)

    logging.info(f"Используется локальный часовой пояс: {local_tz}")

    for root, _, files in os.walk(source):
        for file in files:
            if not file.lower().endswith(".png"):
                continue

            src_path = Path(root) / file
            folder_name = Path(root).name
            target_folder_name = mapping.get(folder_name, folder_name)

            try:
                created_local = datetime.fromtimestamp(src_path.stat().st_ctime)
                msk_time = convert_to_moscow_time(created_local, local_tz)
                shift = get_shift(msk_time)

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

                compress_or_convert_image(dst_path, convert_to_jpeg, jpeg_quality, delete_original_png)
                logging.info(f"{action}: {src_path} → {dst_path} ({shift}, {msk_time})")

            except Exception as e:
                logging.error(f"Ошибка при обработке {src_path}: {e}")

def main():
    config_path = Path(__file__).parent / "config.json"
    mapping_path = Path(__file__).parent / "mapping.csv"

    config = load_config(config_path)
    mapping = load_mapping(mapping_path)

    logging.info("=== Начало сортировки и обработки скриншотов ===")
    process_files(config, mapping)
    logging.info("=== Завершено ===")

if __name__ == "__main__":
    main()
