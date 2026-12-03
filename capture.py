import os

import win32gui
import win32process
from PIL import Image, ImageGrab
import pygetwindow as gw

import game_window


def _foreground_is_own_window() -> bool:
    try:
        _, pid = win32process.GetWindowThreadProcessId(win32gui.GetForegroundWindow())
        return pid == os.getpid()
    except Exception:
        return False


def grab_active_window(game_process: str = None) -> Image.Image:
    """Скриншот активного окна. Если на переднем плане наше же окно (панель/оверлей/попап —
    так бывает сразу после запуска программы) и известен процесс игры — снимаем окно игры,
    а не свою плашку. Если ничего определить не удалось — скриншот всего экрана."""
    try:
        if game_process and _foreground_is_own_window():
            found = game_window.find_window_by_process(game_process)
            if found:
                left, top, right, bottom = found[2]
                return ImageGrab.grab(bbox=(max(left, 0), max(top, 0), right, bottom), all_screens=True)
        win = gw.getActiveWindow()
        if win is not None and win.width > 0 and win.height > 0:
            box = (
                max(win.left, 0),
                max(win.top, 0),
                win.left + win.width,
                win.top + win.height,
            )
            return ImageGrab.grab(bbox=box, all_screens=True)
    except Exception:
        pass
    return ImageGrab.grab(all_screens=True)
