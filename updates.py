"""Проверка и установка обновлений из релизов GitHub. Репозиторий открытый, токены не нужны.

Обычный канал берёт только проверенные релизы (ветка main), проверочный — ещё и Pre-release (dev).
Меняется только exe: настройки, скрины и логи лежат рядом и не трогаются.
"""
import hashlib
import json
import os
import re
import shutil
import sys
import urllib.request
from pathlib import Path

import apppaths
import jsonio
from version import REPO, VERSION

API = f"https://api.github.com/repos/{REPO}/releases?per_page=30"
RELEASES_PAGE = f"https://github.com/{REPO}/releases"
DOWNLOAD_PREFIX = f"https://github.com/{REPO}/releases/download/"
EXE_NAME = "MajesticCapture.exe"
DEFAULTS = {"on_start": True, "dev": False}
_TAG = re.compile(r"^v(\d+)\.(\d+)\.(\d+)(?:-dev\.(\d+))?$")


def build_tag() -> str:
    """Тег релиза, из которого собран exe (файл build_info.py создаёт сборка на GitHub)."""
    try:
        import build_info
        return build_info.TAG
    except ImportError:
        return ""


def current_tag() -> str:
    return build_tag() or f"v{VERSION}"


def order(tag: str):
    """Ключ для сравнения версий: v0.2.0-dev.7 < v0.2.0-dev.8 < v0.2.0 < v0.2.1-dev.1.
    Для непонятного тега — None."""
    m = _TAG.match(str(tag))
    if not m:
        return None
    major, minor, patch, run = m.groups()
    return int(major), int(minor), int(patch), 1 if run is None else 0, int(run or 0)


def load_settings(logs_dir: Path) -> dict:
    try:
        saved = jsonio.read_json(logs_dir / "updates.json")
        return {key: bool(saved.get(key, value)) for key, value in DEFAULTS.items()}
    except Exception:
        return dict(DEFAULTS)


def save_settings(logs_dir: Path, settings: dict):
    jsonio.write_json(logs_dir / "updates.json", settings)


def _open(url: str, opener=None, timeout=10):
    request = urllib.request.Request(url, headers={
        "User-Agent": "MajesticCapture", "Accept": "application/vnd.github+json"})
    return (opener or urllib.request.urlopen)(request, timeout=timeout)


def fetch_releases(opener=None) -> list:
    with _open(API, opener) as response:
        return json.loads(response.read().decode("utf-8"))


def find_update(releases: list, current: str, include_dev: bool = False):
    """Самый новый релиз с exe, который новее current; если такого нет — None."""
    best, best_key = None, order(current) or (0, 0, 0, 0, 0)
    for release in releases:
        key = order(release.get("tag_name", ""))
        if key is None or release.get("draft"):
            continue
        test = bool(release.get("prerelease")) or key[3] == 0
        if (test and not include_dev) or key <= best_key:
            continue
        asset = next((a for a in release.get("assets", []) if a.get("name") == EXE_NAME), None)
        if asset is None:
            continue
        digest = str(asset.get("digest") or "")
        best_key = key
        best = {
            "tag": release["tag_name"], "dev": test, "notes": release.get("body") or "",
            "page": f"{RELEASES_PAGE}/tag/{release['tag_name']}",
            "url": asset.get("browser_download_url", ""), "size": asset.get("size"),
            "sha256": digest[7:].lower() if digest.startswith("sha256:") else "",
        }
    return best


def download(info: dict, exe_path: Path, opener=None) -> Path:
    """Скачивает exe рядом с текущим (…exe.new) и сверяет SHA-256 с тем, что сообщает GitHub."""
    if not info["url"].startswith(DOWNLOAD_PREFIX):
        raise ValueError("Адрес файла не из релизов этой программы")
    if not info["sha256"]:
        raise ValueError("GitHub не сообщил контрольную сумму — скачайте файл со страницы релиза")
    target = exe_path.with_name(exe_path.name + ".new")
    digest, size = hashlib.sha256(), 0
    try:
        with _open(info["url"], opener, timeout=30) as response, open(target, "wb") as out:
            while True:
                chunk = response.read(256 * 1024)
                if not chunk:
                    break
                digest.update(chunk)
                size += len(chunk)
                out.write(chunk)
        if digest.hexdigest() != info["sha256"] or (info.get("size") and size != info["size"]):
            raise ValueError("Файл скачался с ошибкой (контрольная сумма не совпала)")
    except BaseException:
        if target.exists():
            target.unlink()
        raise
    return target


def old_path(exe_path: Path) -> Path:
    return exe_path.with_name(exe_path.stem + ".old.exe")


def install(new_path: Path, exe_path: Path) -> Path:
    """Подменяет exe: работающий файл Windows даёт переименовать, но не перезаписать.
    Прежняя версия остаётся рядом (…old.exe). Возвращает путь к ней."""
    old = old_path(exe_path)
    if old.exists():
        old.unlink()
    os.replace(exe_path, old)
    try:
        os.replace(new_path, exe_path)
    except BaseException:
        os.replace(old, exe_path)
        raise
    return old


def selftest_swap() -> int:
    """MajesticCapture.exe --selftest-update (проверка на сборке): подменяет сам себя копией,
    затем пробует скачать последний релиз. Сеть на сборке не обязательна — только пишется в лог."""
    exe = Path(sys.executable)
    lines, code = [f"сборка: {current_tag()}"], 0
    try:
        found = None
        try:
            found = find_update(fetch_releases(), "v0.0.0", include_dev=True)
            probe = exe.with_name("probe.exe")
            downloaded = download(found, probe)
            lines.append(f"ok   скачан {found['tag']}, контрольная сумма совпала")
            downloaded.unlink()
        except Exception as e:
            lines.append(f"skip скачивание: {e!r}")
        copy = exe.with_name(exe.name + ".new")
        shutil.copyfile(exe, copy)
        old = install(copy, exe)
        if not (exe.exists() and old.exists() and not copy.exists()):
            raise RuntimeError("после замены не те файлы")
        lines.append("ok   замена работающего exe")
    except Exception as e:
        lines.append(f"FAIL {e!r}")
        code = 1
    (apppaths.APP_DIR / "selftest_update.log").write_text("\n".join(lines), encoding="utf-8")
    return code
