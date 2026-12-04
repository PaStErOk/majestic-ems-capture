import contextlib
import json
from datetime import datetime, timedelta
import re
import os
import queue
import threading
import time
import tkinter as tk
from tkinter import ttk

import actionlog
import apppaths
import departments
import duty_options
import event_logger
import gov_report
import gov_ui
import sorting
import sound
import support_ui
import updates
import user_profile
import version
from overlay import Overlay

REPORT_DEPARTMENTS = [
    ("pm", "ПМ (дежурства, скрины)"),
    ("di", "DI"),
    ("vvk", "ВВК (инструктор)"),
    ("mem", "MEM"),
]


_CLIPBOARD_KEYCODES = {86: "<<Paste>>", 67: "<<Copy>>", 88: "<<Cut>>", 65: "<<SelectAll>>"}


def _clipboard_virtual_event(keysym, keycode, state):
    """Какое виртуальное событие нужно вызвать вручную для Ctrl+V/C/X/A, либо None.
    Штатные привязки Tk на Windows завязаны на символ клавиши (keysym), поэтому под русской
    раскладкой, где физическая V даёт «М», они не срабатывают. На латинском символе штатная
    привязка сработает сама — тогда вмешиваться нельзя, иначе вставка выполнится дважды."""
    if not (state & 0x0004):  # Control не зажат
        return None
    if keysym.lower() in ("v", "c", "x", "a"):
        return None
    return _CLIPBOARD_KEYCODES.get(keycode)


def _bind_layout_independent_clipboard(root):
    """Ctrl+C/V/X/A под любой раскладкой: для не-латинских символов опираемся на keycode
    (физическую клавишу, от раскладки не зависит)."""
    def handler(event):
        virtual = _clipboard_virtual_event(event.keysym, event.keycode, event.state)
        if virtual is None:
            return
        event.widget.event_generate(virtual)
        return "break"
    root.bind_all("<Key>", handler, add="+")


