import time

import psutil
import win32con
import win32gui
import win32process


# окно игры меньше этого размера не запоминаем (заставки, служебные окна)
_CACHE_MIN_W, _CACHE_MIN_H = 800, 450
_cache = {}  # имя процесса -> hwnd найденного окна игры


def _window_info(hwnd, process_name: str, names: dict):
    """(hwnd, title, rect), если это видимое окно нужного процесса, иначе None."""
    try:
        if not win32gui.IsWindowVisible(hwnd):
            return None
        _, pid = win32process.GetWindowThreadProcessId(hwnd)
        if pid not in names:
            try:
                names[pid] = psutil.Process(pid).name().lower()
            except Exception:
                names[pid] = ""
        if names[pid] != process_name.lower():
            return None
        rect = win32gui.GetWindowRect(hwnd)
        return hwnd, win32gui.GetWindowText(hwnd), rect
    except Exception:
        return None


def _size(info):
    rect = info[2]
    return rect[2] - rect[0], rect[3] - rect[1]


def find_window_by_process(process_name: str):
    """Возвращает (hwnd, title, rect) самого большого видимого окна процесса, либо None.
    Найденное окно запоминается: полный перебор всех окон системы идёт, только пока игра
    не найдена или запомненное окно пропало."""
    names = {}
    cached = _cache.get(process_name)
    if cached is not None:
        info = _window_info(cached, process_name, names)
        if info is not None:
            w, h = _size(info)
            if w >= _CACHE_MIN_W and h >= _CACHE_MIN_H:
                return info
        _cache.pop(process_name, None)

    matches = []

    def cb(hwnd, _):
        info = _window_info(hwnd, process_name, names)
        if info is not None:
            w, h = _size(info)
            if w > 200 and h > 200:  # отсекаем служебные окна самого процесса
                matches.append(info)

    win32gui.EnumWindows(cb, None)
    if not matches:
        return None
    best = max(matches, key=lambda m: _size(m)[0] * _size(m)[1])
    w, h = _size(best)
    if w >= _CACHE_MIN_W and h >= _CACHE_MIN_H:
        _cache[process_name] = best[0]
    return best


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
    for _ in range(10):  # под нагрузкой смена фокуса занимает дольше
        time.sleep(0.05)
        if win32gui.GetForegroundWindow() == hwnd:
            return True
    return False
