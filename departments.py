"""Дополнительные режимы скринов, которые включаются галочкой отдела в «Настройках».
Выбор хранится в Logs/departments.json."""
import json
from pathlib import Path

EVENTS_MODE = "МП"
WAVE_MODE = "Гос. волна"
# режимы без распознавания действий: режим -> папка в «Не обработанные скрины»
SIMPLE_MODES = {EVENTS_MODE: "МП", WAVE_MODE: "Гос. волна"}
EVENTS_FOLDER = SIMPLE_MODES[EVENTS_MODE]

# отдел -> (подпись галочки, режимы, которые он добавляет, разделы выплат GOV)
DEPARTMENT_MODES = {
    "mem": ("MEM (режим «МП»)", (EVENTS_MODE,), ()),
    "di": ("DI (выплаты DI)", (WAVE_MODE,), ("di",)),
    "had": ("HAD (выплаты HAD)", (WAVE_MODE,), ("had",)),
    "vvk": ("ВВК — врач высшей категории (DI и HAD)", (WAVE_MODE,), ("di", "had")),
    "ss": ("СС — старший состав (DI и HAD)", (WAVE_MODE,), ("di", "had")),
}


def gov_sections(enabled) -> set:
    """Какие разделы выплат показывать в GOV-отчёте. Без галочек — DI, как раньше."""
    return {s for key in enabled if key in DEPARTMENT_MODES for s in DEPARTMENT_MODES[key][2]} or {"di"}


def load(logs_dir: Path) -> set:
    try:
        saved = json.loads((logs_dir / "departments.json").read_text(encoding="utf-8-sig"))
        return {key for key in saved if key in DEPARTMENT_MODES}
    except Exception:
        return set()


def save(logs_dir: Path, enabled):
    logs_dir.mkdir(parents=True, exist_ok=True)
    (logs_dir / "departments.json").write_text(json.dumps(sorted(enabled)), encoding="utf-8")


def modes(base_modes, enabled) -> list:
    extra = [mode for key, (_, added, _s) in DEPARTMENT_MODES.items() if key in enabled for mode in added]
    return list(base_modes) + list(dict.fromkeys(extra))