class Panel:
    def __init__(self, modes, on_duty_stage, logs_dir, sounds_cfg,
                 menu_sections=None, on_menu_launch=None, overlay_cfg=None, prices_path=None,
                 hotkey_labels=None, duty_defaults=None):
        self.duty_defaults = duty_defaults or {}
        self.profile_path = apppaths.APP_DIR / "config.local.json"
        self.is_busy = lambda: False  # main подменяет: идёт ли сейчас какое-то действие
        self.prices_path = prices_path
        hk = {"capture": "F9", "duty": "F10", "tablet": "F11", "cycle_mode": "F12"}
        hk.update(hotkey_labels or {})
        self.hotkey_labels = hk
        self.base_modes = list(modes)
        self.modes = departments.modes(self.base_modes, departments.load(logs_dir))
        self.mode_index = 0
        self.on_duty_stage = on_duty_stage
        self.logs_dir = logs_dir
        self.sounds_cfg = sounds_cfg
        self.menu_sections = menu_sections or []
        self.on_menu_launch = on_menu_launch
        self.ui_queue = queue.Queue()
        self.ui_calls = queue.Queue()
        self.heartbeat = time.time()  # обновляется циклом Tk; по нему сторож видит зависание

        self.root = tk.Tk()
        self.root.title("Majestic Capture")
        # ВАЖНО: главная панель НЕ topmost. Она — дочернее окно overlay (Toplevel(self.root)),
        # и если оба topmost, главная панель (перерисовывается каждые 100мс статусом)
        # периодически перебивает и закрывает свой же оверлей сверху. Оверлею topmost
        # оставляем, панель просто обычное окно — на неё переключаются вручную.
        self.root.geometry("270x260+40+40")
        self.root.resizable(False, False)
        _bind_layout_independent_clipboard(self.root)

        self.overlay = None
        if overlay_cfg and overlay_cfg.get("enabled", False):
            self.overlay = Overlay(self.root, overlay_cfg)
            self.overlay.set_hint(
                f"{hk['capture']} скрин · {hk['duty']} дежурство · "
                f"{hk['tablet']} планшет · {hk['cycle_mode']} режим"
            )
            self.overlay.set_mode(self.modes[self.mode_index])

        tk.Label(self.root, text="Режим (локация):", font=("Segoe UI", 9, "bold")).pack(pady=(8, 2))

        self.mode_var = tk.StringVar(value=self.modes[self.mode_index])
        self.mode_frame = tk.Frame(self.root)
        self.mode_frame.pack()
        self._build_mode_buttons()

        self.status_var = tk.StringVar(value=(
            f"Готов. {hk['capture']} — скрин, {hk['duty']} — дежурство,\n"
            f"{hk['tablet']} — планшет, {hk['cycle_mode']} — след. режим"
        ))
        tk.Label(
            self.root, textvariable=self.status_var, justify="left",
            font=("Segoe UI", 9), wraplength=250, fg="#204060",
        ).pack(pady=(8, 6), padx=6)

        row1 = tk.Frame(self.root)
        row1.pack(pady=(0, 3))
        tk.Button(row1, text=f"Дежурство ({hk['duty']})", width=16, command=self.show_duty_popup).pack(side="left", padx=2)
        tk.Button(row1, text="Меню...", width=10, command=self.show_menu_popup).pack(side="left", padx=2)

        row2 = tk.Frame(self.root)
        row2.pack(pady=(0, 3))
        tk.Button(row2, text="DI-событие", width=13, command=self.show_di_popup).pack(side="left", padx=2)
        tk.Button(row2, text="Инструктор", width=13, command=self.show_instructor_popup).pack(side="left", padx=2)

        row3 = tk.Frame(self.root)
        row3.pack(pady=(0, 6))
        tk.Button(row3, text="Прочее", width=13, command=self.show_others_popup).pack(side="left", padx=2)
        tk.Button(row3, text="MEM-событие", width=13, command=self.show_mem_popup).pack(side="left", padx=2)

        self.root.after(50, self._poll_queue)

    # ---- режим ----
    def _build_mode_buttons(self):
        """Обычные режимы в первом ряду, режимы отделов — во втором (в один ряд не помещаются)."""
        for child in self.mode_frame.winfo_children():
            child.destroy()
        rows = [self.base_modes, [m for m in self.modes if m not in self.base_modes]]
        for names in rows:
            if not names:
                continue
            row = tk.Frame(self.mode_frame)
            row.pack()
            for m in names:
                ttk.Radiobutton(
                    row, text=m, value=m, variable=self.mode_var, command=self._on_mode_pick,
                ).pack(side="left", padx=2)
        self.root.geometry("270x285" if rows[1] else "270x260")

    def apply_departments(self, enabled):
        current = self.current_mode
        new_modes = departments.modes(self.base_modes, enabled)
        if current not in new_modes:
            current = new_modes[0]
        # порядок важен: режим читает и рабочий поток, индекс не должен выйти за список
        self.mode_index = 0
        self.modes = new_modes
        self.mode_index = new_modes.index(current)
        self.mode_var.set(current)
        self._build_mode_buttons()
        if self.overlay:
            self.overlay.set_mode(current)

    def show_settings_popup(self):
        popup = tk.Toplevel(self.root)
        popup.title("Настройки")
        popup.attributes("-topmost", True)
        popup.geometry("+120+80")
        popup.resizable(False, False)
        tk.Label(popup, text="Мои отделы", font=("Segoe UI", 9, "bold")).pack(padx=12, pady=(10, 4), anchor="w")
        enabled = departments.load(self.logs_dir)
        variables = {}

        def changed():
            chosen = {key for key, var in variables.items() if var.get()}
            try:
                departments.save(self.logs_dir, chosen)
            except Exception as e:
                self._report_ui_error("настройки отделов", e)
            self.apply_departments(chosen)

        for key, (label, _, _s) in departments.DEPARTMENT_MODES.items():
            variables[key] = tk.BooleanVar(value=key in enabled)
            ttk.Checkbutton(popup, text=label, variable=variables[key], command=changed).pack(
                anchor="w", padx=16, pady=2)
        tk.Label(popup, text="Обновления", font=("Segoe UI", 9, "bold")).pack(padx=12, pady=(8, 2), anchor="w")
        update_vars = {key: tk.BooleanVar(value=value)
                       for key, value in updates.load_settings(self.logs_dir).items()}

        def save_updates():
            try:
                updates.save_settings(self.logs_dir, {key: var.get() for key, var in update_vars.items()})
            except Exception as e:
                self._report_ui_error("настройки обновлений", e)

        for key, label in (("on_start", "Проверять при запуске"),
                           ("dev", "Предлагать и проверочные сборки (могут работать нестабильно)")):
            ttk.Checkbutton(popup, text=label, variable=update_vars[key], command=save_updates).pack(
                anchor="w", padx=16, pady=2)
        self._support_buttons(popup).pack(padx=12, pady=(4, 0))
        tk.Label(popup, text=f"Сборка: {updates.current_tag()}\n" + version.ABOUT, fg="#505050",
                 justify="left", font=("Segoe UI", 8)).pack(
            padx=12, pady=(10, 0), anchor="w")
        buttons = tk.Frame(popup)
        buttons.pack(pady=10)
        tk.Button(buttons, text="Мой профиль", width=14, command=self.show_profile_popup).pack(side="left", padx=4)
        tk.Button(buttons, text="Закрыть", width=12, command=popup.destroy).pack(side="left", padx=4)

    def _support_buttons(self, parent):
        frame = tk.Frame(parent)
        tk.Button(frame, text="Проверить обновления", width=20,
                  command=lambda: support_ui.check_updates(self)).pack(side="left", padx=2)
        tk.Button(frame, text="Сообщить о баге", width=16,
                  command=lambda: support_ui.show_bug_popup(self)).pack(side="left", padx=2)
        return frame

    # ---- мой профиль ----
    def show_profile_popup(self):
        existing = getattr(self, "_profile_popup", None)
        try:
            if existing is not None and existing.winfo_exists():
                existing.lift()
                return
        except tk.TclError:
            pass
        popup = self._profile_popup = tk.Toplevel(self.root)
        popup.title("Мой профиль")
        popup.attributes("-topmost", True)
        popup.geometry("+120+40")
        popup.resizable(False, False)
        data = user_profile.load(self.duty_defaults, self.logs_dir)
        variables = {key: tk.StringVar(value=data[key]) for key in user_profile.ALL}
        row = [0]

        def next_row():
            row[0] += 1
            return row[0] - 1

        def title(text):
            tk.Label(popup, text=text, font=("Segoe UI", 9, "bold")).grid(
                row=next_row(), column=0, columnspan=2, sticky="w", padx=10, pady=(8, 2))

        def field(key, label, width=44):
            line = next_row()
            tk.Label(popup, text=label).grid(row=line, column=0, sticky="w", padx=(12, 6), pady=1)
            tk.Entry(popup, textvariable=variables[key], width=width).grid(
                row=line, column=1, sticky="w", padx=(0, 12), pady=1)

        def hint(text_var):
            tk.Label(popup, textvariable=text_var, fg="#204060", justify="left", font=("Segoe UI", 8)).grid(
                row=next_row(), column=1, sticky="w", padx=(0, 12))

        title("Кто я")
        field("name", "Имя Фамилия (ник):")
        field("static", "Статик (ID-карты):", 14)
        field("discord_id", "Discord ID:", 26)
        title("Во фракции")
        field("position", "Должность:")
        field("rank", "Ранг:", 14)
        field("department", "Отдел (для GOV):", 14)
        tenure_var, rank_var = tk.StringVar(), tk.StringVar()
        field("joined", "Вступил (МСК, ДД.ММ.ГГГГ ЧЧ:ММ):", 18)
        hint(tenure_var)
        field("promoted", "Последнее повышение (необяз.):", 18)
        hint(rank_var)
        title("ID ролей для пинга (через пробел)")
        field("report_roles", "Недельный и ранг:")
        field("gov_roles", "GOV-отчёт:")
        field("award_roles", "Грамота и медаль:")

        def refresh(*_):
            tenure_var.set(user_profile.tenure_text(variables["joined"].get()))
            rank_var.set(user_profile.rank_text(variables["promoted"].get()))

        variables["joined"].trace_add("write", refresh)
        variables["promoted"].trace_add("write", refresh)
        refresh()
        result_var = tk.StringVar()
        tk.Label(popup, textvariable=result_var, fg="#206020", wraplength=480).grid(
            row=next_row(), column=0, columnspan=2, pady=(6, 0))

        def save():
            try:
                values = user_profile.validate({key: var.get() for key, var in variables.items()})
                user_profile.save(self.profile_path, self.duty_defaults, values)
                self._remember_profile(values)
            except Exception as e:
                result_var.set(f"⚠️ {e}")
                return
            for key, var in variables.items():
                var.set(values[key])
            result_var.set("✅ Сохранено в config.local.json")
            actionlog.log_action(self.logs_dir, "Профиль сохранён", "ok")
            sound.play("log_ok", self.sounds_cfg)

        buttons = tk.Frame(popup)
        buttons.grid(row=next_row(), column=0, columnspan=2, pady=8)
        tk.Button(buttons, text="Сохранить", width=14, command=save).pack(side="left", padx=4)
        tk.Button(buttons, text="Отделы...", width=12, command=self.show_settings_popup).pack(side="left", padx=4)
        tk.Button(buttons, text="Закрыть", width=10, command=popup.destroy).pack(side="left", padx=4)

    def _remember_profile(self, values):
        """Кладёт значения из профиля и в запомненное окнами отчётов (на случай, если раздел
        profile потом удалят из config.local.json)."""
        known = {key: values[source] for key, source in
                 (("rank", "rank"), ("user_id", "discord_id"), ("role_ids", "report_roles")) if values[source]}
        self._save_profile(**known)

    def sync_profile(self, **changes):
        """Переносит в профиль то, что поменяли прямо в окне отчёта / GOV / награды."""
        try:
            user_profile.sync(self.profile_path, self.duty_defaults, self.logs_dir, **changes)
        except Exception as e:
            self._report_ui_error("профиль", e)

    def _on_mode_pick(self):
        self.mode_index = self.modes.index(self.mode_var.get())
        if self.overlay:
            self.overlay.set_mode(self.current_mode)

    def cycle_mode(self):
        self.mode_index = (self.mode_index + 1) % len(self.modes)
        self.mode_var.set(self.modes[self.mode_index])
        if self.overlay:
            self.overlay.set_mode(self.current_mode)

    def toggle_overlay(self):
        if self.overlay:
            self._overlay_visible = not getattr(self, "_overlay_visible", True)
            self.overlay.set_visible(self._overlay_visible)

    @property
    def current_mode(self):
        return self.modes[self.mode_index]

    # ---- статус и вызовы из других потоков (потокобезопасно) ----
    def set_status(self, text: str):
        self.ui_queue.put(text)

    def post(self, fn):
        """Выполнить fn в потоке Tk. Из потоков хоткеев/воркера нельзя дёргать виджеты и
        root.after напрямую: такой вызов блокирует вызывающий поток, пока Tk занят, и может
        заморозить обработку всех горячих клавиш. Поэтому кладём в очередь."""
        self.ui_calls.put(fn)

    @contextlib.contextmanager
    def overlay_hidden(self):
        """На время снимка делает оверлей полностью прозрачным (вызывать из рабочего потока)."""
        if not self.overlay:
            yield
            return
        done = threading.Event()

        def hide():
            self.overlay.set_capture_hidden(True)
            done.set()

        self.post(hide)
        done.wait(1.0)
        time.sleep(0.08)  # дать системе перерисовать экран без оверлея
        try:
            yield
        finally:
            self.post(lambda: self.overlay.set_capture_hidden(False))

    def _report_ui_error(self, where, error):
        actionlog.log_action(self.logs_dir, f"Ошибка интерфейса ({where})", "error", repr(error))

    def _poll_queue(self):
        self.heartbeat = time.time()
        # любая ошибка внутри не должна убивать цикл — иначе статус и хоткеи «замирают»
        try:
            while True:
                text = self.ui_queue.get_nowait()
                try:
                    self.status_var.set(text)
                    if self.overlay:
                        self.overlay.set_status(text)
                except Exception as e:
                    self._report_ui_error("статус", e)
        except queue.Empty:
            pass
        try:
            while True:
                fn = self.ui_calls.get_nowait()
                try:
                    fn()
                except Exception as e:
                    self._report_ui_error("вызов", e)
        except queue.Empty:
            pass
        self.root.after(50, self._poll_queue)

    # ---- попап дежурства ----
    def show_duty_popup(self):
        existing = getattr(self, "_duty_popup", None)
        try:
            if existing is not None and existing.winfo_exists():
                existing.lift()  # окно уже открыто — повторный Num 1 не плодит копии
                return
        except tk.TclError:
            pass
        popup = self._duty_popup = tk.Toplevel(self.root)
        popup.title("Дежурство")
        popup.attributes("-topmost", True)
        popup.geometry("+120+80")

        locations = ["ELSH", "SH", "PB", "ПМП"]
        stages = [("start", "Встал"), ("cont", "Продолжил"), ("end", "Закончил")]

        rank_var = tk.BooleanVar(value=False)

        for row, loc in enumerate(locations):
            tk.Label(popup, text=loc, font=("Segoe UI", 9, "bold")).grid(row=row, column=0, padx=6, pady=4)
            for col, (stage_key, stage_label) in enumerate(stages, start=1):
                def make_cmd(l=loc, s=stage_key):
                    return lambda: (self.on_duty_stage(l, s, rank_var.get()), popup.destroy())
                tk.Button(popup, text=stage_label, width=10, command=make_cmd()).grid(row=row, column=col, padx=4, pady=4)

        ttk.Checkbutton(
            popup, text="Писать также в общий (rank) лог", variable=rank_var
        ).grid(row=len(locations), column=0, columnspan=4, sticky="w", padx=6, pady=(6, 2))

        # что программа сама делает в игре; выбор запоминается
        options = duty_options.load(self.logs_dir, self.duty_defaults)
        option_vars = {key: tk.BooleanVar(value=value) for key, value in options.items()}

        def save_options():
            try:
                duty_options.save(self.logs_dir, {k: v.get() for k, v in option_vars.items()})
            except Exception as e:
                self._report_ui_error("настройки дежурства", e)

        for offset, (key, label) in enumerate((
                ("send_chat", "Писать сообщение в чат фракции (/f)"),
                ("open_phone", "Открывать телефон перед скрином (стрелка вверх)")), start=1):
            ttk.Checkbutton(popup, text=label, variable=option_vars[key], command=save_options).grid(
                row=len(locations) + offset, column=0, columnspan=4, sticky="w", padx=6, pady=(0, 4))

    # ---- попап DI-событий ----
    def show_di_popup(self):
        popup = tk.Toplevel(self.root)
        popup.title("DI-событие")
        popup.attributes("-topmost", True)
        popup.geometry("+120+80")

        events = list(event_logger.DI_EVENTS.keys())
        event_var = tk.StringVar(value=events[0])

        tk.Label(popup, text="Вид события:").grid(row=0, column=0, sticky="w", padx=8, pady=(8, 2))
        combo = ttk.Combobox(popup, textvariable=event_var, values=events, width=48, state="readonly")
        combo.grid(row=1, column=0, columnspan=2, padx=8, pady=2)

        tk.Label(popup, text="Ссылка на сообщение:").grid(row=2, column=0, sticky="w", padx=8, pady=(8, 2))
        link_entry = tk.Entry(popup, width=50)
        link_entry.grid(row=3, column=0, columnspan=2, padx=8, pady=2)

        tk.Label(popup, text="Дата/время (МСК), можно поправить:").grid(row=4, column=0, sticky="w", padx=8, pady=(8, 2))
        dt_entry = tk.Entry(popup, width=50)
        dt_entry.insert(0, event_logger.now_msk_str())
        dt_entry.grid(row=5, column=0, columnspan=2, padx=8, pady=2)

        tk.Label(popup, text="Количество (гос. волны / проверенные отчёты IN):").grid(row=6, column=0, sticky="w", padx=8, pady=(8, 2))
        count_entry = tk.Entry(popup, width=10)
        count_entry.insert(0, "1")
        count_entry.grid(row=7, column=0, sticky="w", padx=8, pady=2)

        rank_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(popup, text="Писать также в общий (rank) лог", variable=rank_var).grid(
            row=8, column=0, columnspan=2, sticky="w", padx=8, pady=(8, 2)
        )

        result_var = tk.StringVar(value="")
        tk.Label(popup, textvariable=result_var, fg="#206020").grid(row=12, column=0, columnspan=2, pady=(2, 8))

        tk.Label(popup, text="Статик кандидата (необязательно, чтобы не посчитать дважды):").grid(
            row=9, column=0, sticky="w", padx=8, pady=(4, 2))
        candidate_entry = tk.Entry(popup, width=14)
        candidate_entry.grid(row=10, column=0, sticky="w", padx=8, pady=2)

        def submit():
            event = event_var.get()
            link = link_entry.get().strip()
            dt_str = dt_entry.get().strip()
            count = None
            candidate = candidate_entry.get().strip() if event in gov_report.HIRE_EVENTS else ""
            if candidate and not candidate.isdigit():
                result_var.set("⚠️ Статик кандидата — только цифры")
                return
            if event in event_logger.DI_COUNTED:
                try:
                    count = int(count_entry.get().strip())
                    if count < 1:
                        raise ValueError
                except ValueError:
                    result_var.set("⚠️ Некорректное количество")
                    return
            try:
                event_logger.log_di(self.logs_dir, dt_str, event, link, count, rank_var.get(), candidate)
            except Exception as e:
                result_var.set(f"⚠️ Ошибка: {e}")
                return
            result_var.set("✅ Записано")
            sound.play("log_ok", self.sounds_cfg)
            link_entry.delete(0, tk.END)
            candidate_entry.delete(0, tk.END)

        tk.Button(popup, text="Записать", command=submit).grid(row=11, column=0, columnspan=2, pady=6)

    # ---- попап событий инструктора ----
    def show_instructor_popup(self):
        popup = tk.Toplevel(self.root)
        popup.title("Работа инструктора")
        popup.attributes("-topmost", True)
        popup.geometry("+120+80")

        events = list(event_logger.INSTRUCTOR_EVENTS.keys())
        event_var = tk.StringVar(value=events[0])

        tk.Label(popup, text="Вид события:").grid(row=0, column=0, sticky="w", padx=8, pady=(8, 2))
        combo = ttk.Combobox(popup, textvariable=event_var, values=events, width=48, state="readonly")
        combo.grid(row=1, column=0, columnspan=2, padx=8, pady=2)

        tk.Label(popup, text="Ссылка на сообщение:").grid(row=2, column=0, sticky="w", padx=8, pady=(8, 2))
        link_entry = tk.Entry(popup, width=50)
        link_entry.grid(row=3, column=0, columnspan=2, padx=8, pady=2)

        tk.Label(popup, text="Дата/время (МСК), можно поправить:").grid(row=4, column=0, sticky="w", padx=8, pady=(8, 2))
        dt_entry = tk.Entry(popup, width=50)
        dt_entry.insert(0, event_logger.now_msk_str())
        dt_entry.grid(row=5, column=0, columnspan=2, padx=8, pady=2)

        points_var = tk.StringVar(value=str(event_logger.instructor_points(self.prices_path, events[0])))

        def on_event_change(*_):
            points_var.set(str(event_logger.instructor_points(self.prices_path, event_var.get())))

        event_var.trace_add("write", on_event_change)

        tk.Label(popup, text="Баллы (можно поправить):").grid(row=6, column=0, sticky="w", padx=8, pady=(8, 2))
        points_entry = tk.Entry(popup, width=10, textvariable=points_var)
        points_entry.grid(row=7, column=0, sticky="w", padx=8, pady=2)

        result_var = tk.StringVar(value="")
        tk.Label(popup, textvariable=result_var, fg="#206020").grid(row=9, column=0, columnspan=2, pady=(2, 8))

        def submit():
            event = event_var.get()
            link = link_entry.get().strip()
            dt_str = dt_entry.get().strip()
            try:
                points = int(points_var.get().strip())
            except ValueError:
                result_var.set("⚠️ Некорректные баллы")
                return
            try:
                event_logger.log_instructor(self.logs_dir, dt_str, event, link, points)
            except Exception as e:
                result_var.set(f"⚠️ Ошибка: {e}")
                return
            result_var.set("✅ Записано")
            sound.play("log_ok", self.sounds_cfg)
            link_entry.delete(0, tk.END)

        tk.Button(popup, text="Записать", command=submit).grid(row=8, column=0, columnspan=2, pady=6)

    # ---- попап "прочих" событий ----
    def show_others_popup(self):
        popup = tk.Toplevel(self.root)
        popup.title("Прочее")
        popup.attributes("-topmost", True)
        popup.geometry("+120+80")

        events = list(event_logger.OTHERS_EVENTS)
        event_var = tk.StringVar(value=events[0])

        tk.Label(popup, text="Вид события:").grid(row=0, column=0, sticky="w", padx=8, pady=(8, 2))
        combo = ttk.Combobox(popup, textvariable=event_var, values=events, width=48, state="readonly")
        combo.grid(row=1, column=0, columnspan=2, padx=8, pady=2)

        tk.Label(popup, text="Ссылка на сообщение:").grid(row=2, column=0, sticky="w", padx=8, pady=(8, 2))
        link_entry = tk.Entry(popup, width=50)
        link_entry.grid(row=3, column=0, columnspan=2, padx=8, pady=2)

        tk.Label(popup, text="Дата/время (МСК), можно поправить:").grid(row=4, column=0, sticky="w", padx=8, pady=(8, 2))
        dt_entry = tk.Entry(popup, width=50)
        dt_entry.insert(0, event_logger.now_msk_str())
        dt_entry.grid(row=5, column=0, columnspan=2, padx=8, pady=2)

        tk.Label(popup, text="Баллы (пусто = посчитать автоматически по прайсу):").grid(
            row=6, column=0, sticky="w", padx=8, pady=(8, 2)
        )
        points_entry = tk.Entry(popup, width=10)
        points_entry.grid(row=7, column=0, sticky="w", padx=8, pady=2)

        rank_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(popup, text="Писать также в общий (rank) лог", variable=rank_var).grid(
            row=8, column=0, columnspan=2, sticky="w", padx=8, pady=(8, 2)
        )

        result_var = tk.StringVar(value="")
        tk.Label(popup, textvariable=result_var, fg="#206020").grid(row=10, column=0, columnspan=2, pady=(2, 8))

        def submit():
            event = event_var.get()
            link = link_entry.get().strip()
            dt_str = dt_entry.get().strip()
            points_raw = points_entry.get().strip()
            points = int(points_raw) if points_raw.isdigit() else None
            try:
                event_logger.log_others(self.logs_dir, dt_str, event, link, points, rank_var.get())
            except Exception as e:
                result_var.set(f"⚠️ Ошибка: {e}")
                return
            result_var.set("✅ Записано")
            sound.play("log_ok", self.sounds_cfg)
            link_entry.delete(0, tk.END)

        tk.Button(popup, text="Записать", command=submit).grid(row=9, column=0, columnspan=2, pady=6)

    # ---- попап MEM-событий ----
    def show_mem_popup(self):
        popup = tk.Toplevel(self.root)
        popup.title("MEM-событие")
        popup.attributes("-topmost", True)
        popup.geometry("+120+80")

        events = list(event_logger.MEM_EVENTS.keys())
        event_var = tk.StringVar(value=events[0])

        tk.Label(popup, text="Вид события:").grid(row=0, column=0, sticky="w", padx=8, pady=(8, 2))
        combo = ttk.Combobox(popup, textvariable=event_var, values=events, width=48, state="readonly")
        combo.grid(row=1, column=0, columnspan=2, padx=8, pady=2)

        name_label = tk.Label(popup, text="Название мероприятия (выбери из списка или впиши новое):")
        name_label.grid(row=2, column=0, sticky="w", padx=8, pady=(8, 2))
        name_var = tk.StringVar()
        name_combo = ttk.Combobox(
            popup, textvariable=name_var, width=48,
            values=event_logger.list_mem_names(self.prices_path) if self.prices_path else [],
        )
        name_combo.grid(row=3, column=0, columnspan=2, padx=8, pady=2)

        def on_event_change(*_):
            if event_var.get() == event_logger.MEM_INTERNAL:
                name_label.grid()
                name_combo.grid()
            else:
                name_label.grid_remove()
                name_combo.grid_remove()

        event_var.trace_add("write", on_event_change)

        tk.Label(popup, text="Ссылка на сообщение:").grid(row=4, column=0, sticky="w", padx=8, pady=(8, 2))
        link_entry = tk.Entry(popup, width=50)
        link_entry.grid(row=5, column=0, columnspan=2, padx=8, pady=2)

        tk.Label(popup, text="Дата/время (МСК), можно поправить:").grid(row=6, column=0, sticky="w", padx=8, pady=(8, 2))
        dt_entry = tk.Entry(popup, width=50)
        dt_entry.insert(0, event_logger.now_msk_str())
        dt_entry.grid(row=7, column=0, columnspan=2, padx=8, pady=2)

        tk.Label(popup, text="Баллы (пусто = по прайсу, его можно править в меню):").grid(
            row=8, column=0, sticky="w", padx=8, pady=(8, 2)
        )
        points_entry = tk.Entry(popup, width=10)
        points_entry.grid(row=9, column=0, sticky="w", padx=8, pady=2)

        conducted_var = tk.BooleanVar(value=True)
        ttk.Checkbutton(popup, text="Мероприятие проведено (сними галочку, если не провели)",
                        variable=conducted_var).grid(row=10, column=0, columnspan=2, sticky="w", padx=8, pady=(8, 0))

        rank_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(popup, text="Писать также в общий (rank) лог", variable=rank_var).grid(
            row=11, column=0, columnspan=2, sticky="w", padx=8, pady=(4, 2)
        )

        result_var = tk.StringVar(value="")
        tk.Label(popup, textvariable=result_var, fg="#206020").grid(row=13, column=0, columnspan=2, pady=(2, 8))

        def submit():
            points_raw = points_entry.get().strip()
            if points_raw and not points_raw.isdigit():
                result_var.set("⚠️ Баллы — целое число или пусто")
                return
            points = int(points_raw) if points_raw else None
            try:
                event_logger.log_mem(
                    self.logs_dir, dt_entry.get().strip(), event_var.get(), link_entry.get().strip(),
                    name_var.get(), points, rank_var.get(), self.prices_path,
                    conducted=conducted_var.get(),
                )
            except Exception as e:
                result_var.set(f"⚠️ {e}")
                return
            result_var.set("✅ Записано" if conducted_var.get() else "✅ Записано как НЕ проведённое")
            conducted_var.set(True)
            sound.play("log_ok", self.sounds_cfg)
            link_entry.delete(0, tk.END)
            points_entry.delete(0, tk.END)
            name_var.set("")
            if self.prices_path:
                name_combo["values"] = event_logger.list_mem_names(self.prices_path)

        tk.Button(popup, text="Записать", command=submit).grid(row=12, column=0, columnspan=2, pady=6)
        on_event_change()

    # ---- выбор отделов перед недельным отчётом ----
    def ask_report_departments(self, on_ok):
        state_path = self.logs_dir / "report_departments.json"
        try:
            saved = set(json.loads(state_path.read_text(encoding="utf-8")))
        except Exception:
            saved = {key for key, _ in REPORT_DEPARTMENTS}

        popup = tk.Toplevel(self.root)
        popup.title("Отчёт: какие отделы?")
        popup.attributes("-topmost", True)
        popup.geometry("+120+80")
        popup.resizable(False, False)

        tk.Label(popup, text="Какие отделы включить в недельный отчёт?", font=("Segoe UI", 9, "bold")).pack(
            padx=12, pady=(10, 4), anchor="w"
        )
        vars_ = {}
        for key, label in REPORT_DEPARTMENTS:
            vars_[key] = tk.BooleanVar(value=key in saved)
            ttk.Checkbutton(popup, text=label, variable=vars_[key]).pack(anchor="w", padx=16, pady=1)
        tk.Label(popup, text="«Прочее» (в т.ч. участие в МП) входит всегда.", fg="#505050").pack(
            padx=12, pady=(6, 2), anchor="w"
        )
        close_row = tk.Frame(popup)
        close_row.pack(padx=12, pady=(4, 0), anchor="w")
        tk.Label(close_row, text="Неделя закрывается (сб, 20:00 МСК):").pack(side="left")
        close_entry = tk.Entry(close_row, width=12)
        close_entry.insert(0, sorting.default_close_date().strftime("%d.%m.%Y"))
        close_entry.pack(side="left", padx=4)
        fields, error_var = self._profile_fields(popup)

        def confirm():
            profile = self._read_profile(fields, error_var)
            if profile is None:
                return
            try:
                window = sorting.window_for_close(datetime.strptime(close_entry.get().strip(), "%d.%m.%Y").date())
            except ValueError:
                error_var.set("Дата недели: ДД.ММ.ГГГГ")
                return
            chosen = [key for key, _ in REPORT_DEPARTMENTS if vars_[key].get()]
            try:
                state_path.write_text(json.dumps(chosen), encoding="utf-8")
            except Exception:
                pass
            popup.destroy()
            on_ok(chosen, profile, window)

        btns = tk.Frame(popup)
        btns.pack(pady=10)
        tk.Button(btns, text="Сформировать", width=14, command=confirm).pack(side="left", padx=4)
        tk.Button(btns, text="Отмена", width=10, command=popup.destroy).pack(side="left", padx=4)

    # ---- окно показа готового отчёта ----
    def show_report_popup(self, title, text, filepath):
        popup = tk.Toplevel(self.root)
        popup.title(title)
        popup.geometry("640x520")

        text_frame = tk.Frame(popup)
        text_frame.pack(fill="both", expand=True, padx=6, pady=6)

        scrollbar = ttk.Scrollbar(text_frame)
        scrollbar.pack(side="right", fill="y")
        text_widget = tk.Text(text_frame, wrap="word", font=("Consolas", 10), yscrollcommand=scrollbar.set)
        text_widget.insert("1.0", text)
        text_widget.config(state="disabled")
        text_widget.pack(side="left", fill="both", expand=True)
        scrollbar.config(command=text_widget.yview)

        btn_frame = tk.Frame(popup)
        btn_frame.pack(fill="x", padx=6, pady=(0, 6))
        if filepath:
            tk.Label(btn_frame, text=f"Сохранено: {filepath}", font=("Segoe UI", 8), fg="#555").pack(side="left")
            tk.Button(btn_frame, text="Открыть папку", command=lambda: os.startfile(filepath.parent)).pack(side="right", padx=4)
        tk.Button(btn_frame, text="Закрыть", command=popup.destroy).pack(side="right")

        def copy_text():
            self.root.clipboard_clear()
            self.root.clipboard_append(text)
            copy_btn.config(text="Скопировано ✓")

        copy_btn = tk.Button(btn_frame, text="Копировать", command=copy_text)
        copy_btn.pack(side="right", padx=4)

    # ---- стаж и ранг перед отчётом ----
    def _load_profile(self):
        for name in ("report_profile.json", "mem_report_profile.json"):
            try:
                return json.loads((self.logs_dir / name).read_text(encoding="utf-8"))
            except Exception:
                continue
        return {}

    def _save_profile(self, **values):
        """Дописывает значения в Logs/report_profile.json, не трогая остальные."""
        data = self._load_profile()
        data.update(values)
        try:
            (self.logs_dir / "report_profile.json").write_text(
                json.dumps(data, ensure_ascii=False), encoding="utf-8")
        except Exception:
            pass

    def _profile_fields(self, parent):
        """Поля шапки отчёта (с запомненными значениями); возвращает ({имя: Entry}, строка ошибки)."""
        saved = self._load_profile()
        mine = user_profile.load(self.duty_defaults, self.logs_dir)
        counted = user_profile.stazh(mine)  # по дате вступления; можно поправить в поле
        frame = tk.Frame(parent)
        frame.pack(padx=12, pady=(8, 0), anchor="w")
        spec = [
            ("stazh", "Стаж (по профилю):" if counted else "Стаж:", 12, counted or saved.get("stazh", "")),
            ("rank", "Ранг:", 12, mine["rank"] or saved.get("rank", "")),
            ("user_id", "Мой Discord ID:", 34, mine["discord_id"]),
            ("role_ids", "ID ролей для пинга\n(через пробел):", 34, mine["report_roles"]),
            ("link", "Ссылка на материалы\n(не обязательно):", 34, ""),
        ]
        fields = {}
        for row, (key, label, width, value) in enumerate(spec):
            tk.Label(frame, text=label, justify="left").grid(row=row, column=0, sticky="w", padx=(0, 6), pady=3)
            entry = tk.Entry(frame, width=width)
            entry.insert(0, value)
            entry.grid(row=row, column=1, sticky="w", pady=3)
            fields[key] = entry
        error_var = tk.StringVar()
        tk.Label(parent, textvariable=error_var, fg="#a00000").pack()
        return fields, error_var

    def _read_profile(self, fields, error_var):
        """Проверяет поля, сохраняет запоминаемые; возвращает dict профиля или None."""
        stazh, rank = fields["stazh"].get().strip(), fields["rank"].get().strip()
        if not stazh or not rank:
            error_var.set("Заполни стаж и ранг")
            return None
        # ID можно вставлять как есть или вместе с <@...> / <@&...> — берём только цифры
        user_ids = re.findall(r"\d{5,}", fields["user_id"].get())
        if not user_ids:
            error_var.set("Укажи свой Discord ID (только цифры)")
            return None
        role_ids = re.findall(r"\d{5,}", fields["role_ids"].get())
        self._save_profile(stazh=stazh, rank=rank, user_id=user_ids[0], role_ids=" ".join(role_ids))
        self.sync_profile(rank=rank, discord_id=user_ids[0], report_roles=" ".join(role_ids))
        return {"stazh": stazh, "rank": rank, "user_id": user_ids[0], "role_ids": role_ids,
                "link": fields["link"].get().strip()}

    def ask_report_profile(self, on_ok, title="Отчёт"):
        popup = tk.Toplevel(self.root)
        popup.title(title)
        popup.attributes("-topmost", True)
        popup.geometry("+120+80")
        popup.resizable(False, False)
        tk.Label(popup, text="Данные для шапки отчёта", font=("Segoe UI", 9, "bold")).pack(
            padx=12, pady=(10, 0), anchor="w")
        fields, error_var = self._profile_fields(popup)

        def confirm():
            profile = self._read_profile(fields, error_var)
            if profile is None:
                return
            popup.destroy()
            on_ok(profile)

        btns = tk.Frame(popup)
        btns.pack(pady=10)
        tk.Button(btns, text="Сформировать", width=14, command=confirm).pack(side="left", padx=4)
        tk.Button(btns, text="Отмена", width=10, command=popup.destroy).pack(side="left", padx=4)
        fields["stazh"].focus_set()

    # ---- окна GOV (см. gov_ui.py) ----
    def ask_gov_params(self, on_ok, person="", pings=""):
        gov_ui.ask_gov_params(self, on_ok, person, pings)

    # ---- неделя для сортировки недельника ----
    def ask_week_close(self, on_ok, current_window, window_for_close, title="Сортировка недельника",
                       note="Скрины вне этой недели в недельник не попадут.", button="Сортировать",
                       closed_only=False):
        """Спрашивает дату закрытия недельника (суббота, 20:00 МСК); неделя считается от неё.
        on_ok((начало, конец)). По умолчанию — неделя, которую обычно закрывают (см. sorting);
        closed_only: по умолчанию последняя закрытая, а незакрытую выбрать нельзя."""
        default_day = sorting.last_closed_date() if closed_only else sorting.default_close_date()
        default_end = window_for_close(default_day)[1]
        popup = tk.Toplevel(self.root)
        popup.title(title)
        popup.attributes("-topmost", True)
        popup.geometry("+120+80")
        popup.resizable(False, False)
        tk.Label(popup, text="Дата закрытия недельника (суббота):", font=("Segoe UI", 9, "bold")).pack(
            padx=12, pady=(10, 2), anchor="w")
        date_var = tk.StringVar(value=default_end.strftime("%d.%m.%Y"))
        entry = tk.Entry(popup, textvariable=date_var, width=14)
        entry.pack(padx=12, anchor="w")
        info_var = tk.StringVar()
        tk.Label(popup, textvariable=info_var, justify="left", fg="#303030").pack(padx=12, pady=(8, 2), anchor="w")
        error_var = tk.StringVar()
        tk.Label(popup, textvariable=error_var, fg="#a00000").pack(padx=12)

        def compute():
            try:
                day = datetime.strptime(date_var.get().strip(), "%d.%m.%Y").date()
            except ValueError:
                return None
            return window_for_close(day)

        def refresh(*_):
            window = compute()
            if window is None:
                info_var.set("Формат даты: ДД.ММ.ГГГГ")
                return
            last = window[1] - timedelta(minutes=1)
            info_var.set(f"Неделя (МСК):\n{window[0]:%d.%m.%Y %H:%M} — {last:%d.%m.%Y %H:%M}\n"
                         + note)

        def confirm():
            window = compute()
            if window is None:
                error_var.set("Не понял дату. Формат: ДД.ММ.ГГГГ")
                return
            if closed_only and window[1] > datetime.now(window[1].tzinfo):
                error_var.set("Эта неделя ещё не закрыта (до субботы, 20:00 МСК)")
                return
            popup.destroy()
            on_ok(window)

        date_var.trace_add("write", refresh)
        refresh()
        btns = tk.Frame(popup)
        btns.pack(pady=10)
        tk.Button(btns, text=button, width=14, command=confirm).pack(side="left", padx=4)
        tk.Button(btns, text="Отмена", width=10, command=popup.destroy).pack(side="left", padx=4)
        entry.focus_set()

    # ---- скрины для выговора ----
    def ask_reprimand(self, categories, on_ok, parse_since):
        """categories — [(группа, скринов всего, состав)]; on_ok(since_datetime, {группа: норма}).
        Значения (дата и нормы) запоминаются в Logs/reprimand_state.json; пустая норма = категория не нужна."""
        state_path = self.logs_dir / "reprimand_state.json"
        try:
            saved = json.loads(state_path.read_text(encoding="utf-8"))
        except Exception:
            saved = {}
        saved_norms = saved.get("norms", {})

        popup = tk.Toplevel(self.root)
        popup.title("Скрины для выговора")
        popup.attributes("-topmost", True)
        popup.geometry("+120+60")
        popup.resizable(False, False)
        tk.Label(popup, text="Собрать скрины для закрытия выговора", font=("Segoe UI", 9, "bold")).grid(
            row=0, column=0, columnspan=3, padx=12, pady=(10, 4), sticky="w")
        tk.Label(popup, text="Считать начиная с, МСК (ДД.ММ.ГГГГ ЧЧ:ММ):").grid(
            row=1, column=0, columnspan=3, sticky="w", padx=12)
        since_entry = tk.Entry(popup, width=22)
        since_entry.insert(0, saved.get("since", ""))
        since_entry.grid(row=2, column=0, columnspan=3, sticky="w", padx=12, pady=(2, 8))

        tk.Label(popup, text="Категория", font=("Segoe UI", 8, "bold")).grid(row=3, column=0, sticky="w", padx=(12, 6))
        tk.Label(popup, text="в папках", font=("Segoe UI", 8, "bold")).grid(row=3, column=1, padx=6)
        tk.Label(popup, text="нужно", font=("Segoe UI", 8, "bold")).grid(row=3, column=2, padx=(6, 12))
        norm_entries = {}
        for row, (name, count, composition) in enumerate(categories, start=4):
            label = tk.Frame(popup)
            label.grid(row=row, column=0, sticky="w", padx=(12, 6), pady=1)
            tk.Label(label, text=name).pack(anchor="w")
            if composition:
                tk.Label(label, text=composition, fg="#707070", font=("Segoe UI", 7)).pack(anchor="w")
            tk.Label(popup, text=str(count), fg="#505050").grid(row=row, column=1, padx=6)
            entry = tk.Entry(popup, width=7)
            if saved_norms.get(name):
                entry.insert(0, str(saved_norms[name]))
            entry.grid(row=row, column=2, padx=(6, 12), pady=1)
            norm_entries[name] = entry

        last = 4 + len(categories)
        tk.Label(popup, text="Пустое поле «нужно» — категорию не учитывать.", fg="#505050").grid(
            row=last, column=0, columnspan=3, sticky="w", padx=12, pady=(6, 0))
        error_var = tk.StringVar()
        tk.Label(popup, textvariable=error_var, fg="#a00000").grid(row=last + 1, column=0, columnspan=3)

        def confirm():
            try:
                since = parse_since(since_entry.get())
            except ValueError as e:
                error_var.set(str(e))
                return
            norms = {}
            for name, entry in norm_entries.items():
                raw = entry.get().strip()
                if not raw:
                    continue
                if not raw.isdigit() or int(raw) <= 0:
                    error_var.set(f"«{name}»: норма — целое число больше нуля")
                    return
                norms[name] = int(raw)
            if not norms:
                error_var.set("Укажи норму хотя бы для одной категории")
                return
            try:
                state_path.write_text(json.dumps({"since": since_entry.get().strip(), "norms": norms},
                                                 ensure_ascii=False), encoding="utf-8")
            except Exception:
                pass
            popup.destroy()
            on_ok(since, norms)

        btns = tk.Frame(popup)
        btns.grid(row=last + 2, column=0, columnspan=3, pady=10)
        tk.Button(btns, text="Собрать", width=12, command=confirm).pack(side="left", padx=4)
        tk.Button(btns, text="Отмена", width=10, command=popup.destroy).pack(side="left", padx=4)
        since_entry.focus_set()

    # ---- меню запуска прочих скриптов ----
    def show_menu_popup(self):
        popup = tk.Toplevel(self.root)
        popup.title("Меню")
        popup.attributes("-topmost", True)
        popup.geometry("+120+80")

        row = 0
        tk.Button(popup, text="Мой профиль", width=28, command=self.show_profile_popup).grid(
            row=row, column=0, padx=12, pady=(8, 2), sticky="w")
        row += 1
        self._support_buttons(popup).grid(row=row, column=0, padx=10, pady=2, sticky="w")
        row += 1
        tk.Label(popup, text="GOV", font=("Segoe UI", 9, "bold")).grid(row=row, column=0, sticky="w", padx=6, pady=(8, 2))
        row += 1
        extra = [("Грамота / медаль", gov_ui.show_awards_popup)]
        if "had" in departments.gov_sections(departments.load(self.logs_dir)):
            extra.append(("HAD: записать работу", gov_ui.show_had_popup))
        for label, show in extra:
            tk.Button(popup, text=label, width=28, command=lambda s=show: s(self)).grid(
                row=row, column=0, padx=12, pady=2, sticky="w")
            row += 1
        for section in self.menu_sections:
            tk.Label(
                popup, text=section["section"], font=("Segoe UI", 9, "bold")
            ).grid(row=row, column=0, sticky="w", padx=6, pady=(8, 2))
            row += 1
            for item in section["items"]:
                def make_cmd(it=item):
                    return lambda: self.on_menu_launch(it)
                tk.Button(popup, text=item["label"], width=28, command=make_cmd()).grid(
                    row=row, column=0, padx=12, pady=2, sticky="w"
                )
                row += 1

    def run(self):
        self.root.mainloop()
