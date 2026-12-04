"""Окна «Обновления», «Сообщить о баге» и установка русского OCR."""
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
import ocr_setup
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


def check_updates(panel):
    """Тихая проверка при запуске: окно появляется, только если есть новая версия."""
    include_dev = updates.load_settings(panel.logs_dir)["dev"]

    def done(releases, error):
        if error is not None:
            actionlog.log_action(panel.logs_dir, "Проверка обновлений", "warn", repr(error))
            return
        info = updates.find_update(releases, updates.current_tag(), include_dev)
        if info:
            panel.set_status(f"🔔 Доступно обновление {info['tag']}")
            show_update_popup(panel, info)

    _fetch(panel, done)


def _fetch(panel, done):
    """Спрашивает GitHub в фоне и вызывает done(релизы, ошибка) в потоке окна."""
    def work():
        try:
            releases, error = updates.fetch_releases(), None
        except Exception as e:
            releases, error = [], e
        panel.post(lambda: done(releases, error))

    threading.Thread(target=work, daemon=True, name="update-check").start()


def describe(releases, current: str, include_dev: bool, frozen: bool):
    """(текст для окна обновлений, найденное обновление или None)."""
    info = updates.find_update(releases, current, include_dev)
    if info:
        return f"🔔 Есть новая версия: {info['tag']}", info
    if not frozen:  # из исходников номера сборки нет — просто показываем, что лежит на GitHub
        latest = updates.find_update(releases, "v0.0.0", include_dev)
        if latest:
            return f"Запущено из исходного кода. Последняя сборка на GitHub: {latest['tag']}", latest
    text = f"✅ Новее {current} ничего нет."
    other = None if include_dev else updates.find_update(releases, current, True)
    if other:
        text += f"\nЕсть проверочная сборка {other['tag']} — чтобы получить её, поставьте галочку выше."
    elif not include_dev and updates.find_update(releases, "v0.0.0") is None:
        text += "\nПроверенных релизов на GitHub пока нет."
    return text, None


def show_updates(panel):
    popup = _popup(panel, "Обновления", "_updates_window")
    tk.Label(popup, text=f"У вас: {updates.current_tag()}", font=("Segoe UI", 10, "bold")).pack(
        padx=14, pady=(10, 4), anchor="w")
    variables = {key: tk.BooleanVar(value=value)
                 for key, value in updates.load_settings(panel.logs_dir).items()}
    status = tk.StringVar()
    found = {"info": None, "ticket": 0}

    def save():
        try:
            updates.save_settings(panel.logs_dir, {key: var.get() for key, var in variables.items()})
        except Exception as e:
            panel._report_ui_error("настройки обновлений", e)

    def check():
        found["ticket"] += 1
        ticket, include_dev = found["ticket"], variables["dev"].get()
        status.set("Проверяю...")
        open_button.config(state="disabled")

        def done(releases, error):
            if ticket != found["ticket"] or not popup.winfo_exists():
                return  # пока ждали ответ, галочку переключили или окно закрыли
            if error is not None:
                actionlog.log_action(panel.logs_dir, "Проверка обновлений", "warn", repr(error))
                status.set("⚠️ Не удалось проверить обновления (нет связи с GitHub?)")
                return
            text, found["info"] = describe(releases, updates.current_tag(), include_dev, apppaths.FROZEN)
            status.set(text)
            if found["info"]:
                open_button.config(state="normal")

        _fetch(panel, done)

    def toggle_dev():
        save()
        check()

    ttk.Checkbutton(popup, text="Проверять при запуске", variable=variables["on_start"], command=save).pack(
        padx=18, anchor="w", pady=1)
    ttk.Checkbutton(popup, text="Ставить и проверочные (dev) сборки — могут работать нестабильно",
                    variable=variables["dev"], command=toggle_dev).pack(padx=18, anchor="w", pady=1)
    tk.Label(popup, textvariable=status, fg="#204060", wraplength=430, justify="left").pack(
        padx=14, pady=8, anchor="w")
    buttons = tk.Frame(popup)
    buttons.pack(pady=(0, 10))
    open_button = tk.Button(buttons, text="Подробнее / установить", width=22, state="disabled",
                            command=lambda: show_update_popup(panel, found["info"]))
    open_button.pack(side="left", padx=4)
    tk.Button(buttons, text="Проверить снова", width=16, command=check).pack(side="left", padx=4)
    tk.Button(buttons, text="Закрыть", width=10, command=popup.destroy).pack(side="left", padx=4)
    check()


