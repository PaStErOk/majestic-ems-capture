import csv
import json
import time
import zoneinfo
from datetime import datetime
from pathlib import Path

import keyboard

import game_window
import jsonio
import loglock

MSK = zoneinfo.ZoneInfo("Europe/Moscow")

LOCATIONS = {
    "ELSH": {
        "duty": "ПМ", "type": "ELSH", "folder": "Дежурство город",
        "start": "Встал на дежурство в ELSH",
        "cont": "Продолжил дежурство в ELSH",
        "end": "Закончил дежурство в ELSH",
    },
    "SH": {
        "duty": "ПМ", "type": "Sandy Shores", "folder": "Дежурство пригород",
        "start": "Встал на дежурство в SH",
        "cont": "Продолжил дежурство в SH",
        "end": "Закончил дежурство в SH",
    },
    "PB": {
        "duty": "ПМ", "type": "Paleto Bay", "folder": "Дежурство пригород",
        "start": "Встал на дежурство в PB",
        "cont": "Продолжил дежурство в PB",
        "end": "Закончил дежурство в PB",
    },
    "ПМП": {
        "duty": "ПМП", "type": "", "folder": "Дежурство ПМП",
        "start": "Встал на дежурство ПМП",
        "cont": "Продолжил дежурство на ПМП",
        "end": "Закончил дежурство на ПМП",
    },
}

STAGE_KEY = {"start": "start", "cont": "cont", "end": "end"}

# все символы, которые в принципе могут быть напечатаны в /f-сообщениях — используются
# для аварийной "разлипки" клавиш, если что-то (например, крэш игры) прервёт отправку
# посередине и Windows будет считать одну из них всё ещё зажатой.
_ALL_MESSAGE_CHARS = set("/f ")
for _loc in LOCATIONS.values():
    for _stage_text in (_loc["start"], _loc["cont"], _loc["end"]):
        _ALL_MESSAGE_CHARS.update(_stage_text.lower())
_SAFETY_KEYS = list(_ALL_MESSAGE_CHARS) + ["t", "enter", "up"]


def _release_stuck_keys():
    for k in _SAFETY_KEYS:
        try:
            keyboard.release(k)
        except Exception:
            pass

DUTY_LOG_HEADER = [
    "Дата и время", "Дежурство", "Тип дежурства", "Ссылка на сообщение", "Отстоял (часы:минуты)",
    "Перерывы между скринами"
]


def focus_game(process_name: str) -> bool:
    """Находит окно игры и принудительно переводит на него фокус ввода. Вызывать перед
    любой отправкой клавиш в игру (T/Enter/стрелка) — без этого клавиши могут через раз
    улетать в наш же попап/панель, если она осталась в фокусе после клика по кнопке."""
    result = game_window.find_window_by_process(process_name)
    if result is None:
        return False
    hwnd, _, _ = result
    ok = game_window.focus_window(hwnd)
    if ok:
        time.sleep(0.15)  # дать игре обработать смену фокуса перед вводом
    return ok


def send_faction_message(text: str):
    """Открывает чат клавишей T, печатает /f <text>, отправляет Enter."""
    _release_stuck_keys()  # подчищаем то, что могло "залипнуть" с прошлого раза
    try:
        keyboard.press_and_release("t")
        time.sleep(0.25)
        keyboard.write(f"/f {text}")
        time.sleep(0.15)
        keyboard.press_and_release("enter")
        time.sleep(0.4)
    finally:
        _release_stuck_keys()


def open_phone():
    try:
        keyboard.press_and_release("up")
        time.sleep(1.2)
    finally:
        try:
            keyboard.release("up")
        except Exception:
            pass


def _state_path(logs_dir: Path) -> Path:
    return logs_dir / "duty_state.json"


def _load_state(logs_dir: Path):
    path = _state_path(logs_dir)
    if not path.exists():
        return None
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return None


def _save_state(logs_dir: Path, state: dict):
    jsonio.write_json(_state_path(logs_dir), state, indent=None)


def _clear_state(logs_dir: Path):
    path = _state_path(logs_dir)
    if path.exists():
        path.unlink()


