import ctypes
import time
import tkinter as tk
from pathlib import Path

import game_window

DEBUG_LOG = Path(__file__).resolve().parent / "overlay_debug.log"

GWL_EXSTYLE = -20
WS_EX_LAYERED = 0x00080000
WS_EX_TRANSPARENT = 0x00000020
GA_ROOT = 2

HWND_TOPMOST = -1
SWP_NOMOVE = 0x0002
SWP_NOSIZE = 0x0001
SWP_NOACTIVATE = 0x0010

user32 = ctypes.windll.user32
user32.GetWindowLongPtrW.restype = ctypes.c_longlong
user32.GetWindowLongPtrW.argtypes = [ctypes.c_void_p, ctypes.c_int]
user32.SetWindowLongPtrW.restype = ctypes.c_longlong
user32.SetWindowLongPtrW.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_longlong]
user32.GetAncestor.restype = ctypes.c_void_p
user32.GetAncestor.argtypes = [ctypes.c_void_p, ctypes.c_uint]
user32.SetWindowPos.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_uint]


class Overlay:
    """Тонкая полупрозрачная плашка поверх игры: локация, хоткеи, последний статус.

    Игра (GTA5.exe) сама агрессивно удерживает себя над всеми окнами (судя по всему,
    переподнимает себя почти каждый кадр) — обычного "-topmost" и редких проверок
    недостаточно, оверлей просто мигает и в среднем проигрывает. Поэтому вместо
    единоразового topmost держим окно наверху принудительно ~30 раз в секунду
    (SetWindowPos + HWND_TOPMOST) — при такой частоте мигание не заметно глазу.
    Плюс позиционируемся относительно реального окна процесса игры, а не
    фиксированных координат монитора — переживает смену разрешения/позиции игры.
    """

    def __init__(self, parent, cfg: dict):
        self.cfg = cfg
        self.process_name = cfg.get("attach_to_process", "")
        self.center_horizontal = cfg.get("center_horizontal", True)
        self.offset_x = cfg.get("offset_x", cfg.get("x", 20))
        self.top_margin = cfg.get("top_margin", cfg.get("offset_y", cfg.get("y", 20)))
        self.overlay_w = cfg.get("width", 280)
        self.overlay_h = cfg.get("height", 100)
        self.game_rect = (0, 0, 1920, 1080)  # (x, y, w, h) — обновится при первом _refind_game

        self.win = tk.Toplevel(parent)
        self.win.overrideredirect(True)
        self.win.attributes("-topmost", True)
        self.win.geometry(f"{self.overlay_w}x{self.overlay_h}+{self.offset_x}+{self.top_margin}")

        bg = cfg.get("bg", "#101010")
        fg = cfg.get("fg", "#ffffff")
        self.win.configure(bg=bg)

        self.mode_var = tk.StringVar(value="Режим: —")
        self.hint_var = tk.StringVar(value="F9 скрин · F10 дежурство · F11 планшет · F12 режим")
        self.status_var = tk.StringVar(value="Готов")

        tk.Label(self.win, textvariable=self.mode_var, bg=bg, fg=fg,
                 font=("Segoe UI", 11, "bold"), anchor="w").pack(fill="x", padx=8, pady=(6, 0))
        tk.Label(self.win, textvariable=self.hint_var, bg=bg, fg="#a0a0a0",
                 font=("Segoe UI", 8), anchor="w", wraplength=self.overlay_w - 16).pack(fill="x", padx=8, pady=(2, 0))
        tk.Label(self.win, textvariable=self.status_var, bg=bg, fg=fg,
                 font=("Segoe UI", 9), anchor="w", wraplength=self.overlay_w - 16, justify="left").pack(
            fill="x", padx=8, pady=(4, 6)
        )

        self._hwnd = None
        self._visible = True
        self._last_pos = None
        self._debug = bool(cfg.get("debug", False))
        if self._debug:
            DEBUG_LOG.write_text(f"[{time.time()}] Overlay создан, cfg={cfg}\n", encoding="utf-8")
        # окно игры ищем сразу и ставим оверлей уже на правильное место, до первого показа
        self._update_game_rect()
        self._place()
        self.win.after(50, self._apply_window_styles)
        self.win.after(100, self._refind_game)
        self.win.after(150, self._reassert_loop)

    def _log(self, msg):
        if self._debug:
            with open(DEBUG_LOG, "a", encoding="utf-8") as f:
                f.write(f"[{time.time():.2f}] {msg}\n")

    def _real_hwnd(self):
        if self._hwnd is None:
            child = self.win.winfo_id()
            root_hwnd = user32.GetAncestor(child, GA_ROOT)
            self._hwnd = root_hwnd or child
        return self._hwnd

    def _apply_window_styles(self):
        # ВАЖНО: заставляем Tk полностью дорисовать содержимое (текст лейблов) ДО того,
        # как окно станет layered/alpha — иначе Windows может закэшировать пустую
        # ещё-не-прорисованную картинку и окно навсегда останется невидимым, хотя
        # формально будет существовать и считаться видимым.
        try:
            self.win.update()
        except Exception:
            pass
        try:
            self.win.attributes("-alpha", self.cfg.get("alpha", 235) / 255)
            self._log(f"alpha applied hwnd_child={self.win.winfo_id()}")
        except Exception as e:
            self._log(f"alpha FAILED: {e}")

        if not self.cfg.get("click_through", True):
            return
        try:
            hwnd = self._real_hwnd()
            style = user32.GetWindowLongPtrW(hwnd, GWL_EXSTYLE)
            user32.SetWindowLongPtrW(hwnd, GWL_EXSTYLE, style | WS_EX_LAYERED | WS_EX_TRANSPARENT)
            self._log(f"click-through applied hwnd={hwnd} style_before=0x{style & 0xffffffff:08x}")
        except Exception as e:
            self._log(f"click-through FAILED: {e}")

    def _update_game_rect(self):
        """Ищет окно игры по процессу и запоминает его прямоугольник. Мелкие окна (заставки,
        служебные окна процесса) игнорируем: иначе оверлей «центрируется» по ним и уезжает
        в угол, пока игра не развернулась."""
        if not self.process_name:
            return
        min_w, min_h = self.cfg.get("min_game_size", [800, 450])
        try:
            result = game_window.find_window_by_process(self.process_name)
            if not result:
                return
            _, title, rect = result
            w, h = rect[2] - rect[0], rect[3] - rect[1]
            if w < min_w or h < min_h:
                self._log(f"refind: окно {w}x{h} слишком мелкое, игнорируем (title={title!r})")
                return
            new_rect = (rect[0], rect[1], w, h)
            if new_rect != self.game_rect:
                self._log(f"game_rect: {self.game_rect} -> {new_rect} (title={title!r})")
                self.game_rect = new_rect
        except Exception as e:
            self._log(f"refind FAILED: {e}")

    def _refind_game(self):
        self._update_game_rect()
        self.win.after(self.cfg.get("refind_interval_ms", 2000), self._refind_game)

    def _target_pos(self):
        gx, gy, gw, gh = self.game_rect
        if self.center_horizontal:
            x = gx + (gw - self.overlay_w) // 2
        else:
            x = gx + self.offset_x
        y = gy + self.top_margin
        return x, y

    def _place(self):
        """Позицию задаём самим Tk (geometry), а не только через SetWindowPos: иначе Tk при
        любом пересчёте размера возвращает окно на «свои» координаты (+20+15) — то самое
        залипание в углу — и борется с нашей принудительной расстановкой."""
        x, y = self._target_pos()
        if (x, y) != self._last_pos:
            self.win.geometry(f"{self.overlay_w}x{self.overlay_h}+{x}+{y}")
            self._last_pos = (x, y)
            self._log(f"place -> ({x},{y}) game_rect={self.game_rect}")

    def _reassert_loop(self):
        if self._visible:
            try:
                self._place()
                hwnd = self._real_hwnd()
                # только z-order (поверх игры); позицию не трогаем — её держит geometry()
                user32.SetWindowPos(hwnd, HWND_TOPMOST, 0, 0, 0, 0, SWP_NOACTIVATE | SWP_NOSIZE | SWP_NOMOVE)
            except Exception as e:
                self._log(f"reassert FAILED: {e}")
        self.win.after(self.cfg.get("reassert_interval_ms", 30), self._reassert_loop)

    def set_mode(self, mode: str):
        self.mode_var.set(f"Режим: {mode}")
        self._log(f"set_mode called -> {mode!r}, mode_var now = {self.mode_var.get()!r}")

    def set_hint(self, text: str):
        self.hint_var.set(text)

    def set_status(self, text: str):
        first_line = text.split("\n")[0]
        self.status_var.set(first_line)
        self._log(f"set_status called -> {first_line!r}")

    def set_capture_hidden(self, hidden: bool):
        try:
            self.win.attributes("-alpha", 0.0 if hidden else self.cfg.get("alpha", 235) / 255)
        except Exception as e:
            self._log(f"set_capture_hidden FAILED: {e}")

    def set_visible(self, visible: bool):
        self._visible = visible
        if visible:
            self.win.deiconify()
        else:
            self.win.withdraw()
