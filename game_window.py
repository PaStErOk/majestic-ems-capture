import time

import psutil
import win32con
import win32gui
import win32process


def find_window_by_process(process_name: str):
    """Возвращает (hwnd, title, rect) самого большого видимого окна процесса, либо None."""
    matches = []

    def cb(hwnd, _):
        if not win32gui.IsWindowVisible(hwnd):
            return
        _, pid = win32process.GetWindowThreadProcessId(hwnd)
        try:
            name = psutil.Process(pid).name()
        except Exception:
            return
        if name.lower() != process_name.lower():
            return
        rect = win32gui.GetWindowRect(hwnd)
        w, h = rect[2] - rect[0], rect[3] - rect[1]
        if w > 200 and h > 200:  # отсекаем служебные окна самого процесса
            matches.append((hwnd, win32gui.GetWindowText(hwnd), rect))

    win32gui.EnumWindows(cb, None)
    if not matches:
        return None
    matches.sort(key=lambda m: (m[2][2] - m[2][0]) * (m[2][3] - m[2][1]), reverse=True)
    return matches[0]


def focus_window(hwnd) -> bool:
    """Принудительно переводит фокус ввода на окно (например, игру) перед отправкой
    синтетических нажатий клавиш — иначе они могут улететь не туда: например, в наш
    же попап/панель, если он оставался в фокусе после клика по кнопке.

    Важно: после SetForegroundWindow нужна небольшая пауза перед проверкой —
    смена фокуса не мгновенна, немедленная проверка даёт ложное "не сработало"."""
    try:
        if win32gui.IsIconic(hwnd):
            win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)
        win32gui.SetForegroundWindow(hwnd)
    except Exception:
        return False
    time.sleep(0.05)
    return win32gui.GetForegroundWindow() == hwnd