def load_active_shift(logs_dir: Path):
    """Возвращает состояние текущего (незакрытого) дежурства, либо None, если дежурство
    сейчас не идёт. Используется, чтобы группировать обычные F9-скрины по дежурствам."""
    return _load_state(logs_dir)


def shift_folder_name(state: dict) -> str:
    start_dt = datetime.fromisoformat(state["start"])
    loc = LOCATIONS[state["location_code"]]
    label = loc["type"] or state["location_code"]
    return f"{start_dt.strftime('%Y-%m-%d %H-%M')} {label}"


def elapsed_str(state: dict) -> str:
    start_dt = datetime.fromisoformat(state["start"])
    now = datetime.now(MSK)
    return _format_hhmm((now - start_dt).total_seconds())


def _format_hhmm(delta_seconds: float) -> str:
    total_minutes = max(int(delta_seconds // 60), 0)
    h, m = divmod(total_minutes, 60)
    return f"{h:02d}:{m:02d}"


def _append_duty_row(path: Path, row: list):
    with loglock.LOCK:
        is_new = not path.exists()
        with open(path, "a", newline="", encoding="utf-8") as f:
            writer = csv.writer(f, delimiter=";")
            if is_new:
                writer.writerow(DUTY_LOG_HEADER)
            writer.writerow(row)


def _shot_times(state: dict) -> list:
    return [datetime.fromisoformat(t) for t in state.get("shots") or [state["start"]]]


def find_gaps(times: list, max_gap_min: int) -> str:
    """Перерывы между соседними скринами этапов длиннее нормы: «13:00–13:50, …»."""
    return ", ".join(f"{a:%H:%M}–{b:%H:%M}" for a, b in zip(times, times[1:])
                     if (b - a).total_seconds() > max_gap_min * 60)


def minutes_since_shot(state: dict, now=None) -> int:
    now = now or datetime.now(MSK)
    return int((now - _shot_times(state)[-1]).total_seconds() // 60)


def handle_stage(location_code: str, stage: str, logs_dir: Path, also_rank: bool = False,
                 max_gap_min: int = 35):
    """Обрабатывает нажатие Встал/Продолжил/Закончил. Возвращает (текст_сообщения, note)."""
    loc = LOCATIONS[location_code]
    text = loc[STAGE_KEY[stage]]
    now = datetime.now(MSK)
    note = ""

    if stage == "start":
        state = _load_state(logs_dir)
        if state is not None:
            note = "⚠️ предыдущее дежурство не было закрыто ('Закончил') — состояние перезаписано"
        _save_state(logs_dir, {
            "location_code": location_code,
            "start": now.isoformat(),
            "shots": [now.isoformat()],
        })
    elif stage == "cont":
        state = _load_state(logs_dir)
        if state is not None and state.get("location_code") == location_code:
            state["shots"] = [t.isoformat() for t in _shot_times(state)] + [now.isoformat()]
            _save_state(logs_dir, state)
    elif stage == "end":
        state = _load_state(logs_dir)
        if state is None or state.get("location_code") != location_code:
            note = "⚠️ не найдено начало дежурства для этой локации — часы не посчитаны, запись в CSV не создана"
        else:
            start_dt = datetime.fromisoformat(state["start"])
            elapsed = (now - start_dt).total_seconds()
            duration_str = _format_hhmm(elapsed)
            gaps = "" if location_code == "ПМП" else find_gaps(_shot_times(state) + [now], max_gap_min)
            row = [now.strftime("%Y-%m-%d %H:%M:%S"), loc["duty"], loc["type"], "", duration_str, gaps]
            _append_duty_row(logs_dir / "duty_log_week.csv", row)
            if also_rank:
                _append_duty_row(logs_dir / "duty_log.csv", row)
            _clear_state(logs_dir)
            note = f"✅ дежурство: {duration_str} ({loc['duty']} {loc['type']})".strip()
            if elapsed < 30 * 60:
                note += " ⚠️ меньше 30 мин — в баллы не пойдёт"
            if gaps:
                note += f"\n⚠️ перерывы между скринами: {gaps}"

    return text, note
