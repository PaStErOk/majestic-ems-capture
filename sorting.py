"""Сортировка скринов по категориям и сменам (день/ночь). Настройки — config.json и
mapping.csv в папке Scripts/Sorting или Scripts/Sorting_Rank.
"""
import csv
import json
import os
import re
import shutil
from datetime import datetime, time, timedelta
from pathlib import Path

from tzlocal import get_localzone
from zoneinfo import ZoneInfo
from PIL import Image


def load_config(config_path: Path):
    with open(config_path, "r", encoding="utf-8-sig") as f:
        return json.load(f)


def load_mapping(csv_path: Path):
    mapping = {}
    if csv_path.exists():
        with open(csv_path, "r", encoding="utf-8-sig") as f:
            reader = csv.DictReader(f)
            for row in reader:
                mapping[row["code"]] = row["name"]
    return mapping


def _convert_to_moscow_time(local_dt, local_tz):
    msk_tz = ZoneInfo("Europe/Moscow")
    if local_dt.tzinfo is None:
        local_dt = local_dt.replace(tzinfo=local_tz)
    return local_dt.astimezone(msk_tz)


_MSK = ZoneInfo("Europe/Moscow")
# время съёмки записано в имени файла до миллисекунд («…-2026-11-10-18-06-05-[105].png»)
_NAME_TS = re.compile(r"-(\d{4})-(\d{2})-(\d{2})-(\d{2})-(\d{2})-(\d{2})-\[\d{3}\]")


def week_window(now=None):
    """Неделя отчёта по МСК, в которой мы сейчас: с субботы 20:00 до следующей субботы 19:59:59.
    Возвращает (начало, конец) — конец не включительно."""
    now = (now or datetime.now(_MSK)).astimezone(_MSK)
    start = (now - timedelta(days=(now.weekday() - 5) % 7)).replace(hour=20, minute=0, second=0, microsecond=0)
    if start > now:  # суббота, но ещё нет 20:00 — идёт прошлая неделя
        start -= timedelta(days=7)
    return start, start + timedelta(days=7)


def window_for_close(close_date):
    """Неделя по дате её закрытия (суббота, 20:00 МСК). Если дата не суббота — берём ближайшую
    субботу не раньше неё. Возвращает (начало, конец) — конец не включительно."""
    close_date = close_date + timedelta(days=(5 - close_date.weekday()) % 7)
    end = datetime(close_date.year, close_date.month, close_date.day, 20, 0, tzinfo=_MSK)
    return end - timedelta(days=7), end


def default_close_date(now=None):
    """Дата закрытия недели, которую обычно имеют в виду: с субботы 20:00 до конца понедельника
    (МСК) — только что закрытая неделя, со вторника — текущая."""
    moment = (now or datetime.now(_MSK)).astimezone(_MSK)
    start, end = week_window(moment)
    tuesday = (start + timedelta(days=3)).replace(hour=0, minute=0)
    return (start if moment < tuesday else end).date()


def last_closed_date(now=None):
    """Дата закрытия последней уже закрытой недели."""
    return week_window(now)[0].date()


def _shot_time(path: Path) -> datetime:
    """Когда сделан скрин (локальное время ПК): из имени файла, иначе время создания файла.
    Время создания ненадёжно (копирование/восстановление папки обновляет его), поэтому имя главнее."""
    m = _NAME_TS.search(path.name)
    if m:
        return datetime(*(int(g) for g in m.groups()))
    return datetime.fromtimestamp(path.stat().st_ctime)


def _get_shift(msk_datetime):
    weekend = msk_datetime.weekday() >= 5
    hour = msk_datetime.time()
    if weekend:
        return "День" if time(12, 0) <= hour < time(20, 0) else "Ночь"
    return "День" if time(10, 0) <= hour < time(20, 0) else "Ночь"


