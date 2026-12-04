import csv
import zoneinfo
from datetime import datetime
from pathlib import Path

import gov_report
import jsonio
import loglock

MSK = zoneinfo.ZoneInfo("Europe/Moscow")

HEADER = ["Дата и время", "Вид события", "Ссылка на сообщение", "Баллы"]

# действие -> базовые баллы
DI_EVENTS = {
    "Собеседование": 25,
    "Проведение инструктажа": 30,
    "Подача гос. волны": 25,  # умножается на количество
    "Присутствие на подаче гос. волны": 15,
    "Рассмотрение электронной заявки на трудоустройство": 20,
    "Проведение экзамена (рассмотрение рез-в теста)": 25,
    "Проверка отчета на повышения IN": 25,
}

# действие -> баллы по умолчанию
INSTRUCTOR_EVENTS = {
    "Проверка отчёта на повышение сотрудников PM": 25,
    "Проверка дежурства сотрудников PM": 10,
    "Подача гос. волны": 15,
    "Сбор брифинга отдела PM": 15,
}

OTHERS_EVENTS = [
    "Выполненные поручения от ГВ / ЗГВ",
    "Участие в МП/крафт/поставке",
    "Обследование пациента на выезде в КПЗ",
]


# MEM: вид события -> баллы по умолчанию (лежат и в prices.json -> "MEM"; там их можно править)
MEM_ADMIN_MP = "Стак и проведение Админ МП"
MEM_INTERNAL = "Проведение внутренних мероприятий ЕМС"
MEM_EVENTS = {
    MEM_ADMIN_MP: 20,
    MEM_INTERNAL: 30,
}
MEM_HEADER = ["Дата и время", "Вид события", "Ссылка на сообщение", "Баллы", "Название мероприятия", "Проведено"]


def now_msk_str() -> str:
    return datetime.now(MSK).strftime("%Y-%m-%d %H:%M:%S")


def parse_dt(dt_str: str) -> str:
    """Проверяет/нормализует дату. Принимает 'ГГГГ-ММ-ДД ЧЧ:ММ' или полный формат с секундами."""
    dt_str = dt_str.strip()
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M"):
        try:
            dt = datetime.strptime(dt_str, fmt)
            return dt.strftime("%Y-%m-%d %H:%M:%S")
        except ValueError:
            continue
    raise ValueError(f"Неверный формат даты: {dt_str!r} (ожидается ГГГГ-ММ-ДД ЧЧ:ММ)")


def _append_row(path: Path, row, header=HEADER):
    with loglock.LOCK:
        is_new = not path.exists()
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "a", newline="", encoding="utf-8") as f:
            writer = csv.writer(f, delimiter=";")
            if is_new:
                writer.writerow(header)
            writer.writerow(row)


DI_HEADER = HEADER + ["Статик кандидата"]
DI_COUNTED = (gov_report.WAVE_EVENT,) + gov_report.REPORT_EVENTS  # события, где указывают количество
HAD_HEADER = ["Дата и время", "Вид работы", "Ссылка на сообщение", "Количество"]
HAD_MIN_REQUESTS = 5


def log_had(logs_dir: Path, dt_str: str, event: str, link: str, amount: str = ""):
    """Работа HAD для GOV-отчёта. amount — часы для адм. дежурства, запросы для перекличек."""
    dt_str = parse_dt(dt_str)
    if event not in gov_report.HAD_PAYMENTS:
        raise ValueError(f"Неизвестный вид работы: {event!r}")
    amount = str(amount).strip()
    value = int(amount) if amount.isdigit() else 0
    if event == gov_report.HAD_ADMIN_DUTY:
        if value < 1:
            raise ValueError("Укажи число полных часов")
    elif event == gov_report.HAD_RADIO:
        if value < HAD_MIN_REQUESTS:
            raise ValueError(f"Нужно минимум {HAD_MIN_REQUESTS} запросов за сеанс")
    else:
        value = 1
    _append_row(logs_dir / "had_log_week.csv", [dt_str, event, link, value], HAD_HEADER)


def log_di(logs_dir: Path, dt_str: str, event: str, link: str, count=None, also_rank: bool = False,
           candidate: str = ""):
    dt_str = parse_dt(dt_str)
    base_points = DI_EVENTS[event]
    if event in DI_COUNTED and count:
        points_field = f"{base_points},{count}"
    else:
        points_field = str(base_points)
    row = [dt_str, event, link, points_field, candidate]
    _append_row(logs_dir / "di_log_week.csv", row, DI_HEADER)
    if also_rank:
        _append_row(logs_dir / "di_log.csv", row, DI_HEADER)


def log_instructor(logs_dir: Path, dt_str: str, event: str, link: str, points: int):
    dt_str = parse_dt(dt_str)
    row = [dt_str, event, link, points]
    _append_row(logs_dir / "instructor_log_week.csv", row)


def log_others(logs_dir: Path, dt_str: str, event: str, link: str, points=None, also_rank: bool = False):
    dt_str = parse_dt(dt_str)
    row = [dt_str, event, link, points if points is not None else ""]
    _append_row(logs_dir / "others_log_week.csv", row)
    if also_rank:
        _append_row(logs_dir / "others_log.csv", row)


def _load_prices(prices_path: Path) -> dict:
    return jsonio.read_json(prices_path)


def instructor_points(prices_path: Path, event: str) -> int:
    """Баллы события инструктора из прайса (его правят в редакторе), иначе значение по умолчанию."""
    default = INSTRUCTOR_EVENTS.get(event, 0)
    try:
        return _load_prices(prices_path).get("инструктор", {}).get(event, default)
    except Exception:
        return default


def list_mem_names(prices_path: Path) -> list:
    """Названия внутренних мероприятий, которые уже проводились (новые — первыми)."""
    try:
        names = list(_load_prices(prices_path).get("MEM", {}).get("Мероприятия", {}).keys())
    except Exception:
        return []
    return list(reversed(names))


def _register_mem_name(prices_path: Path, name: str):
    """Заносит новое название мероприятия в prices.json (MEM > Мероприятия) с баллами по
    умолчанию — чтобы их потом можно было поправить в редакторе баллов. Повтор того же
    названия ничего не меняет (баллы за повтор те же)."""
    prices = _load_prices(prices_path)
    mem = prices.setdefault("MEM", {})
    names = mem.setdefault("Мероприятия", {})
    if name in names:
        return
    names[name] = mem.get(MEM_INTERNAL, MEM_EVENTS[MEM_INTERNAL])
    jsonio.write_json(prices_path, prices)


def log_mem(logs_dir: Path, dt_str: str, event: str, link: str, name: str = "",
            points=None, also_rank: bool = False, prices_path: Path = None, conducted: bool = True):
    """Баллы в лог пишутся только если заданы вручную; иначе поле пустое и отчёт берёт
    баллы из prices.json на момент формирования отчёта (так их можно править задним числом)."""
    dt_str = parse_dt(dt_str)
    if event not in MEM_EVENTS:
        raise ValueError(f"Неизвестный вид MEM-события: {event!r}")
    name = name.strip()
    if event == MEM_INTERNAL:
        if not name:
            raise ValueError("Укажи название мероприятия")
        if prices_path is not None and conducted:  # в прайс заносим только проведённые
            _register_mem_name(prices_path, name)
    else:
        name = ""
    row = [dt_str, event, link, points if points is not None else "", name, "да" if conducted else "нет"]
    _append_row(logs_dir / "mem_log_week.csv", row, MEM_HEADER)
    if also_rank:
        _append_row(logs_dir / "mem_log.csv", row, MEM_HEADER)
