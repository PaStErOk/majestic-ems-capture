"""Окна «Проверить обновления» и «Сообщить о баге»."""
import os
import sys
import threading
import tkinter as tk
import webbrowser
from pathlib import Path
from tkinter import messagebox, ttk

import actionlog
import apppaths
import bug_report
import updates


def _popup(panel, title, name):
    """Одно окно каждого вида: повторный вызов закрывает прежнее."""
    existing = getattr(panel, name, None)
    try:
        if existing is not None and existing.winfo_exists():
            existing.destroy()
    except tk.TclError:
        pass
    popup = tk.Toplevel(panel.root)
    popup.title(title)
    popup.attributes("-topmost", True)
    popup.geometry("+120+60")
    popup.resizable(False, False)
    setattr(panel, name, popup)
    return popup


def check_updates(panel, manual=True):
    """Спрашивает GitHub в фоне. При запуске (manual=False) молчит, если нового нет или нет сети."""
    include_dev = updates.load_settings(panel.logs_dir)["dev"]
    if manual:
        panel.set_status("⏳ Проверяю обновления...")

    def work():
        try:
            info, error = updates.find_update(updates.fetch_releases(), updates.current_tag(), include_dev), None
        except Exception as e:
            info, error = None, e

        def show():
            if error is not None:
                actionlog.log_action(panel.logs_dir, "Проверка обновлений", "warn", repr(error))
                if manual:
                    panel.set_status("⚠️ Не удалось проверить обновления (нет связи с GitHub?)")
            elif info:
                panel.set_status(f"🔔 Доступно обновление {info['tag']}")
                show_update_popup(panel, info)
            elif manual:
                channel = "включая проверочные" if include_dev else "только проверенные"
                message = f"Новее {updates.current_tag()} ничего нет ({channel} версии)."
                panel.set_status("✅ " + message)
                show_message(panel, "Обновления", message)

        panel.post(show)

    threading.Thread(target=work, daemon=True, name="update-check").start()


def show_message(panel, title, message):
    """Сообщение поверх остальных окон программы (обычный messagebox прячется за «Меню»)."""
    popup = _popup(panel, title, "_message_popup")
    tk.Label(popup, text=message, wraplength=420, justify="left").pack(padx=16, pady=(14, 8))
    tk.Button(popup, text="Понятно", width=12, command=popup.destroy).pack(pady=(0, 10))


def show_update_popup(panel, info):
    popup = _popup(panel, "Обновление", "_update_popup")
    tk.Label(popup, text=f"Доступна версия {info['tag']} (у вас {updates.current_tag()})",
             font=("Segoe UI", 10, "bold")).pack(padx=12, pady=(10, 4), anchor="w")
    if info["dev"]:
        tk.Label(popup, text="⚠️ Проверочная сборка: не проверена и может работать нестабильно.",
                 fg="#a05000").pack(padx=12, anchor="w")
    notes = tk.Text(popup, width=74, height=14, wrap="word", font=("Segoe UI", 9))
    notes.insert("1.0", info["notes"].replace("\r", "")[:4000] or "Описания нет.")
    notes.config(state="disabled")
    notes.pack(padx=12, pady=6)
    status = tk.StringVar()
    if not apppaths.FROZEN:
        status.set("Программа запущена из исходного кода — сама себя она не заменяет.")
    tk.Label(popup, textvariable=status, fg="#204060", wraplength=500).pack(padx=12)
    buttons = tk.Frame(popup)
    buttons.pack(pady=8)

    def install():
        if panel.is_busy():
            status.set("Дождитесь окончания текущего действия и нажмите ещё раз.")
            return
        install_button.config(state="disabled")
        status.set("Скачиваю...")
        exe = Path(sys.executable)

        def work():
            try:
                new, error = updates.download(info, exe), None
            except Exception as e:
                new, error = None, e

            def finish():
                if error is not None:
                    actionlog.log_action(panel.logs_dir, "Обновление", "error", repr(error))
                    if popup.winfo_exists():
                        status.set(f"⚠️ {error}")
                        install_button.config(state="normal")
                    return
                apply_update(panel, info, new, exe, status, popup if popup.winfo_exists() else panel.root)

            panel.post(finish)

        threading.Thread(target=work, daemon=True, name="update-download").start()

    if apppaths.FROZEN:
        install_button = tk.Button(buttons, text="Скачать и установить", width=22, command=install)
        install_button.pack(side="left", padx=4)
    tk.Button(buttons, text="Страница релиза", width=16,
              command=lambda: webbrowser.open(info["page"])).pack(side="left", padx=4)
    tk.Button(buttons, text="Позже", width=10, command=popup.destroy).pack(side="left", padx=4)


