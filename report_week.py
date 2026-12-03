"""Недельный отчёт: дежурства и события из Logs/*_log_week.csv, скрины из «Недельник»."""
from collections import defaultdict
from pathlib import Path

import report_data as data

DEPARTMENTS = ("pm", "di", "vvk", "mem")  # «Прочее» входит в отчёт всегда
DUTY_ORDER = ["ELSH", "Sandy Shores", "Paleto Bay", "ПМП"]
PMP_PILL = "Выдача таблетки на выезде ПМП"
PMP_VACCINE = "Вакцинация на выезде ПМП"
PMP_CANCEL = "Отмена ПМП"
# считаются в разделах «Таблетки» и «Вакцинация», в вызовы второй раз не идут
NOT_CALLS = (PMP_PILL, PMP_VACCINE)


def _bp(points, template=" ({} б.)"):
    """Баллы в тексте только если они не нулевые: ноль не пишем, но сама строка остаётся."""
    return template.format(points) if points else ""


def _head(title, points):
    return f"{title} (всего {points} б.):" if points else f"{title}:"


def _item(price_text, link):
    """Строка списка: «- 30 б. — ссылка»; без баллов — «- ссылка»."""
    pieces = [x for x in (price_text, link) if x]
    return "- " + " — ".join(pieces) if pieces else "- (без ссылки)"


def _hours(hours):
    h = int(hours)
    return f"{h:02}:{int(round((hours - h) * 60)):02}"


def _count_total(count, points):
    parts = [f"{count} шт."] + ([f"итого {points} б."] if points else [])
    return "[" + ", ".join(parts) + "]"


def _group(entries, key):
    groups = defaultdict(list)
    for entry in entries:
        groups[key(entry)].append(entry)
    return groups


def _duty_section(duties, prices):
    groups = _group(duties, lambda d: d.location or d.kind)
    ordered = [g for g in DUTY_ORDER if g in groups] + sorted(g for g in groups if g not in DUTY_ORDER)
    lines, total_points, total_hours = [], 0, 0.0
    for name in ordered:
        group_lines, group_points, group_hours = [], 0, 0.0
        for duty in groups[name]:
            day_h, night_h, day_p, night_p = data.duty_points(duty, prices)
            parts = []
            if day_h:
                parts.append(f"дневная {_hours(day_h)}{_bp(day_p)}")
            if night_h:
                parts.append(f"ночная {_hours(night_h)}{_bp(night_p)}")
            if not parts:
                continue  # меньше 30 минут — не засчитывается
            total = day_p + night_p
            group_points += total
            group_hours += day_h + night_h
            total_part = f" [итого {total} б.]" if len(parts) > 1 and total else ""
            link_part = f" — {duty.link}" if duty.link else ""
            group_lines.append(f"- {', '.join(parts)}{total_part}{link_part}")
        total_points += group_points
        total_hours += group_hours
        if group_lines:
            lines += [f"{name} ({_bp(group_points, '{} б., ')}{_hours(group_hours)} ч.):", *group_lines, ""]
    if lines:
        lines = [f"Дежурства ({_bp(total_points, 'всего {} б., ')}{_hours(total_hours)} ч.):", *lines, ""]
    return lines, total_points


def _screen_section(title, rows):
    """rows — [(код, {"day": шт, "night": шт}, цены)]."""
    lines, section = [], 0
    for code, times, price in rows:
        d, n = times.get("day", 0), times.get("night", 0)
        if not d and not n:
            continue
        dp = d * price["day"] if d else 0
        np = n * price["night"] if n else 0
        section += dp + np
        parts = []
        if d:
            parts.append(f"День {d} шт.{_bp(dp)}")
        if n:
            parts.append(f"Ночь {n} шт.{_bp(np)}")
        total_part = f" [{dp + np} б.]" if len(parts) > 1 and dp + np else ""
        lines.append(f"- {code}: {' / '.join(parts)}{total_part}")
    if lines:
        lines = [_head(title, section), *lines, ""]
    return lines, section


def _calls_section(stats, prices):
    day = night = cancelled = day_p = night_p = cancel_p = 0
    for code, times in stats.get("ПМП", {}).items():
        if code in NOT_CALLS:
            continue
        d, n = times.get("day", 0), times.get("night", 0)
        price = prices["ПМП"][code]
        if code == PMP_CANCEL:
            cancelled += d + n
            cancel_p += d * price["day"] + n * price["night"]
        else:
            day += d
            night += n
            day_p += d * price["day"]
            night_p += n * price["night"]
    total = day_p + night_p + cancel_p
    lines = []
    if day:
        lines.append(f"- Дневные вызовы: {day} шт.{_bp(day_p)}")
    if night:
        lines.append(f"- Ночные вызовы: {night} шт.{_bp(night_p)}")
    if cancelled:
        lines.append(f"- Отменённые вызовы: {cancelled} шт.{_bp(cancel_p)}")
    if lines:
        lines = ["Вызовы (ПМП):", *lines] + ([f"Итого по вызовам: {total} б."] if total else []) + [""]
    return lines, total


