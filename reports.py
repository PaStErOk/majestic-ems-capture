"""Запускает существующие Week_Report.py/Rank_Report.py/gov_week_report.py как процесс
(без видимого окна консоли) вместо переписывания их логики расчёта баллов заново —
риск тихой ошибки в расчётах слишком высок, чтобы транскрибировать вручную.
Автоматически отвечает на финальный вопрос "сохранить?" и читает сохранённый файл,
чтобы показать полный текст отчёта в GUI."""
import os
import re
import subprocess
import sys
from datetime import datetime
from pathlib import Path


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


def _run(script_name: str, reporter_dir: Path, reports_dir: Path, filename_prefix: str, confirm_input: str,
         extra_env=None, profile=None, identity=""):
    env = os.environ.copy()
    env["PYTHONIOENCODING"] = "utf-8"
    env.pop("REPORT_DEPARTMENTS", None)
    if extra_env:
        env.update(extra_env)

    proc = subprocess.run(
        [sys.executable, script_name],
        cwd=str(reporter_dir),
        input=confirm_input,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=env,
        timeout=120,
    )

    if proc.returncode != 0:
        raise RuntimeError(f"{script_name} завершился с ошибкой (код {proc.returncode}):\n{proc.stderr or proc.stdout}")

    filename = f"{filename_prefix}_{datetime.now().strftime('%Y-%m-%d')}.txt"
    filepath = reports_dir / filename
    if filepath.exists():
        text = _wrap_report(filepath.read_text(encoding="utf-8"), profile, identity)
        if profile:
            filepath.write_text(text, encoding="utf-8")
    else:
        text = _wrap_report(proc.stdout, profile, identity)  # запасной вариант — хотя бы консольный вывод

    return text, filepath if filepath.exists() else None, proc.stdout


def run_week_report(reporter_dir: Path, reports_dir: Path, departments=None, profile=None, identity=""):
    """departments — список из pm/di/vvk/mem; None = все (как раньше). Пустой список —
    только «Прочее» (передаём 'none', т.к. пустая строка скрипту означала бы «все»)."""
    extra_env = None
    if departments is not None:
        extra_env = {"REPORT_DEPARTMENTS": ",".join(departments) or "none"}
    return _run("Week_Report.py", reporter_dir, reports_dir, "Week_Report", "y\n", extra_env, profile, identity)


def run_rank_report(reporter_dir: Path, reports_dir: Path, profile=None, identity=""):
    return _run("Rank_Report.py", reporter_dir, reports_dir, "Rank_Report", "y\n", profile=profile, identity=identity)


def run_gov_report(reporter_dir: Path, reports_dir: Path, logs_dir: Path, prices_path: Path, number: str,
                   department: str, work_link: str, person: str, pings: str):
    """GOV-отчёт в новом формате (нативно, см. gov_report.py). Старый скрипт
    Scripts/Reporter/gov_week_report.py остаётся на диске, но не используется."""
    import gov_report

    text = gov_report.build(logs_dir, prices_path, number, department, work_link, person, pings)
    reports_dir.mkdir(parents=True, exist_ok=True)
    filepath = reports_dir / f"Gov_Week_Report_{datetime.now().strftime('%Y-%m-%d')}.txt"
    filepath.write_text(text, encoding="utf-8")
    return text, filepath, text