def check_ocr(panel, lang: str):
    """При запуске: если русского OCR нет, предлагает установить (после отказа — только строка статуса)."""
    def work():
        available = ocr_setup.is_available(lang)

        def show():
            panel.ocr_missing = available is False
            if not panel.ocr_missing:
                return
            actionlog.log_action(panel.logs_dir, "Русский OCR не установлен", "warn")
            if ocr_setup.declined(panel.logs_dir):
                panel.set_status("📁 Русского OCR нет: скрины идут в папку проверки.\nУстановить: Настройки → Русский OCR")
            else:
                show_ocr_popup(panel, lang)

        panel.post(show)

    threading.Thread(target=work, daemon=True, name="ocr-check").start()


def show_ocr_popup(panel, lang: str = "ru"):
    popup = _popup(panel, "Русский OCR", "_ocr_popup")
    available = ocr_setup.is_available(lang)
    heading = "Русский OCR установлен ✅" if available else "Не установлен русский OCR Windows"
    title = tk.Label(popup, text=heading, font=("Segoe UI", 10, "bold"))
    title.pack(padx=14, pady=(10, 4), anchor="w")
    tk.Label(popup, justify="left", wraplength=470, text=(
        "Без него программа не понимает, что на скрине: всё будет складываться в папку проверки. "
        "Установка бесплатная, из Windows: нужны интернет и разрешение администратора.\n\n"
        "Выполнится команда:")).pack(padx=14, anchor="w")
    command = tk.Entry(popup, width=72)
    command.insert(0, ocr_setup.COMMAND)
    command.config(state="readonly")
    command.pack(padx=14, pady=4, anchor="w")
    status = tk.StringVar()
    tk.Label(popup, textvariable=status, fg="#204060", wraplength=470, justify="left").pack(padx=14, anchor="w")

    def install():
        try:
            started = ocr_setup.start_install()
        except Exception as e:
            actionlog.log_action(panel.logs_dir, "Установка OCR", "error", repr(e))
            started = False
        if started:
            actionlog.log_action(panel.logs_dir, "Установка OCR запущена", "ok")
            status.set("Открылось окно PowerShell. Когда там напишет «Готово», нажмите «Проверить снова».")
        else:
            status.set("⚠️ Установка не запустилась (отказано в правах?). Можно выполнить команду вручную "
                       "в PowerShell от имени администратора.")

    def recheck():
        now = ocr_setup.is_available(lang)
        panel.ocr_missing = now is False
        if now:
            ocr_setup.set_declined(panel.logs_dir, False)
            title.config(text="Русский OCR установлен ✅")
            status.set("Всё готово. Если скрины всё равно не распознаются — перезапустите программу.")
            panel.set_status("✅ Русский OCR установлен")
        else:
            status.set("Пока не вижу OCR. Если установка уже закончилась — перезапустите программу или компьютер.")

    def refuse():
        ocr_setup.set_declined(panel.logs_dir, True)
        popup.destroy()
        panel.set_status("📁 Без OCR скрины идут в папку проверки.\nУстановить: Настройки → Русский OCR")
        show_message(panel, "Ладно", ocr_setup.DECLINED_REPLY + "\n\nСкрины будут сохраняться в папку проверки, "
                     "разобрать их можно через «Меню → Проверка скриншотов».")

    buttons = tk.Frame(popup)
    buttons.pack(pady=10)
    tk.Button(buttons, text="Установить", width=14, command=install).pack(side="left", padx=4)
    tk.Button(buttons, text="Проверить снова", width=16, command=recheck).pack(side="left", padx=4)
    if available:
        tk.Button(buttons, text="Закрыть", width=10, command=popup.destroy).pack(side="left", padx=4)
    else:
        tk.Button(buttons, text="Не буду ставить", width=16, command=refuse).pack(side="left", padx=4)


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
