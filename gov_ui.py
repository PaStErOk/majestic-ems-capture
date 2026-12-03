"""Окна для GOV: отчёт на выплату, события HAD, грамота и медаль."""
import json
import os
import re
import tkinter as tk
from datetime import datetime, timedelta
from tkinter import ttk

import actionlog
import awards
import departments
import event_logger
import gov_report
import sorting
import sound


def _popup(panel, title):
    popup = tk.Toplevel(panel.root)
    popup.title(title)
    popup.attributes("-topmost", True)
    popup.geometry("+120+60")
    popup.resizable(False, False)
    return popup


def _field(popup, row, label, value="", width=46):
    tk.Label(popup, text=label).grid(row=row, column=0, sticky="w", padx=(12, 6), pady=2)
    entry = tk.Entry(popup, width=width)
    entry.insert(0, value)
    entry.grid(row=row, column=1, sticky="w", padx=(0, 12), pady=2)
    return entry


def _load_json(path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}


def default_close_date(now=None):
    """Дата закрытия недели по умолчанию. В первые сутки после субботних 20:00 отчёт обычно
    подают за только что закрытую неделю."""
    start, end = sorting.week_window(now)
    moment = now or datetime.now(start.tzinfo)
    return (start if moment - start < timedelta(days=1) else end).date()


def ask_gov_params(panel, on_ok, person="", pings=""):
    """on_ok(number, department, links, person, pings, window)."""
    state_path = panel.logs_dir / "gov_report_state.json"
    saved = _load_json(state_path)
    try:
        next_number = str(int(saved.get("number", "")) + 1)
    except ValueError:
        next_number = ""

    def ids(text, pattern):
        return " ".join(re.findall(pattern, text))

    popup = _popup(panel, "GOV-отчёт")
    number = _field(popup, 0, "№ выплаты:", next_number, 12)
    department = _field(popup, 1, "Отдел:", saved.get("department", "MEM"), 12)
    close = _field(popup, 2, "Неделя закрывается (сб, 20:00):",
                   default_close_date().strftime("%d.%m.%Y"), 12)
    user = _field(popup, 3, "Мой Discord ID:",
                  saved.get("user_id") or panel._load_profile().get("user_id") or ids(person, r"<@!?(\d+)>"))
    roles = _field(popup, 4, "ID ролей для пинга:", saved.get("role_ids") or ids(pings, r"<@&(\d+)>"))
    default_link = _field(popup, 5, "Общая ссылка на скрины:")
    fields = list(gov_report.LINK_FIELDS)
    if "had" in departments.load(panel.logs_dir):
        fields += gov_report.HAD_LINK_FIELDS
    tk.Label(popup, text="Отдельные ссылки (пусто — берётся общая):", fg="#505050").grid(
        row=6, column=0, columnspan=2, sticky="w", padx=12, pady=(6, 0))
    link_entries = {key: _field(popup, 7 + i, f"{label}:") for i, (key, label) in enumerate(fields)}
    row = 7 + len(fields)
    error = tk.StringVar()
    tk.Label(popup, textvariable=error, fg="#a00000").grid(row=row, column=0, columnspan=2)

    def confirm():
        links = {key: entry.get().strip() for key, entry in link_entries.items()}
        links["default"] = default_link.get().strip()
        user_ids = re.findall(r"\d{5,}", user.get())
        role_ids = re.findall(r"\d{5,}", roles.get())
        if not number.get().strip() or not department.get().strip():
            error.set("Заполни номер и отдел")
            return
        if not any(links.values()):
            error.set("Укажи хотя бы одну ссылку")
            return
        if not user_ids or not role_ids:
            error.set("Укажи свой Discord ID и ID ролей")
            return
        try:
            window = sorting.window_for_close(datetime.strptime(close.get().strip(), "%d.%m.%Y").date())
        except ValueError:
            error.set("Дата: ДД.ММ.ГГГГ")
            return
        try:
            state_path.write_text(json.dumps({
                "number": number.get().strip(), "department": department.get().strip(),
                "user_id": user_ids[0], "role_ids": " ".join(role_ids)}, ensure_ascii=False), encoding="utf-8")
        except Exception as e:
            panel._report_ui_error("GOV-отчёт", e)
        panel._save_profile(user_id=user_ids[0])
        if "<@" in person:
            person_text = re.sub(r"<@!?[^>]*>", f"<@{user_ids[0]}>", person, count=1)
        else:
            person_text = f"<@{user_ids[0]}> {person}".strip()
        values = (number.get().strip(), department.get().strip(), links, person_text,
                  " ".join(f"<@&{r}>" for r in role_ids), window)
        popup.destroy()
        on_ok(*values)

    tk.Button(popup, text="Сформировать", width=14, command=confirm).grid(row=row + 1, column=0, columnspan=2, pady=8)


