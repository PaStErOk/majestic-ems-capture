"""Где лежат файлы программы — в обычном запуске и в собранном exe, и создание настроек.

APP_DIR — папка пользователя (конфиги, логи, скрины): рядом с main.py или с exe.
BUNDLE_DIR — откуда брать настройки по умолчанию (в exe они зашиты внутрь).
"""
import importlib
import json
import shutil
import sys
from pathlib import Path

FROZEN = getattr(sys, "frozen", False)
APP_DIR = Path(sys.executable if FROZEN else __file__).resolve().parent
BUNDLE_DIR = Path(getattr(sys, "_MEIPASS", APP_DIR))

# файлы настроек; этот же список использует build.py
DEFAULT_FILES = [
    "config.json",
    "Scripts/Reporter/data/prices.json",
    "Scripts/Reporter/data/gov_prices.json",
    "Scripts/Reporter/data/mapping.csv",
    "Scripts/Sorting/config.json",
    "Scripts/Sorting/mapping.csv",
    "Scripts/Sorting_Rank/config.json",
    "Scripts/Sorting_Rank/mapping.csv",
]


def add_missing(user: dict, default: dict, prefix="") -> list:
    """Дописывает в user ключи, которых в нём нет (вложенные словари — тоже).
    Заданные значения и списки не трогает. Возвращает имена добавленных ключей."""
    added = []
    for key, value in default.items():
        if key not in user:
            user[key] = value
            added.append(prefix + key)
        elif isinstance(value, dict) and isinstance(user[key], dict):
            added += add_missing(user[key], value, f"{prefix}{key}.")
    return added


def ensure_files(app_dir: Path = None, bundle_dir: Path = None) -> list:
    """Создаёт отсутствующие файлы настроек и дописывает в JSON недостающие параметры.
    Возвращает список строк о сделанном (для журнала)."""
    app_dir = app_dir or APP_DIR
    bundle_dir = bundle_dir or BUNDLE_DIR
    notes = []
    if app_dir == bundle_dir:
        return notes
    for name in DEFAULT_FILES:
        source, target = bundle_dir / name, app_dir / name
        if not target.exists():
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, target)
            notes.append(f"создан {name}")
        elif target.suffix == ".json":
            # битый пользовательский JSON не перезаписываем: пусть ошибка будет видна
            user = json.loads(target.read_text(encoding="utf-8-sig"))
            added = add_missing(user, json.loads(source.read_text(encoding="utf-8-sig")))
            if added:
                shutil.copyfile(target, target.with_name(target.name + ".bak"))
                target.write_text(json.dumps(user, ensure_ascii=False, indent=2), encoding="utf-8")
                notes.append(f"{name}: добавлены {', '.join(added)}")
    return notes


# модули, без которых программа не работает: проверка собранного exe
REQUIRED_MODULES = ["keyboard", "winocr", "PIL.ImageGrab", "psutil", "win32gui", "win32process",
                    "pygetwindow", "tzlocal", "tkinter", "panel", "reports", "sorting", "detect",
                    "ssl", "updates", "support_ui", "bug_report", "ocr_setup"]


def selftest() -> int:
    """MajesticCapture.exe --selftest: всё ли попало в сборку. Итог — в selftest.log, код 0/1."""
    lines, failed = [], 0
    for name in REQUIRED_MODULES:
        try:
            importlib.import_module(name)
            lines.append(f"ok   {name}")
        except Exception as e:
            failed += 1
            lines.append(f"FAIL {name}: {e!r}")
    try:  # только сведения: на сборочной машине русского OCR может не быть
        import ocr_setup
        lines.append(f"info русский OCR: {ocr_setup.is_available()}")
    except Exception as e:
        lines.append(f"info русский OCR: {e!r}")
    try:
        from zoneinfo import ZoneInfo
        ZoneInfo("Europe/Moscow")
        lines.append("ok   часовой пояс Europe/Moscow")
    except Exception as e:
        failed += 1
        lines.append(f"FAIL часовой пояс: {e!r}")
    for name in DEFAULT_FILES:
        found = (BUNDLE_DIR / name).exists()
        failed += not found
        lines.append(f"{'ok  ' if found else 'FAIL'} {name}")
    (APP_DIR / "selftest.log").write_text("\n".join(lines), encoding="utf-8")
    return 1 if failed else 0
