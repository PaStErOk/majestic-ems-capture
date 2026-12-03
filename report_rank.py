"""Отчёт на ранг: накопительные логи Logs/*_log.csv и скрины из «Повышение»."""
from pathlib import Path

import report_data as data

SCREEN_ORDER = ["таблетки", "ПМП", "вакцинация", "медкарты"]
SEPARATOR = "==========================="


def _block(title, lines):
    return [title, *lines, SEPARATOR] if lines else []


def _duties(duties, prices):
    lines, total_points = [], 0
    for duty in duties:
        day_h, night_h, day_p, night_p = data.duty_points(duty, prices)
        parts = []
        if day_h:
            parts.append(f"дневная {day_h:.2f} ч" + (f" {{{day_p} баллов}}" if day_p else ""))
        if night_h:
            parts.append(f"ночная {night_h:.2f} ч" + (f" {{{night_p} баллов}}" if night_p else ""))
        if not parts:
            continue  # меньше 30 минут — не засчитывается
        total = day_p + night_p
        total_points += total
        total_text = f" — итого {total} баллов" if total else ""
        link_part = f" — {duty.link}" if duty.link else ""
        lines.append(f"{duty.kind} {duty.location or ''}: {', '.join(parts)}{total_text}{link_part}")
    return _block("Дежурства:", lines), total_points


def _screens(stats, prices):
    lines, total_points = [], 0
    for section in SCREEN_ORDER:
        section_lines = []
        for code, times in stats.get(section, {}).items():
            parts = []
            for key, label in (("day", "День"), ("night", "Ночь")):
                count = times.get(key, 0)
                if not count:
                    continue
                points = count * prices[section][code][key]
                total_points += points
                parts.append(f"{label} {{{count} - {points} баллов}}" if points else f"{label} {{{count}}}")
            if parts:
                section_lines.append(f"{code}: " + " | ".join(parts))
        lines += _block(section.capitalize() + ":", section_lines)
    return lines, total_points


def _others(entries, prices):
    lines, total_points = [], 0
    for entry in entries:
        points = entry.points if entry.points is not None else prices["прочее"].get(entry.event, 0)
        total_points += points
        lines.append((f"{entry.event} {{{points} баллов}}" if points else entry.event)
                     + (f" — {entry.link}" if entry.link else ""))
    return _block("Прочее:", lines), total_points


def _di(entries, prices):
    lines, total_points = [], 0
    for e in entries:
        unit = prices.get("DI", {}).get(e.event, e.points or 0)  # цена из редактора главнее
        points = unit * e.qty
        total_points += points
        link_part = f" — {e.link}" if e.link else ""
        if not points:
            lines.append(e.event + (f" {{{e.qty} шт.}}" if e.qty > 1 else "") + link_part)
        elif e.qty > 1:
            lines.append(f"{e.event} {{{unit} × {e.qty} = {points} баллов}}{link_part}")
        else:
            lines.append(f"{e.event} {{{points} баллов}}{link_part}")
    return _block("DI:", lines), total_points


def _mem(entries, prices):
    done, missed, total_points = [], [], 0
    for e in entries:
        label = f"{e.event}: «{e.name}»" if e.name else e.event
        if not e.conducted:
            missed.append(f"{label} — {e.link}")
            continue
        points = data.mem_points(e, prices)
        total_points += points
        done.append(f"{label} {{{points} баллов}} — {e.link}" if points else f"{label} — {e.link}")
    lines = _block(f"MEM (проведено мероприятий: {len(done)}):", done)
    lines += _block(f"Не проведённые мероприятия MEM ({len(missed)}, баллы не начисляются):", missed)
    return lines, total_points


def build(root: Path):
    """Возвращает (текст, предупреждения)."""
    warnings = []
    prices = data.load_prices(root)

    def log(kind):
        return data.load_log(root, kind, "", warnings)

    sections = [
        _duties(log("duty"), prices),
        _screens(data.count_screens(root, "Повышение"), prices),
        _others(log("others"), prices),
        _di(log("di"), prices),
        _mem(log("mem"), prices),
    ]
    lines = [line for part, _ in sections for line in part]
    lines.append(f"Всего баллов: {sum(points for _, points in sections)}")
    return "\n".join(lines), warnings