def show_had_popup(panel):
    popup = _popup(panel, "HAD: выплаты GOV")
    events = list(gov_report.HAD_PAYMENTS)
    event = tk.StringVar(value=events[0])
    tk.Label(popup, text="Вид работы:").grid(row=0, column=0, sticky="w", padx=(12, 6), pady=(10, 2))
    ttk.Combobox(popup, textvariable=event, values=events, width=46, state="readonly").grid(
        row=0, column=1, padx=(0, 12), pady=(10, 2))
    link = _field(popup, 1, "Ссылка на скрины:")
    moment = _field(popup, 2, "Дата/время (МСК):", event_logger.now_msk_str())
    amount = _field(popup, 3, "Часы (адм. дежурство) / запросы (переклички):", "", 8)
    result = tk.StringVar()
    tk.Label(popup, textvariable=result, fg="#206020").grid(row=5, column=0, columnspan=2, pady=(0, 8))

    def submit():
        try:
            event_logger.log_had(panel.logs_dir, moment.get(), event.get(), link.get().strip(), amount.get())
        except Exception as e:
            result.set(f"⚠️ {e}")
            return
        result.set("✅ Записано")
        sound.play("log_ok", panel.sounds_cfg)
        link.delete(0, tk.END)
        amount.delete(0, tk.END)

    tk.Button(popup, text="Записать", width=14, command=submit).grid(row=4, column=0, columnspan=2, pady=6)


def show_awards_popup(panel):
    cfg = panel.duty_defaults
    options = awards.settings(cfg)
    root = panel.logs_dir.parent
    state_path = panel.logs_dir / "awards_state.json"
    saved = _load_json(state_path)
    person = cfg.get("gov_report", {}).get("person", gov_report.DEFAULT_PERSON)
    popup = _popup(panel, "Грамота / медаль")
    kind = tk.StringVar(value=awards.GRAMOTA)
    for i, (key, label) in enumerate(awards.FOLDERS.items()):
        ttk.Radiobutton(popup, text=label, value=key, variable=kind).grid(row=0, column=i, padx=12, pady=(10, 4))
    number = _field(popup, 1, "№ запроса:", "1", 8)
    user = _field(popup, 2, "Мой Discord ID:", panel._load_profile().get("user_id", ""))
    identity = _field(popup, 3, "Имя Фамилия | ID-карты:",
                      saved.get("identity") or re.sub(r"<@!?[^>]*>\s*\|?\s*", "", person).strip())
    position = _field(popup, 4, "Должность:", saved.get("position", ""))
    tenure = _field(popup, 5, f"Выслуга лет (грамота, от {options['min_tenure']}):", saved.get("tenure", ""), 8)
    link = _field(popup, 6, "Ссылка на скрины и планшет:")
    result = tk.StringVar(value=f"Сначала соберите {options['min_pmp']} скринов ПМП, загрузите их и вставьте ссылку.")
    tk.Label(popup, textvariable=result, wraplength=440, justify="left").grid(row=8, column=0, columnspan=2, padx=12, pady=(0, 8))

    def collect():
        value = number.get().strip()
        if not value.isdigit():
            result.set("⚠️ Номер запроса — число")
            return
        try:
            folder, count, tablet = awards.collect(
                cfg, root / cfg.get("unsorted_dir", "Не обработанные скрины"), root / "Награды",
                panel.logs_dir / "awards_used.json", kind.get(), value)
        except Exception as e:
            result.set(f"⚠️ {e}")
            return
        actionlog.log_action(panel.logs_dir, "Награда: скрины собраны", "ok", folder.name)
        result.set(f"✅ Скопировано {count} скринов в «Награды/{folder.name}»"
                   + ("" if tablet else "\n⚠️ Скрина планшета нет — сделайте его (Num 2)"))
        if hasattr(os, "startfile"):
            os.startfile(folder)

    def make_text():
        user_ids = re.findall(r"\d{5,}", user.get())
        try:
            text = awards.build_text(cfg, kind.get(), number.get().strip(), user_ids[0] if user_ids else "",
                                     identity.get().strip(), position.get().strip(), link.get().strip(),
                                     tenure.get())
        except ValueError as e:
            result.set(f"⚠️ {e}")
            return
        try:
            state_path.write_text(json.dumps({"identity": identity.get(), "position": position.get(),
                                              "tenure": tenure.get()}, ensure_ascii=False), encoding="utf-8")
        except Exception as e:
            panel._report_ui_error("награда", e)
        panel.show_report_popup("Запрос на награду", text, None)

    buttons = tk.Frame(popup)
    buttons.grid(row=7, column=0, columnspan=2, pady=8)
    tk.Button(buttons, text="Собрать скрины", width=16, command=collect).pack(side="left", padx=4)
    tk.Button(buttons, text="Сформировать текст", width=18, command=make_text).pack(side="left", padx=4)
