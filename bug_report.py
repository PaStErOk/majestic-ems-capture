"""Текст сообщения об ошибке и ссылка на уже заполненную форму GitHub Issues. Сама программа
ничего не отправляет: для этого пришлось бы зашить в неё ключ доступа, который смог бы достать
любой. Человек видит весь текст и нажимает «отправить» в браузере под своим аккаунтом."""
import csv
import platform
import re
import urllib.parse
from pathlib import Path

from version import REPO

NEW_ISSUE = f"https://github.com/{REPO}/issues/new"
MAX_URL = 7000  # длиннее GitHub и браузеры принимают ненадёжно
DESCRIBE = "(напишите здесь)"


def redact(text: str, private_paths=()) -> str:
    """Убирает то, что не стоит публиковать: пути на компьютере и Discord ID."""
    for path, label in private_paths:
        for variant in (str(path), str(path).replace("\\", "\\\\"), str(path).replace("\\", "/")):
            if len(variant) > 3:
                text = text.replace(variant, label)
    text = re.sub(r"(?i)([a-z]:[\\/]+users[\\/]+)[^\\/'\"]+", r"\1<имя>", text)
    return re.sub(r"(?<!\d)\d{17,20}(?!\d)", "<ID>", text)


def recent_errors(logs_dir: Path, limit: int = 8) -> list:
    try:
        with open(logs_dir / "actions_log.csv", encoding="utf-8-sig", newline="") as f:
            rows = list(csv.reader(f, delimiter=";"))[1:]
    except Exception:
        return []
    bad = [row for row in rows if len(row) > 3 and row[2] not in ("ok", "")]
    return [f"{row[0]} | {row[1]} | {row[2]} | {row[3][:200]}" for row in bad[-limit:]]


def template(logs_dir: Path, version: str, mode: str = "", private_paths=()) -> str:
    errors = recent_errors(logs_dir)
    details = [f"Версия: {version}", f"Система: {platform.system()} {platform.release()} ({platform.version()})"]
    if mode:
        details.append(f"Режим: {mode}")
    details.append("Последние ошибки и предупреждения из журнала:" if errors else "Ошибок в журнале нет.")
    text = (f"### Что случилось\n{DESCRIBE}\n\n### Что делали перед этим\n\n\n### Сведения\n"
            + "\n".join(details + errors))
    return redact(text, private_paths)


def issue_url(title: str, body: str):
    """(ссылка, поместился ли текст целиком). Если нет — текст нужно вставить из буфера."""
    def make(text):
        # без labels: у людей без прав в репозитории ссылка с метками может открыть 404
        return NEW_ISSUE + "?" + urllib.parse.urlencode({"title": title, "body": text})

    url = make(body)
    if len(url) <= MAX_URL:
        return url, True
    return make("Вставьте сюда скопированный текст (Ctrl+V)."), False
