import subprocess
from pathlib import Path
from tkinter import messagebox

SCRIPT_DIR = Path(__file__).resolve().parent
TMP_BAT = SCRIPT_DIR / "_tmp_launch.bat"


def launch(item: dict, project_root: Path):
    """Запускает существующий .py/.bat скрипт в отдельном окне консоли.

    ВАЖНО: не склеиваем "chcp && python ... && pause" в одну строку для cmd /c —
    subprocess на Windows дважды экранирует кавычки (list2cmdline + свой разбор
    cmd.exe), из-за чего команда обрывается и консоль мгновенно закрывается.
    Вместо этого пишем обычный временный .bat-файл и запускаем только его —
    там кавычки только одни, никакой путаницы.
    """
    full_path = (project_root / item["path"]).resolve()

    if item.get("confirm"):
        ok = messagebox.askyesno(
            "Подтверждение",
            f"Точно выполнить «{item['label']}»?\nЭто может удалить файлы (см. сам скрипт).",
        )
        if not ok:
            return

    if not full_path.exists():
        messagebox.showerror("Ошибка", f"Файл не найден:\n{full_path}")
        return

    if full_path.suffix.lower() == ".py":
        bat_text = (
            "@echo off\r\n"
            "chcp 65001>nul\r\n"
            f'cd /d "{full_path.parent}"\r\n'
            f'python "{full_path}"\r\n'
            "echo.\r\n"
            "pause\r\n"
        )
        TMP_BAT.write_text(bat_text, encoding="utf-8")
        subprocess.Popen(
            ["cmd", "/c", str(TMP_BAT)],
            cwd=str(full_path.parent),
            creationflags=subprocess.CREATE_NEW_CONSOLE,
        )
    else:
        subprocess.Popen(
            ["cmd", "/c", str(full_path)],
            cwd=str(full_path.parent),
            creationflags=subprocess.CREATE_NEW_CONSOLE,
        )
