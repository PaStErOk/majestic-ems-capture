"""Дополнительные режимы скринов, которые включаются галочкой отдела в «Настройках».
Выбор хранится в Logs/departments.json."""
import json
from pathlib import Path

EVENTS_MODE = "МП"
EVENTS_FOLDER = "МП"

# отдел -> (подпись галочки, режим, который он добавляет)
DEPARTMENT_MODES = {
    "mem": ("Я работаю в MEM (режим «МП»)", EVENTS_MODE),
    "had": ("Я работаю в HAD (выплаты GOV)", None),  # режима не добавляет
}


def load(logs_dir: Path) -> set:
    try:
        saved = json.loads((logs_dir / "departments.json").read_text(encoding="utf-8"))
        return {key for key in saved if key in DEPARTMENT_MODES}
    except Exception:
        return set()


def save(logs_dir: Path, enabled):
    logs_dir.mkdir(parents=True, exist_ok=True)
    (logs_dir / "departments.json").write_text(json.dumps(sorted(enabled)), encoding="utf-8")


def modes(base_modes, enabled) -> list:
    return list(base_modes) + [mode for key, (_, mode) in DEPARTMENT_MODES.items() if mode and key in enabled]
