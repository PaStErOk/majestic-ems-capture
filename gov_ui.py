"""Окна для GOV: отчёт на выплату, события HAD, грамота и медаль."""
import json
import os
import re
import threading
import tkinter as tk
from datetime import datetime
from tkinter import ttk

import actionlog
import awards
import departments
import event_logger
import gov_collect
import gov_report
import sorting
import sound
import user_profile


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


default_close_date = sorting.default_close_date


def ask_gov_params(panel, on_ok, person="", pings=""):
    """on_ok(number, department, links, person, pings, window, quantities).
    Количества подставляются из журналов и правятся вручную; скрины недели собираются сами."""
    cfg = panel.duty_defaults
    root = panel.logs_dir.parent
    unsorted_dir = root / cfg.get("unsorted_dir", "Не обработанные скрины")
    prices_path = root / "Scripts" / "Reporter" / "data" / "gov_prices.json"
    state_path = panel.logs_dir / "gov_report_state.json"
    saved = _load_json(state_path)
    enabled = departments.load(panel.logs_dir)
    sections = departments.gov_sections(enabled)
    try:
        next_number = str(int(saved.get("number", "")) + 1)
    except ValueError:
        next_number = ""
    default_department = next((name for key, name in
                               (("ss", "СС"), ("vvk", "ВВК"), ("had", "HAD"), ("di", "DI")) if key in enabled), "DI")

    def ids(text, pattern):
        return " ".join(re.findall(pattern, text))

    mine = user_profile.load(cfg, panel.logs_dir)
    popup = _popup(panel, "GOV-отчёт")
    number = _field(popup, 0, "№ выплаты:", next_number, 12)
    department = _field(popup, 1, "Отдел:", mine["department"] or saved.get("department") or default_department, 12)
    close = _field(popup, 2, "Неделя закрывается (сб, 20:00):",
                   default_close_date().strftime("%d.%m.%Y"), 12)
    user = _field(popup, 3, "Мой Discord ID:", mine["discord_id"] or ids(person, r"<@!?(\d+)>"))
    roles = _field(popup, 4, "ID ролей для пинга:", mine["gov_roles"] or ids(pings, r"<@&(\d+)>"))
    default_link = _field(popup, 5, "Общая ссылка на скрины:")

    table = tk.Frame(popup)
    table.grid(row=6, column=0, columnspan=2, padx=12, pady=(8, 0), sticky="w")
    for column, text in enumerate(("Работа", "Кол-во", "Своя ссылка (пусто — общая)")):
        tk.Label(table, text=text, fg="#505050").grid(row=0, column=column, sticky="w", padx=(0, 6))
    window = sorting.window_for_close(default_close_date())
    auto = gov_report.auto_quantities(panel.logs_dir, window)
    fields = [f for f in gov_report.FIELDS if f[2] is None or f[2] in sections or auto[f[0]]]
    quantities, link_entries = {}, {}
    total_text = tk.StringVar()
    for i, (key, label, _) in enumerate(fields, start=1):
        tk.Label(table, text=label).grid(row=i, column=0, sticky="w", padx=(0, 6), pady=1)
        quantities[key] = tk.StringVar(value="0")
        tk.Entry(table, textvariable=quantities[key], width=6).grid(row=i, column=1, sticky="w", padx=(0, 6))
        link_entries[key] = tk.Entry(table, width=34)
        link_entries[key].grid(row=i, column=2, sticky="w")

    screens_text = tk.StringVar()
    hint_text = tk.StringVar()
    error = tk.StringVar()
    loaded = {"window": window, "folder": None}

    def read_quantities():
        result = {}
        for key, var in quantities.items():
            text = str(var.get()).strip() or "0"
            if not text.isdigit():
                raise ValueError("Количество — целое число")
            result[key] = int(text)
        return result

    def update_total(*_):
        try:
            prices = gov_report.load_prices(prices_path)
            total = sum(item["money"] for item in gov_report.make_items(prices, read_quantities()))
        except Exception:
            total_text.set("Итого: —")
            return
        limits = prices["limits"]
        if total < limits["min"]:
            total_text.set(gov_report.below_minimum_message(total, limits["min"]))
        elif total > limits["max"]:
            total_text.set(f"Итого: {gov_report.money(limits['max'])} (максимум; работ на {gov_report.money(total)})")
        else:
            total_text.set(f"Итого: {gov_report.money(total)}")

    def selected_window():
        return sorting.window_for_close(datetime.strptime(close.get().strip(), "%d.%m.%Y").date())

    def collect_screens(chosen):
        screens_text.set("Собираю скрины недели…")
        extra = _load_json(panel.logs_dir / "gov_target.json").get("path")

        def work():
            try:
                folder, counts, problems = gov_collect.collect(
                    cfg, root, unsorted_dir, panel.logs_dir, chosen, extra)
                message = f"Скрины собраны — {gov_collect.summary(counts)}"
                if problems:
                    message += f"\n⚠️ {problems[0]}"
                    for problem in problems:
                        actionlog.log_action(panel.logs_dir, "GOV: сбор скринов", "warn", problem)
            except Exception as e:
                folder, message = None, f"⚠️ Скрины собрать не удалось: {e}"
                actionlog.log_action(panel.logs_dir, "GOV: сбор скринов", "error", e)

            def show():
                loaded["folder"] = folder
                if popup.winfo_exists():
                    screens_text.set(message)

            panel.post(show)

        threading.Thread(target=work, daemon=True).start()

    def reload():
        try:
            chosen = selected_window()
        except ValueError:
            error.set("Дата: ДД.ММ.ГГГГ")
            return
        loaded["window"] = chosen
        found = gov_report.auto_quantities(panel.logs_dir, chosen)
        shots = len(gov_collect.wave_shots(cfg, unsorted_dir, chosen))
        hint = ""
        if "recruit" in quantities:
            waves = gov_report.logged_waves(panel.logs_dir, chosen)
            if not waves and shots >= 2:  # волны только заскринены, без записи в журнал DI
                found["recruit"] = shots // 2
                hint = f"Наборы подставлены по скринам волн ({shots}) — проверь, нет ли пересъёмок"
            elif shots and shots != waves:
                hint = f"Гос. волн в журнале DI: {waves}, скринов: {shots}. Наборы взяты из журнала"
        hint_text.set(hint)
        for key, var in quantities.items():
            var.set(str(found[key]))
        error.set("")
        update_total()
        gov_collect.ensure_discord_folders(cfg, root, sections)
        collect_screens(chosen)

    def open_folder(path):
        if path is not None and hasattr(os, "startfile"):
            os.startfile(path)

    tk.Label(popup, textvariable=total_text, font=("Segoe UI", 9, "bold")).grid(
        row=7, column=0, columnspan=2, padx=12, pady=(6, 0))
    tk.Label(popup, textvariable=hint_text, wraplength=480, fg="#a05000").grid(
        row=12, column=0, columnspan=2, padx=12, pady=(0, 4))
    tk.Label(popup, textvariable=screens_text, wraplength=480, fg="#204060").grid(
        row=8, column=0, columnspan=2, padx=12, pady=(4, 0))
    tools = tk.Frame(popup)
    tools.grid(row=9, column=0, columnspan=2, pady=4)
    tk.Button(tools, text="Обновить за эту неделю", command=reload).pack(side="left", padx=4)
    tk.Button(tools, text="Папка скринов", command=lambda: open_folder(loaded["folder"])).pack(side="left", padx=4)
    tk.Button(tools, text="Папка для Discord", command=lambda: open_folder(
        gov_collect.ensure_discord_folders(cfg, root, sections))).pack(side="left", padx=4)
    tk.Label(popup, textvariable=error, fg="#a00000", wraplength=480).grid(row=10, column=0, columnspan=2)

    def confirm():
        links = {key: entry.get().strip() for key, entry in link_entries.items()}
        links["default"] = default_link.get().strip()
        user_ids = re.findall(r"\d{5,}", user.get())
        role_ids = re.findall(r"\d{5,}", roles.get())
        try:
            chosen = selected_window()
        except ValueError:
            error.set("Дата: ДД.ММ.ГГГГ")
            return
        if chosen != loaded["window"]:
            reload()
            error.set("Неделя изменена — количества обновлены, проверьте их")
            return
        try:
            amounts = read_quantities()
            prices = gov_report.load_prices(prices_path)
        except Exception as e:
            error.set(str(e))
            return
        total = sum(item["money"] for item in gov_report.make_items(prices, amounts))
        if total < prices["limits"]["min"]:
            error.set(gov_report.below_minimum_message(total, prices["limits"]["min"]))
            return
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
            state_path.write_text(json.dumps({
                "number": number.get().strip(), "department": department.get().strip(),
                "user_id": user_ids[0], "role_ids": " ".join(role_ids)}, ensure_ascii=False), encoding="utf-8")
        except Exception as e:
            panel._report_ui_error("GOV-отчёт", e)
        panel._save_profile(user_id=user_ids[0])
        panel.sync_profile(discord_id=user_ids[0], gov_roles=" ".join(role_ids),
                           department=department.get().strip())
        if "<@" in person:
            person_text = re.sub(r"<@!?[^>]*>", f"<@{user_ids[0]}>", person, count=1)
        else:
            person_text = f"<@{user_ids[0]}> {person}".strip()
        values = (number.get().strip(), department.get().strip(), links, person_text,
                  " ".join(f"<@&{r}>" for r in role_ids), chosen, amounts)
        popup.destroy()
        on_ok(*values)

    tk.Button(popup, text="Сформировать", width=14, command=confirm).grid(row=11, column=0, columnspan=2, pady=8)
    reload()
    for var in quantities.values():
        var.trace_add("write", update_total)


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
    mine = user_profile.load(cfg, panel.logs_dir)
    own = user_profile.identity(mine)
    popup = _popup(panel, "Грамота / медаль")
    kind = tk.StringVar(value=awards.GRAMOTA)
    for i, (key, label) in enumerate(awards.FOLDERS.items()):
        ttk.Radiobutton(popup, text=label, value=key, variable=kind).grid(row=0, column=i, padx=12, pady=(10, 4))
    number = _field(popup, 1, "№ запроса:", "1", 8)
    user = _field(popup, 2, "Мой Discord ID:", mine["discord_id"])
    identity = _field(popup, 3, "Имя Фамилия | ID-карты:",
                      own if cfg.get("profile") is not None and own else saved.get("identity") or own)
    position = _field(popup, 4, "Должность:", mine["position"] or saved.get("position", ""))
    tenure = _field(popup, 5, f"Выслуга лет (грамота, от {options['min_tenure']}):",
                    user_profile.stazh(mine) or saved.get("tenure", ""), 8)
    link = _field(popup, 6, "Ссылка на скрины и планшет:")
    result = tk.StringVar(value=f"Сначала соберите {options['min_pmp']} скринов ПМП, загрузите их и вставьте ссылку.")
    tk.Label(popup, textvariable=result, wraplength=440, justify="left").grid(row=8, column=0, columnspan=2, padx=12, pady=(0, 8))

    busy = {"on": False}

    def collect():
        value = number.get().strip()
        if not value.isdigit():
            result.set("⚠️ Номер запроса — число")
            return
        if busy["on"]:
            return
        busy["on"] = True
        chosen_kind = kind.get()
        result.set("Собираю скрины…")

        def work():  # сжатие двух десятков PNG занимает секунды — не в потоке окна
            try:
                done, error = awards.collect(
                    cfg, root / cfg.get("unsorted_dir", "Не обработанные скрины"), root / "Награды",
                    panel.logs_dir / "awards_used.json", chosen_kind, value), None
            except Exception as e:
                done, error = None, str(e)

            def show():
                busy["on"] = False
                if done:
                    folder, count, tablet = done
                    actionlog.log_action(panel.logs_dir, "Награда: скрины собраны", "ok", folder.name)
                    message = f"✅ Скопировано {count} скринов в «Награды/{folder.name}»" + (
                        "" if tablet else "\n⚠️ Скрина планшета нет — сделайте его (Num 2)")
                    if hasattr(os, "startfile"):
                        os.startfile(folder)
                else:
                    message = f"⚠️ {error}"
                if popup.winfo_exists():
                    result.set(message)

            panel.post(show)

        threading.Thread(target=work, daemon=True).start()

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
        name, static = user_profile.split_identity(identity.get())
        panel.sync_profile(discord_id=user_ids[0], name=name, static=static, position=position.get().strip())
        panel.show_report_popup("Запрос на награду", text, None)

    buttons = tk.Frame(popup)
    buttons.grid(row=7, column=0, columnspan=2, pady=8)
    tk.Button(buttons, text="Собрать скрины", width=16, command=collect).pack(side="left", padx=4)
    tk.Button(buttons, text="Сформировать текст", width=18, command=make_text).pack(side="left", padx=4)
