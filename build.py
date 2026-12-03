"""Сборка dist/MajesticCapture.exe через PyInstaller (только на Windows)."""
import os
from pathlib import Path

import PyInstaller.__main__

from apppaths import DEFAULT_FILES

ROOT = Path(__file__).resolve().parent

args = [str(ROOT / "main.py"), "--name=MajesticCapture", "--onefile", "--noconsole", "--clean", "--noconfirm",
        f"--distpath={ROOT / 'dist'}", f"--workpath={ROOT / 'build'}", f"--specpath={ROOT / 'build'}"]
for name in DEFAULT_FILES:
    args.append(f"--add-data={ROOT / name}{os.pathsep}{Path(name).parent.as_posix()}")
# эти пакеты подгружают свои части динамически — берём целиком те, что установлены
for package in ("winocr", "winrt", "winsdk", "tzdata", "tzlocal"):
    try:
        __import__(package)
    except ImportError:
        continue
    args.append(f"--collect-all={package}")

PyInstaller.__main__.run(args)
