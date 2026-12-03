"""Формирование отчётов: расчёт (report_week / report_rank / gov_report), шапка и сохранение
в reports/. Каждая run_* возвращает (текст, путь к файлу, предупреждения)."""
import re
from datetime import datetime
from pathlib import Path

import gov_report
import report_rank
import report_week


def _wrap_report(body: str, profile, identity: str) -> str:
    """Оформляет отчёт как в примере: 1. <@ID> | Имя | статик | Стаж; 2. Ранг; [3. ссылка];
    «Проделанная работа:» + тело; «Итого»; последней строкой — пинг роли."""
    if not profile:
        return body
    parts = [f"<@{profile['user_id']}>"] + ([identity] if identity else []) + [f"Стаж: {profile['stazh']}"]
    lines = [f"1. {' | '.join(parts)}", f"2. Ранг: {profile['rank']}"]
    n = 3
    if profile.get("link"):
        lines.append(f"{n}. {profile['link']}")
        n += 1
    lines.append(f"{n}. Проделанная работа:")
    n += 1

    body = body.rstrip("\n")
    totals = list(re.finditer(r"^(?:Общее количество баллов|Всего баллов):\s*(-?\d+)\s*$", body, re.M))
    if totals:
        last = totals[-1]
        body = body[:last.start()] + f"{n}. Итого: {last.group(1)} б." + body[last.end():]
        n += 1
    out = "\n".join(lines) + "\n\n" + body
    roles = profile.get("role_ids") or []
    if roles:
        out += "\n\n" + f"{n}. " + "   ".join(f"<@&{r}>" for r in roles)
    return out + "\n"


def _save(text: str, reports_dir: Path, prefix: str) -> Path:
    reports_dir.mkdir(parents=True, exist_ok=True)
    path = reports_dir / f"{prefix}_{datetime.now():%Y-%m-%d}.txt"
    path.write_text(text, encoding="utf-8")
    return path


def run_week_report(root: Path, reports_dir: Path, departments=None, profile=None, identity="",
                    window=None):
    """departments — список из pm/di/vvk/mem; None = все. Пустой список — только «Прочее»."""
    body, warnings = report_week.build(root, departments, window)
    text = _wrap_report(body, profile, identity)
    return text, _save(text, reports_dir, "Week_Report"), warnings


def run_rank_report(root: Path, reports_dir: Path, profile=None, identity=""):
    body, warnings = report_rank.build(root)
    text = _wrap_report(body, profile, identity)
    return text, _save(text, reports_dir, "Rank_Report"), warnings


def run_gov_report(root: Path, reports_dir: Path, logs_dir: Path, prices_path: Path, number: str,
                   department: str, links: dict, person: str, pings: str, window=None, quantities=None):
    text, warnings = gov_report.build(logs_dir, prices_path, number, department, links, person, pings, window, quantities)
    return text, _save(text, reports_dir, "Gov_Week_Report"), warnings