def apply_update(panel, info, new, exe, status, parent):
    """Спрашивает, подменяет exe и закрывает программу. Работать дальше после подмены нельзя:
    собранный exe дочитывает свои модули из файла на диске."""
    if not messagebox.askokcancel(
            "Обновление", f"Версия {info['tag']} скачана.\n\nПрограмма установит её и закроется — "
                          "запустите её снова. Прежний exe останется рядом (…old.exe).",
            parent=parent):
        new.unlink()
        status.set("Установка отменена.")
        return
    try:
        actionlog.log_action(panel.logs_dir, "Обновление установлено", "ok",
                             f"{updates.current_tag()} -> {info['tag']}")
        updates.install(new, exe)
    except Exception as e:
        actionlog.log_action(panel.logs_dir, "Обновление", "error", repr(e))
        status.set(f"⚠️ Не удалось заменить файл: {e}")
        return
    panel.root.destroy()
    os._exit(0)


def show_bug_popup(panel):
    popup = _popup(panel, "Сообщить о баге", "_bug_popup")
    tk.Label(popup, text="Коротко, в чём проблема (заголовок):").pack(padx=12, pady=(10, 2), anchor="w")
    title = tk.Entry(popup, width=76)
    title.pack(padx=12, anchor="w")
    tk.Label(popup, text="Репозиторий открытый — этот текст увидят все. Проверьте и уберите лишнее.",
             fg="#a05000").pack(padx=12, pady=(8, 2), anchor="w")
    body = tk.Text(popup, width=76, height=18, wrap="word", font=("Segoe UI", 9))
    source = "exe" if apppaths.FROZEN else "из исходного кода"
    body.insert("1.0", bug_report.template(
        panel.logs_dir, f"{updates.current_tag()} ({source})", panel.current_mode,
        private_paths=((apppaths.APP_DIR, "<папка программы>"), (Path.home(), "~"))))
    body.pack(padx=12)
    result = tk.StringVar(value="Кнопка откроет GitHub в браузере (нужен аккаунт) — там останется нажать «Create».")
    tk.Label(popup, textvariable=result, fg="#204060", wraplength=520).pack(padx=12, pady=(6, 0))

    def text():
        return body.get("1.0", "end").strip()

    def copy():
        panel.root.clipboard_clear()
        panel.root.clipboard_append(f"{title.get().strip()}\n\n{text()}".strip())
        result.set("Скопировано — можно вставить куда угодно, например в Discord.")

    def send():
        if not title.get().strip() or bug_report.DESCRIBE in text():
            result.set("⚠️ Заполните заголовок и замените «(напишите здесь)» описанием.")
            return
        url, fits = bug_report.issue_url(title.get().strip(), text())
        if not fits:
            panel.root.clipboard_clear()
            panel.root.clipboard_append(text())
        webbrowser.open(url)
        result.set("Открываю GitHub." if fits else
                   "Текст длинный: он скопирован, вставьте его на странице GitHub (Ctrl+V).")
        actionlog.log_action(panel.logs_dir, "Сообщение о баге открыто в браузере", "ok", title.get().strip())

    buttons = ttk.Frame(popup)
    buttons.pack(pady=8)
    tk.Button(buttons, text="Открыть на GitHub", width=20, command=send).pack(side="left", padx=4)
    tk.Button(buttons, text="Скопировать", width=14, command=copy).pack(side="left", padx=4)
    tk.Button(buttons, text="Закрыть", width=10, command=popup.destroy).pack(side="left", padx=4)
    title.focus_set()