def _event_section(title, entries, default_prices):
    """«Прочее» и ВВК: события по видам, по строке на каждую ссылку."""
    lines, section = [], 0
    for event, records in _group(entries, lambda e: e.event).items():
        group_lines, group_points = [], 0
        for record in records:
            points = record.points if record.points is not None else default_prices.get(event, 0)
            group_points += points
            group_lines.append(_item(f"{points} б." if points else "", record.link))
        section += group_points
        lines += [f"{event} [итого {group_points} б.]:" if group_points else f"{event}:", *group_lines, ""]
    if lines:
        lines = [_head(title, section), *lines, ""]
    return lines, section


def _di_section(entries, prices):
    lines, section = [], 0
    for event, records in _group(entries, lambda e: e.event).items():
        group_lines, group_points = [], 0
        for record in records:
            unit = prices.get("DI", {}).get(event, record.points or 0)  # цена из редактора главнее
            total = unit * record.qty
            group_points += total
            if total:
                text = f"{unit} б. × {record.qty} = {total} б." if record.qty > 1 else f"{unit} б."
            else:
                text = f"{record.qty} шт." if record.qty > 1 else ""
            group_lines.append(_item(text, record.link))
        section += group_points
        lines += [f"{event} [итого {group_points} б.]:" if group_points else f"{event}:", *group_lines, ""]
    if lines:
        lines = [_head("Работа DI", section), *lines, ""]
    return lines, section


def _mem_section(entries, prices):
    lines, section = [], 0
    for event, records in _group([e for e in entries if e.conducted], lambda e: e.event).items():
        scored = [(data.mem_points(r, prices), r) for r in records]
        group_points = sum(p for p, _ in scored)
        section += group_points
        lines.append(f"{event} {_count_total(len(records), group_points)}:")
        for name, items in _group(scored, lambda item: item[1].name).items():
            if name:
                lines.append(f"«{name}» {_count_total(len(items), sum(p for p, _ in items))}:")
            lines += [_item(f"{p} б." if p else "", r.link) for p, r in items]
        lines.append("")
    if lines:
        lines = [_head("Работа MEM", section), *lines, ""]
    missed = [e for e in entries if not e.conducted]
    if missed:
        lines.append("Не проведённые мероприятия MEM (баллы не начисляются):")
        for title, records in _group(missed, lambda e: f"«{e.name}»" if e.name else e.event).items():
            lines += [f"{title} [{len(records)} шт.]:", *[_item("", r.link) for r in records], ""]
    return lines, section


def build(root: Path, departments=None, window=None):
    """departments — список из pm/di/vvk/mem, None = все. window — (начало, конец) недели по МСК:
    записи журналов вне её в отчёт не идут. Возвращает (текст, предупреждения)."""
    chosen = set(DEPARTMENTS if departments is None else departments)
    warnings = []
    prices = data.load_prices(root)

    def log(kind, department=None):
        if department and department not in chosen:
            return []
        return data.load_log(root, kind, "_week", warnings, window)

    stats = data.count_screens(root, "Недельник") if "pm" in chosen else {}

    def rows(section, pmp_code=None):
        found = [(code, times, prices[section][code]) for code, times in stats.get(section, {}).items()]
        if pmp_code and pmp_code in stats.get("ПМП", {}):
            found.append((pmp_code, stats["ПМП"][pmp_code], prices["ПМП"][pmp_code]))
        return found

    sections = [
        _duty_section(log("duty", "pm"), prices),
        _screen_section("Таблетки", rows("таблетки", PMP_PILL)),
        _screen_section("Вакцинация", rows("вакцинация", PMP_VACCINE)),
        _calls_section(stats, prices),
        _screen_section("Мед. карты", rows("медкарты")),
        _event_section("Прочее", log("others"), prices["прочее"]),
        _di_section(log("di", "di"), prices),
        _event_section("Работа ВВК", log("instructor", "vvk"), prices["инструктор"]),
        _mem_section(log("mem", "mem"), prices),
    ]
    lines = [line for part, _ in sections for line in part]
    lines.append(f"Общее количество баллов: {sum(points for _, points in sections)}")
    return "\n".join(lines), warnings
