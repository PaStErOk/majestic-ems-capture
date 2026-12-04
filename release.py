"""Готовит релиз для GitHub Actions: тег, название и описание (notes.md).
main -> релиз vX.Y.Z; dev -> предварительный релиз vX.Y.Z-dev.N."""
import os
import re
import subprocess
import sys
from pathlib import Path

from version import VERSION

ROOT = Path(__file__).resolve().parent


# добавляется в описание каждого релиза
REQUIREMENTS = """### Для работы требуется русский OCR в Windows
Ставится один раз. PowerShell от имени администратора:
```
Add-WindowsCapability -Online -Name "Language.OCR~~~ru-RU~0.0.1.0"
```
После установки перезапустите программу. Если OCR нет, программа сама предложит его установить."""


def section(changelog: str, version: str) -> str:
    m = re.search(rf"^## {re.escape(version)}[^\S\n]*[^\n]*\n(.*?)(?=^## |\Z)", changelog, re.M | re.S)
    if not m or not m.group(1).strip():
        raise SystemExit(f"В CHANGELOG.md нет описания версии {version}")
    return m.group(1).strip()


def _git(*args) -> str:
    done = subprocess.run(["git", *args], cwd=ROOT, capture_output=True, encoding="utf-8")
    return done.stdout.strip() if done.returncode == 0 else ""


def commits() -> str:
    """Коммиты после прошлого релиза из main (или последние 20, если релизов ещё не было)."""
    last = _git("describe", "--tags", "--abbrev=0", "--match", "v*", "--exclude", "*-dev*", "HEAD")
    span = [f"{last}..HEAD"] if last else ["-20"]
    return _git("log", "--no-merges", "--pretty=- %s (%h)", *span)


def prepare(branch: str, run_number: str):
    """(тег, название, предварительный ли, описание)."""
    test = branch != "main"
    tag = f"v{VERSION}-dev.{run_number}" if test else f"v{VERSION}"
    title = f"{VERSION} — проверочная сборка {run_number}" if test else f"Версия {VERSION}"
    notes = section((ROOT / "CHANGELOG.md").read_text(encoding="utf-8"), VERSION)
    notes += "\n\n" + REQUIREMENTS
    if test:
        notes = ("⚠️ **Проверочная сборка из ветки dev: ещё не проверена и может работать нестабильно.**\n"
                 "Проверенные версии выходят без пометки Pre-release.\n\n") + notes
    listed = commits()
    if listed:
        notes += f"\n\n### Коммиты\n{listed}"
    return tag, title, test, notes + "\n"


if __name__ == "__main__":
    tag, title, test, notes = prepare(sys.argv[1], sys.argv[2])
    (ROOT / "notes.md").write_text(notes, encoding="utf-8")
    # зашивается в exe: по этому тегу программа понимает, есть ли релиз новее
    (ROOT / "build_info.py").write_text(f'TAG = "{tag}"\n', encoding="utf-8")
    output = f"tag={tag}\ntitle={title}\nprerelease={'true' if test else 'false'}\n"
    with open(os.environ.get("GITHUB_OUTPUT", os.devnull), "a", encoding="utf-8") as f:
        f.write(output)
    sys.stdout.buffer.write(output.encode("utf-8"))