def _compress_or_convert_image(image_path: Path, log, convert_to_jpeg=False, jpeg_quality=85, delete_original_png=False):
    try:
        img = Image.open(image_path)
        if convert_to_jpeg:
            if img.mode in ("RGBA", "LA"):
                bg = Image.new("RGB", img.size, (255, 255, 255))
                bg.paste(img, mask=img.split()[-1])
                img = bg
            else:
                img = img.convert("RGB")
            new_path = image_path.with_suffix(".jpg")
            img.save(new_path, format="JPEG", quality=jpeg_quality, optimize=True)
            log(f"Создан JPEG ({jpeg_quality}%): {new_path}")
            if delete_original_png:
                try:
                    os.remove(image_path)
                    log(f"Удалён оригинальный PNG: {image_path}")
                except Exception as e:
                    log(f"Не удалось удалить PNG {image_path}: {e}")
        else:
            if img.mode not in ("RGB", "RGBA"):
                img = img.convert("RGBA")
            temp_path = image_path.with_suffix(".tmp.png")
            img.save(temp_path, format="PNG", optimize=True, compress_level=9)
            os.replace(temp_path, image_path)
            log(f"Сжатие PNG выполнено: {image_path}")
    except Exception as e:
        log(f"Ошибка при обработке {image_path}: {e}")


# папки, которых нет в mapping.csv (в баллы не идут), но чьи скрины всё равно нужны в результате;
# список можно переопределить ключом "extra_folders" в config.json сортировки
DEFAULT_EXTRA_FOLDERS = ["Дежурство город", "Дежурство пригород", "Дежурство ПМП", "Скрин планшета"]


def _process_files(config, mapping, config_dir: Path, log, window=None):
    source = (config_dir / config["source_dir"]).resolve()
    output = (config_dir / config["output_dir"]).resolve()
    move_files = config.get("move_files", False)
    convert_to_jpeg = config.get("convert_to_jpeg", False)
    jpeg_quality = config.get("jpeg_quality", 85)
    delete_original_png = config.get("delete_original_png", False)

    if config.get("auto_detect_timezone", True):
        local_tz = get_localzone()
    else:
        local_tz = ZoneInfo(config.get("timezone_local", "UTC"))

    log(f"Используется локальный часовой пояс: {local_tz}")

    allowed = set(mapping) | set(config.get("extra_folders", DEFAULT_EXTRA_FOLDERS))
    count = 0
    skipped = 0
    ignored = 0
    for root, _, files in os.walk(source):
        for file in files:
            if not file.lower().endswith(".png"):
                continue
            src_path = Path(root) / file
            folder_name = Path(root).name
            if mapping and folder_name not in allowed:
                ignored += 1  # служебные папки: «на проверку», корзина, копии по сменам и т. п.
                continue
            target_folder_name = mapping.get(folder_name, folder_name)
            try:
                created_local = _shot_time(src_path)
                msk_time = _convert_to_moscow_time(created_local, local_tz)
                if window and not (window[0] <= msk_time < window[1]):
                    skipped += 1  # скрин не из этой недели — остаётся в папке, в недельник не идёт
                    continue
                shift = _get_shift(msk_time)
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

                _compress_or_convert_image(dst_path, log, convert_to_jpeg, jpeg_quality, delete_original_png)
                log(f"{action}: {src_path} -> {dst_path} ({shift}, {msk_time})")
                count += 1
            except Exception as e:
                log(f"Ошибка при обработке {src_path}: {e}")
    if ignored:
        log(f"Пропущено файлов из служебных папок: {ignored}")
    return count, skipped


def run_sort(config_dir: Path, window=None):
    """config_dir — папка с config.json/mapping.csv (Scripts/Sorting или Scripts/Sorting_Rank).
    window — (начало, конец) по МСК: скрины вне окна пропускаются (для недельника).
    Возвращает (count, lines, skipped): сколько файлов обработано, текстовый лог по шагам и
    сколько скринов пропущено как «не из этой недели».
    Также дописывает config_dir/sorting_log.txt."""
    config = load_config(config_dir / "config.json")
    mapping = load_mapping(config_dir / "mapping.csv")

    log_path = config_dir / "sorting_log.txt"
    lines = []

    def log(msg):
        lines.append(msg)
        with open(log_path, "a", encoding="utf-8") as f:
            f.write(f"{datetime.now().strftime('%Y-%m-%d %H:%M:%S')} - INFO - {msg}\n")

    log("=== Начало сортировки и обработки скриншотов ===")
    if window:
        log(f"Неделя (МСК): {window[0]:%d.%m.%Y %H:%M} — {window[1]:%d.%m.%Y %H:%M}")
    count, skipped = _process_files(config, mapping, config_dir, log, window)
    log(f"=== Завершено ({count} файлов" + (f", пропущено вне недели: {skipped}" if window else "") + ") ===")
    return count, lines, skipped
