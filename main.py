import ctypes
import faulthandler
import json
import queue
import shutil
import sys
import threading
import time
import traceback
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

import keyboard

import actionlog
import apppaths
import compress
import departments
import press_guard
import reprimand
import capture
import classify
import cleanup
import dedupe
import detect
import duty
import duty_options
import jsonio
import prices_editor
import reports
import review
import sorting
import sound
import storage
import support_ui
import updates
import user_profile
from panel import Panel

SCRIPT_DIR = apppaths.APP_DIR  # папка программы: рядом с main.py или с exe

duplicate_guard = dedupe.DuplicateGuard()  # окна переопределяются из config.json в main()


def load_config():
    cfg = jsonio.read_json(SCRIPT_DIR / "config.json")
    # личные значения (имя, статик и т. п.) — в config.local.json, в git он не попадает
    local = SCRIPT_DIR / "config.local.json"
    if local.exists():
        merge_config(cfg, jsonio.read_json(local))
    return cfg


def merge_config(base: dict, extra: dict):
    """Накладывает extra на base; вложенные разделы объединяются по ключам."""
    for key, value in extra.items():
        if isinstance(value, dict) and isinstance(base.get(key), dict):
            merge_config(base[key], value)
        else:
            base[key] = value


def resolve_paths(cfg):
    root = (SCRIPT_DIR / cfg["project_root"]).resolve()
    return {
        "root": root,
        "unsorted_dir": root / cfg["unsorted_dir"],
        "logs_dir": root / cfg["logs_dir"],
    }


def grab_game_frame(cfg, panel):
    """Скрин игры. Оверлей на время снимка прячем, иначе он попадает в сам скрин."""
    process_name = cfg.get("overlay", {}).get("attach_to_process", "GTA5.exe")
    with panel.overlay_hidden():
        return capture.grab_active_window(process_name)


def check_bodycam(cfg, img) -> bool:
    try:
        return detect.analyze(img, cfg, need_action=False)[2]
    except Exception:
        return False


DUTY_STAGE_LABELS = {"start": "Встал", "cont": "Продолжил", "end": "Закончил"}


def _copy_into_active_shift(cfg, paths, screenshot_path, shift=None, stage_label="") -> str:
    """Если сейчас идёт дежурство — докладывает копию скрина в отдельную папку этого
    дежурства (имя файла в копии начинается с накопленного времени на дежурстве) и
    возвращает строку для статуса вида ' | на дежурстве 00:42'. Оригинал в обычной папке
    категории не трогаем — это просто дополнительная копия для удобства, сортировка/отчёты
    по-прежнему работают с обычными папками категорий."""
    if shift is None:
        shift = duty.load_active_shift(paths["logs_dir"])
    if not shift:  # None — смены нет; False — смена есть, но чужая (другая локация)
        return ""
    try:
        elapsed = duty.elapsed_str(shift)
        shift_dir = paths["unsorted_dir"] / cfg.get("duty_shift_folder", "Дежурства по сменам") / duty.shift_folder_name(shift)
        shift_dir.mkdir(parents=True, exist_ok=True)
        # имя копии: «время на дежурстве [этап] исходное имя» — так папка смены сортируется по ходу смены
        prefix = f"{elapsed.replace(':', '-')} {stage_label + ' ' if stage_label else ''}"
        shutil.copy2(screenshot_path, shift_dir / f"{prefix}{screenshot_path.name}")
        return f"\nНа дежурстве: {elapsed} → папка смены «{shift_dir.name}»"
    except Exception:
        return ""


def gov_target_dir(paths):
    """Дополнительная папка для скринов GOV (выбирается кнопкой в меню): либо None."""
    try:
        data = json.loads((paths["logs_dir"] / "gov_target.json").read_text(encoding="utf-8"))
        return Path(data["path"]) if data.get("path") else None
    except Exception:
        return None


def do_simple_capture(cfg, paths, panel, mode):
    """Режимы «МП» и «Гос. волна»: снимок кладётся в свою папку как есть — без распознавания
    действий и баллов. Для гос. волны только предупреждаем, если не видно bodycam."""
    img = grab_game_frame(cfg, panel)
    folder = departments.SIMPLE_MODES[mode]
    warning = ""
    if mode == departments.WAVE_MODE and not check_bodycam(cfg, img):
        warning = "\n⚠️ bodycam не распознана — проверьте скрин"
    path = storage.save_screenshot(img, folder, paths["unsorted_dir"])
    storage.append_screenshot_log(paths["logs_dir"], {
        "category": folder, "mode": mode, "action": mode,
        "file": path.name, "status": "ok", "text": "",
    })
    shift_note = _copy_into_active_shift(cfg, paths, path)
    panel.set_status(f"✅ Скрин «{mode}» сохранён\n{path.name}{warning}{shift_note}")
    sound.play("capture_warn" if warning else "capture_ok", cfg["sounds"])


def do_capture(cfg, paths, panel):
    try:
        if panel.current_mode in departments.SIMPLE_MODES:
            do_simple_capture(cfg, paths, panel, panel.current_mode)
            return
        img = grab_game_frame(cfg, panel)
        ocr_error = None
        try:
            text, action, bodycam_ok = detect.analyze(img, cfg)
        except Exception as e:  # кадр всё равно сохраняем — повторить момент в игре нельзя
            text, action, bodycam_ok, ocr_error = "", None, False, e
        category = classify.category_for(action, panel.current_mode)

        if category and bodycam_ok:
            final_category = category
            status = "ok"
        elif category and not bodycam_ok:
            final_category = cfg["review_folder"]
            status = "no_bodycam"
        else:
            final_category = cfg["review_folder"]
            status = "unrecognized"
        if ocr_error is not None:
            status = "ocr_error"
            actionlog.log_action(paths["logs_dir"], "Распознавание", "error", repr(ocr_error))

        if status == "ok" and duplicate_guard.is_duplicate(action, text):
            final_category = cfg["review_folder"]
            status = "duplicate"

        path = storage.save_screenshot(img, final_category, paths["unsorted_dir"])
        storage.append_screenshot_log(paths["logs_dir"], {
            "category": category or "", "mode": panel.current_mode, "action": action or "",
            "file": path.name, "status": status, "text": text,
        })

        shift_note = _copy_into_active_shift(cfg, paths, path)

        if status == "ok":
            panel.set_status(f"✅ {category} [{panel.current_mode}]\n{path.name}{shift_note}")
            sound.play("capture_ok", cfg["sounds"])
        elif status == "duplicate":
            panel.set_status(f"♻️ Повтор: {category} уже засчитан\nСкрин в '{cfg['review_folder']}'.\n{path.name}{shift_note}")
            sound.play("capture_warn", cfg["sounds"])
        elif status == "no_bodycam":
            panel.set_status(f"⚠️ {category}, но НЕТ bodycam!\nСкрин ушёл в '{cfg['review_folder']}'.\n{path.name}{shift_note}")
            sound.play("capture_warn", cfg["sounds"])
        elif status == "ocr_error" and panel.ocr_missing is True:
            panel.set_status(f"📁 Русского OCR нет — скрин в '{cfg['review_folder']}', разбирать вручную.\n{path.name}{shift_note}")
            sound.play("capture_unrecognized", cfg["sounds"])
        elif status == "ocr_error":
            panel.set_status(f"❌ Ошибка OCR: {ocr_error}\nСкрин сохранён в '{cfg['review_folder']}'.\n{path.name}{shift_note}")
            sound.play("capture_unrecognized", cfg["sounds"])
        else:
            panel.set_status(f"❓ Не распознано (режим {panel.current_mode}).\nСкрин в '{cfg['review_folder']}'.\n{path.name}{shift_note}")
            sound.play("capture_unrecognized", cfg["sounds"])
    except Exception as e:
        panel.set_status(f"❌ Ошибка захвата: {e}")


def do_tablet(cfg, paths, panel):
    try:
        img = grab_game_frame(cfg, panel)
        path = storage.save_screenshot(img, cfg["tablet_folder"], paths["unsorted_dir"])
        storage.append_screenshot_log(paths["logs_dir"], {
            "category": cfg["tablet_folder"], "mode": "", "action": "планшет",
            "file": path.name, "status": "ok", "text": "",
        })
        panel.set_status(f"✅ Скрин планшета сохранён\n{path.name}")
        sound.play("tablet", cfg["sounds"])
    except Exception as e:
        panel.set_status(f"❌ Ошибка захвата планшета: {e}")


def do_sort(cfg, paths, panel, config_dir_rel, label, window=None):
    try:
        config_dir = paths["root"] / config_dir_rel
        count, lines, skipped = sorting.run_sort(config_dir, window)
        extra = ""
        if window:
            extra = f"\nНеделя: {window[0]:%d.%m %H:%M} — {window[1]:%d.%m %H:%M} МСК"
            if skipped:
                extra += f"\nПропущено скринов не из этой недели: {skipped}"
        panel.set_status(f"✅ Сортировка «{label}» завершена: {count} файлов{extra}")
        sound.play("log_ok", cfg["sounds"])
        details = f"файлов: {count}" + (f", вне недели пропущено: {skipped}" if window else "")
        actionlog.log_action(paths["logs_dir"], f"Сортировка ({label})", "ok", details)
    except Exception as e:
        panel.set_status(f"❌ Ошибка сортировки «{label}»: {e}")
        actionlog.log_action(paths["logs_dir"], f"Сортировка ({label})", "error", e)


def do_delete(cfg, paths, panel, delete_func, label):
    try:
        delete_func(paths["root"])
        panel.set_status(f"✅ «{label}» выполнено")
        sound.play("log_ok", cfg["sounds"])
        actionlog.log_action(paths["logs_dir"], label, "ok")
    except Exception as e:
        panel.set_status(f"❌ Ошибка «{label}»: {e}")
        actionlog.log_action(paths["logs_dir"], label, "error", e)


def do_report(cfg, paths, panel, report_func, label, **report_kwargs):
    try:
        reports_dir = paths["root"] / "reports"
        text, filepath, warnings = report_func(paths["root"], reports_dir, **report_kwargs)
        note = f"\n⚠️ замечаний: {len(warnings)}" if warnings else ""
        panel.set_status(f"✅ Отчёт «{label}» готов\n{filepath.name}{note}")
        sound.play("log_ok", cfg["sounds"])
        for warning in warnings:
            actionlog.log_action(paths["logs_dir"], f"Отчёт: {label}", "warn", warning)
        details = filepath.name
        if report_kwargs.get("departments") is not None:
            details += f" | отделы: {','.join(report_kwargs['departments']) or 'только Прочее'}"
        actionlog.log_action(paths["logs_dir"], f"Отчёт: {label}", "ok", details)
        panel.post(lambda: panel.show_report_popup(label, text, filepath))
        if warnings:
            panel.post(lambda: messagebox.showwarning(f"{label}: проверьте перед отправкой", "\n\n".join(warnings[:15])))
    except Exception as e:
        panel.set_status(f"❌ Ошибка отчёта «{label}»: {e}")
        actionlog.log_action(paths["logs_dir"], f"Отчёт: {label}", "error", e)


def do_reprimand(cfg, paths, panel, since, norms, groups, label):
    try:
        text, summary = reprimand.run(
            paths["unsorted_dir"], paths["root"] / "Выговоры", since, norms,
            paths["logs_dir"] / "reprimand_used.json", groups, cfg.get("copy_jpeg_quality", compress.DEFAULT_QUALITY))
        panel.set_status("✅ Скрины для выговора собраны" if "Всё собрано" in text
                         else "⚠️ Для выговора скринов пока не хватает")
        sound.play("log_ok", cfg["sounds"])
        actionlog.log_action(paths["logs_dir"], f"Выговор: {label}", "ok", summary.parent.name)
        panel.post(lambda: panel.show_report_popup(label, text, summary))
    except Exception as e:
        panel.set_status(f"❌ Ошибка сбора скринов для выговора: {e}")
        actionlog.log_action(paths["logs_dir"], f"Выговор: {label}", "error", e)


def do_duty_stage(cfg, paths, panel, location_code, stage, also_rank):
    try:
        # состояние смены читаем ДО handle_stage: на «Закончил» оно там удаляется, а скрин
        # конца дежурства должен попасть в папку этой же смены
        shift = duty.load_active_shift(paths["logs_dir"])
        text, note = duty.handle_stage(location_code, stage, paths["logs_dir"], also_rank=also_rank,
                                       max_gap_min=cfg.get("duty_max_gap_min", 35))
        if stage == "start":
            shift = duty.load_active_shift(paths["logs_dir"])  # смена только что началась
        elif shift is not None and shift.get("location_code") != location_code:
            shift = False  # активна смена другой локации — не смешиваем скрины

        process_name = cfg.get("overlay", {}).get("attach_to_process", "GTA5.exe")
        focused = duty.focus_game(process_name)
        options = duty_options.load(paths["logs_dir"], cfg)
        send_chat = options["send_chat"] and focused
        if send_chat:
            duty.send_faction_message(text)
        if options["open_phone"] and focused:
            duty.open_phone()
        else:
            time.sleep(0.4)  # дать окну «Дежурство» закрыться до снимка

        img = grab_game_frame(cfg, panel)
        bodycam_ok = check_bodycam(cfg, img)
        folder = duty.LOCATIONS[location_code]["folder"]
        final_category = folder if bodycam_ok else cfg["review_folder"]
        status = "ok" if bodycam_ok else "no_bodycam"

        path = storage.save_screenshot(img, final_category, paths["unsorted_dir"])
        storage.append_screenshot_log(paths["logs_dir"], {
            "category": folder, "mode": location_code, "action": f"дежурство_{stage}",
            "file": path.name, "status": status, "text": text,
        })

        shift_note = _copy_into_active_shift(cfg, paths, path, shift, DUTY_STAGE_LABELS.get(stage, ""))
        if not shift_note and stage != "start":
            shift_note = "\n⚠️ смена не найдена — скрин не попал в папку смены"

        bodycam_note = "" if bodycam_ok else "\n⚠️ НЕТ bodycam — скрин в папке проверки!"
        if not focused and (options["send_chat"] or options["open_phone"]):
            bodycam_note += "\n⚠️ игра не получила фокус — клавиши не отправлялись, проверь скрин"
        if location_code != "ПМП" and not options["open_phone"]:
            bodycam_note += "\n⚠️ телефон не открывался — для GOV скрины дежурства нужны с телефоном"
        shown = f"/f {text}" if send_chat else text
        panel.set_status(f"{shown}\n{note}{bodycam_note}\n{path.name}{shift_note}")
        sound.play("duty" if bodycam_ok else "capture_warn", cfg["sounds"])
        actionlog.log_action(
            paths["logs_dir"], f"Дежурство: {stage} ({location_code})", status,
            (f"/f {text}" if send_chat else text) + (f" | {note}" if note else "") + (" | в папку смены" if shift_note.startswith("\nНа дежурстве") else ""),
        )
    except Exception as e:
        panel.set_status(f"❌ Ошибка дежурства: {e}")
        actionlog.log_action(paths["logs_dir"], f"Дежурство: {stage} ({location_code})", "error", e)


def start_duty_reminder(cfg, paths, panel):
    """Во время городского дежурства напоминает сделать очередной скрин («Продолжил»)."""
    interval = cfg.get("duty_reminder_min", 30)
    last = {"at": 0.0}

    def check():
        try:
            shift = duty.load_active_shift(paths["logs_dir"])
            if interval and shift and shift.get("location_code") != "ПМП":
                minutes = duty.minutes_since_shot(shift)
                if interval <= minutes < 240 and time.time() - last["at"] >= 120:  # забытую смену не пищим вечно
                    last["at"] = time.time()
                    panel.set_status(f"⏰ Скрин дежурства! Прошло {minutes} мин\n"
                                     f"{panel.hotkey_labels['duty']} → «Продолжил»")
                    sound.play("duty_reminder", cfg["sounds"])
        except Exception as e:
            actionlog.log_action(paths["logs_dir"], "Напоминание о дежурстве", "error", repr(e))
        panel.root.after(15000, check)

    panel.root.after(15000, check)


def setup_logging():
    """Весь вывод программы (print, трейсбеки, ошибки Tk и библиотек) — в файл, а не в консоль.
    Запись в окно консоли блокируется, если в нём выделен текст (QuickEdit) или оно не обрабатывает
    вывод, — и тогда зависает поток, который пишет (в том числе интерфейс Tk). Файл такого не делает.
    Заодно faulthandler фиксирует жёсткие падения (сбой в Tk/OCR), а сторож ниже — зависания."""
    log_dir = SCRIPT_DIR / "Logs"
    log_dir.mkdir(exist_ok=True)
    log_path = log_dir / "app_output.log"
    if log_path.exists() and log_path.stat().st_size > 1_000_000:
        log_path.replace(log_dir / "app_output.old.log")
    stream = open(log_path, "a", encoding="utf-8", buffering=1)
    stream.write(f"\n=== запуск {time.strftime('%Y-%m-%d %H:%M:%S')} ===\n")
    sys.stdout = sys.stderr = stream
    faulthandler.enable(stream)
    return stream


def start_ui_watchdog(panel, paths, stream):
    """Если цикл Tk не обновлял пульс дольше 5 с (интерфейс завис) — пишем в журнал действий
    и сбрасываем стеки всех потоков в app_output.log: по ним видно, где именно завис интерфейс."""
    def watch():
        last_dump = 0.0
        while True:
            time.sleep(2)
            stale = time.time() - panel.heartbeat
            if stale > 5 and time.time() - last_dump > 60:
                last_dump = time.time()
                actionlog.log_action(
                    paths["logs_dir"], "Интерфейс не отвечает", "warn",
                    f"{stale:.0f} с без обновления; стеки потоков — Logs/app_output.log",
                )
                stream.write(f"\n--- интерфейс завис {stale:.0f} с, {time.strftime('%H:%M:%S')}: стеки потоков ---\n")
                faulthandler.dump_traceback(file=stream, all_threads=True)

    threading.Thread(target=watch, daemon=True, name="ui-watchdog").start()


def main():
    if "--selftest" in sys.argv:
        sys.exit(apppaths.selftest())
    if "--selftest-update" in sys.argv:
        sys.exit(updates.selftest_swap())
    created = apppaths.ensure_files()  # до всего остального: без config.json запуск невозможен
    stream = setup_logging()
    # два одновременно запущенных экземпляра ставят каждый свой хук — каждое нажатие тогда
    # обрабатывается дважды. Мьютекс не даёт запустить вторую копию.
    _instance_mutex = ctypes.windll.kernel32.CreateMutexW(None, False, "Local\\MajesticCapture_single_instance")
    if ctypes.windll.kernel32.GetLastError() == 183:  # ERROR_ALREADY_EXISTS
        ctypes.windll.user32.MessageBoxW(
            0, "Majestic Capture уже запущен (окно может быть свёрнуто или спрятано).\n"
               "Вторая копия дублировала бы каждое нажатие клавиш, поэтому она закрывается.",
            "Majestic Capture", 0x40)
        return
    cfg = load_config()
    paths = resolve_paths(cfg)
    sound.configure(cfg.get("sounds", {}).get("enabled", True))
    duplicate_guard.windows.update(cfg.get("duplicate_window_sec", {}))
    actionlog.log_action(paths["logs_dir"], "Запуск программы")
    for note in created:
        actionlog.log_action(paths["logs_dir"], "Настройки", "ok", note)

    # Один постоянный рабочий поток на все "тяжёлые" действия (захват/OCR/дежурство),
    # вместо нового потока на каждое нажатие — так безопаснее для WinRT/OCR и позволяет
    # понять, застряло что-то внутри обработки или само нажатие не сработало.
    job_queue = queue.Queue()
    busy = threading.Event()

    def worker_loop():
        while True:
            job = job_queue.get()
            busy.set()
            # выполняем задание в отдельном потоке с таймаутом: если что-то там
            # зависнет намертво (например, игра рухнула посреди отправки клавиш),
            # очередь всё равно не заблокируется навсегда для следующих нажатий.
            done = threading.Event()

            def run():
                try:
                    job()
                except Exception:
                    pass
                finally:
                    done.set()

            threading.Thread(target=run, daemon=True).start()
            if not done.wait(timeout=25):
                panel.set_status("⚠️ Действие зависло дольше 25 сек — пропускаю, очередь не заблокирована")
            busy.clear()

    threading.Thread(target=worker_loop, daemon=True).start()

    # Долгие действия (сортировка, отчёты, выговор, очистка) — в своей очереди без лимита по
    # времени: они не мешают скринам и при этом не выполняются одновременно друг с другом.
    long_queue = queue.Queue()
    long_busy = threading.Event()

    def long_worker_loop():
        while True:
            label, job = long_queue.get()
            long_busy.set()
            try:
                job()
            except Exception as e:
                panel.set_status(f"❌ Ошибка: {label}: {e}")
                actionlog.log_action(paths["logs_dir"], label, "error", repr(e))
            finally:
                long_busy.clear()

    threading.Thread(target=long_worker_loop, daemon=True, name="long-worker").start()

    panel = None  # заполним после создания, нужен для колбэков

    def enqueue_long(label, job):
        if long_busy.is_set() or not long_queue.empty():
            panel.set_status(f"⏳ {label}: в очереди после текущего долгого действия")
        else:
            panel.set_status(f"⏳ {label}...")
        long_queue.put((label, job))

    def enqueue(label, job):
        if busy.is_set() or not job_queue.empty():
            panel.set_status(f"⏳ Предыдущее действие ещё выполняется — {label} подождёт своей очереди")
        else:
            panel.set_status(f"⏳ {label}...")
        job_queue.put(job)

    def on_duty_stage(location_code, stage, also_rank):
        enqueue("дежурство", lambda: do_duty_stage(cfg, paths, panel, location_code, stage, also_rank))

    NATIVE_SORT_ACTIONS = {
        "sort_week": ("Scripts\\Sorting", "недельник"),
        "sort_rank": ("Scripts\\Sorting_Rank", "ранг"),
    }
    NATIVE_DELETE_ACTIONS = {
        "delete_week": None,  # нужна дата недели, см. on_menu_launch
        "delete_rank": cleanup.delete_rank,
        "delete_unsorting": cleanup.delete_unsorting,
    }
    NATIVE_REPORT_ACTIONS = {
        "report_week": reports.run_week_report,
        "report_rank": reports.run_rank_report,
        "report_gov": reports.run_gov_report,
    }
    NATIVE_PRICE_EDITORS = {
        "edit_prices": "Scripts\\Reporter\\data\\prices.json",
        "edit_gov_prices": "Scripts\\Reporter\\data\\gov_prices.json",
    }

    def on_menu_launch(item):
        action = item.get("action")
        if action in NATIVE_SORT_ACTIONS:
            config_dir_rel, label = NATIVE_SORT_ACTIONS[action]
            if action == "sort_week":
                # недельник берёт только скрины своей недели (МСК, сб 20:00 — сб 19:59)
                panel.ask_week_close(
                    lambda window: enqueue_long(f"сортировка ({label})", lambda: do_sort(
                        cfg, paths, panel, config_dir_rel, label, window)),
                    sorting.week_window, sorting.window_for_close)
            else:
                enqueue_long(f"сортировка ({label})", lambda: do_sort(cfg, paths, panel, config_dir_rel, label))
        elif action in NATIVE_DELETE_ACTIONS:
            if item.get("confirm") and not messagebox.askyesno(
                "Подтверждение", f"Точно выполнить «{item['label']}»?\nЭто удалит данные."
            ):
                return
            if action == "delete_week":
                panel.ask_week_close(
                    lambda window: enqueue_long(item["label"], lambda: do_delete(
                        cfg, paths, panel, lambda root: cleanup.delete_week(
                            root, window[1], cfg.get("gov_screens_folder", "GOV скрины")), item["label"])),
                    sorting.week_window, sorting.window_for_close, title="Удалить неделю",
                    note="Папка «Недельник» очистится целиком. GOV-скрины и записи\n"
                         "журналов — только до конца этой недели (журналы уйдут\n"
                         "в Logs/archive), более новые останутся.",
                    button="Удалить", closed_only=True)
                return
            enqueue_long(item["label"], lambda: do_delete(cfg, paths, panel, NATIVE_DELETE_ACTIONS[action], item["label"]))
        elif action in NATIVE_REPORT_ACTIONS:
            def identity():  # «Имя | статик» для шапки; читаем в момент запуска — профиль могли поменять
                return user_profile.identity(user_profile.load(cfg, paths["logs_dir"]))

            def start_report(departments=None, **extra):
                kwargs = {} if departments is None else {"departments": departments}
                kwargs.update(extra)
                enqueue_long(item["label"], lambda: do_report(
                    cfg, paths, panel, NATIVE_REPORT_ACTIONS[action], item["label"], **kwargs))

            if action == "report_week":
                panel.ask_report_departments(
                    lambda chosen, profile, window: start_report(
                        chosen, profile=profile, identity=identity(), window=window))
            elif action == "report_rank":
                panel.ask_report_profile(
                    lambda profile: start_report(profile=profile, identity=identity()), title=item["label"])
            elif action == "report_gov":
                mine = user_profile.load(cfg, paths["logs_dir"])
                panel.ask_gov_params(
                    lambda number, department, links, person, pings, window, quantities: start_report(
                        logs_dir=paths["logs_dir"],
                        prices_path=paths["root"] / "Scripts" / "Reporter" / "data" / "gov_prices.json",
                        number=number, department=department, links=links,
                        person=person, pings=pings, window=window, quantities=quantities,
                    ),
                    person=user_profile.person(mine),
                    pings=user_profile.mentions(mine["gov_roles"]),
                )
            else:
                start_report()
        elif action in NATIVE_PRICE_EDITORS:
            price_path = paths["root"] / NATIVE_PRICE_EDITORS[action]
            prices_editor.open_price_editor(
                panel.root, price_path, item["label"],
                on_saved=lambda changes: actionlog.log_action(
                    paths["logs_dir"], f"Правка цен: {item['label']}", "ok",
                    "; ".join(changes) if changes else "без изменений",
                ),
            )
        elif action == "set_gov_folder":
            current = gov_target_dir(paths)
            chosen = filedialog.askdirectory(
                parent=panel.root, title="Папка для скринов GOV (туда тоже копируются собранные скрины недели)",
                initialdir=str(current) if current and current.exists() else str(paths["root"]))
            if chosen:
                (paths["logs_dir"] / "gov_target.json").write_text(
                    json.dumps({"path": str(Path(chosen))}, ensure_ascii=False), encoding="utf-8")
                actionlog.log_action(paths["logs_dir"], "Папка для скринов GOV выбрана", "ok", chosen)
                panel.set_status(f"✅ При сборе скрины GOV копируются ещё и в:\n{chosen}")
        elif action == "settings":
            panel.show_settings_popup()
        elif action == "reprimand":
            skip = {cfg["review_folder"], cfg.get("duty_shift_folder", "Дежурства по сменам")}
            found = reprimand.list_groups(paths["unsorted_dir"], skip, cfg.get("reprimand_groups"))
            if not found:
                messagebox.showinfo("Выговор", "В папке «Не обработанные скрины» нет скринов по категориям.")
                return
            groups = {name: folders for name, folders, _ in found}
            rows = [(name, count, ", ".join(folders) if len(folders) > 1 else "") for name, folders, count in found]
            panel.ask_reprimand(
                rows,
                lambda since, norms: enqueue_long(item["label"], lambda: do_reprimand(
                    cfg, paths, panel, since, norms, groups, item["label"])),
                reprimand.parse_since,
            )
        elif action == "review_unsorted":
            review.open_review_popup(
                panel.root, paths["unsorted_dir"], cfg["review_folder"],
                on_action=lambda act, details: actionlog.log_action(paths["logs_dir"], act, "ok", details),
            )

    def key_label(key):
        return "Num " + key[4:] if key.startswith("num ") else key.upper()

    hotkey_labels = {name: key_label(key) for name, key in cfg["hotkeys"].items()}

    panel = Panel(
        cfg["modes"], on_duty_stage=on_duty_stage,
        logs_dir=paths["logs_dir"], sounds_cfg=cfg["sounds"],
        menu_sections=cfg.get("menu", []), on_menu_launch=on_menu_launch,
        overlay_cfg=cfg.get("overlay"),
        prices_path=paths["root"] / "Scripts" / "Reporter" / "data" / "prices.json",
        hotkey_labels=hotkey_labels,
        duty_defaults=cfg,
    )

    hk = cfg["hotkeys"]

    # keyboard.add_hotkey() сверяет ТОЧНОЕ множество всех зажатых в системе клавиш с
    # набором клавиш хоткея — поэтому одиночный хоткей вроде F9 не срабатывает, если
    # параллельно зажата вообще любая другая клавиша (например W при беге). Поэтому
    # реагируем на саму клавишу. Дубли (автоповтор ОС, два пути доставки) гасит press_guard.
    guard = press_guard.PressGuard()
    debounce = dedupe.Debounce(cfg.get("capture_debounce_sec", 1.0))

    # Клавиши цифрового блока ("num 0".."num 9") нельзя вешать по имени: у библиотеки имя
    # "num 0" совпадает с цифрой 0 верхнего ряда (и "num 1" цепляет ещё и запятую), и набор
    # цифр в чате вызывал бы хоткеи. Вешаемся на скан-код и отсекаем всё, что не из цифрового
    # блока (event.is_keypad), — так работает и при включённом, и при выключенном NumLock.
    NUMPAD_SCAN_CODES = {
        "num 0": 82, "num 1": 79, "num 2": 80, "num 3": 81, "num 4": 75,
        "num 5": 76, "num 6": 77, "num 7": 71, "num 8": 72, "num 9": 73,
    }

    # ОСНОВНОЙ путь — опрос состояния клавиш (GetAsyncKeyState) в отдельном потоке: системный
    # хук клавиатуры у процесса регулярно «глох», а опрос от него не зависит и не ждёт Tk.
    # Хук оставлен запасным: опрос видит цифровой блок только при включённом NumLock.
    poll_targets = {}
    user32 = ctypes.windll.user32
    user32.GetAsyncKeyState.argtypes = [ctypes.c_int]
    user32.GetAsyncKeyState.restype = ctypes.c_short
    POLL_VK = {f"num {n}": 0x60 + n for n in range(10)}
    POLL_VK.update({f"f{n}": 0x6F + n for n in range(1, 25)})

    # Когда курсор стоит в поле ввода окна программы (стаж, ID, баллы…), цифровой блок — это
    # набор цифр, а не хоткеи. Состояние обновляем в потоке Tk (опрос ниже), хуки его только читают.
    typing_state = {"on": False}

    def focus_is_text_field():
        try:
            widget = panel.root.focus_get()
        except Exception:  # у выпадающих списков Combobox focus_get бросает KeyError
            return False
        if not isinstance(widget, (tk.Entry, tk.Text, tk.Spinbox, ttk.Entry)):
            return False
        try:
            return str(widget.cget("state")) not in ("disabled", "readonly")
        except Exception:
            return True

    def watch_focus():
        typing_state["on"] = focus_is_text_field()
        panel.root.after(25, watch_focus)

    def poll_hotkeys():
        last_error = 0.0
        while True:
            try:
                for key, handler in list(poll_targets.items()):
                    vk = POLL_VK.get(key)
                    if vk is None:
                        continue
                    if user32.GetAsyncKeyState(vk) & 0x8000:
                        guard.seen_by_poll(key)
                        if not typing_state["on"] and guard.claim(key, time.time(), from_poll=True):
                            handler()
                    elif guard.is_down(key):
                        guard.release_seen_by_poll(key)
            except Exception as e:
                if time.time() - last_error > 60:
                    last_error = time.time()
                    actionlog.log_action(paths["logs_dir"], "Ошибка опроса клавиш", "error", repr(e))
            time.sleep(0.01)

    def register_key(key, handler):
        keypad = key in NUMPAD_SCAN_CODES
        target = NUMPAD_SCAN_CODES[key] if keypad else key

        poll_targets[key] = handler

        def on_down(event):
            if keypad and not event.is_keypad:
                return
            if cfg.get("overlay", {}).get("debug"):
                with open(SCRIPT_DIR / "hotkey_debug.log", "a", encoding="utf-8") as f:
                    f.write(f"{time.strftime('%H:%M:%S')} key={key} scan={event.scan_code} "
                            f"keypad={event.is_keypad} delay={time.time() - event.time:.3f}\n")
            if guard.hook_down(key, event.time) and not typing_state["on"]:
                handler()

        def on_up(event):
            if keypad and not event.is_keypad:
                return
            guard.release(key, event.time)

        keyboard.on_press_key(target, on_down)
        keyboard.on_release_key(target, on_up)

    def once(key, label, job):
        """Захват в очередь, но не чаще раза в секунду на клавишу."""
        if debounce.allow(key):
            enqueue(label, job)

    def register_hotkeys():
        register_key(hk["capture"], lambda: once("capture", "скрин", lambda: do_capture(cfg, paths, panel)))
        register_key(hk["tablet"], lambda: once("tablet", "планшет", lambda: do_tablet(cfg, paths, panel)))
        # эти трогают виджеты Tk — обязательно через очередь, т.к. хоткей стреляет из чужого потока
        register_key(hk["duty"], lambda: panel.post(panel.show_duty_popup))
        register_key(hk["cycle_mode"], lambda: panel.post(panel.cycle_mode))
        if "toggle_overlay" in hk:
            register_key(hk["toggle_overlay"], lambda: panel.post(panel.toggle_overlay))

    register_hotkeys()
    panel.root.after(25, watch_focus)
    threading.Thread(target=poll_hotkeys, daemon=True, name="hotkey-poll").start()

    start_duty_reminder(cfg, paths, panel)
    start_ui_watchdog(panel, paths, stream)
    panel.is_busy = lambda: (busy.is_set() or long_busy.is_set()
                             or not job_queue.empty() or not long_queue.empty())
    panel.root.after(1000, lambda: support_ui.check_ocr(panel, cfg["ocr_lang"]))
    if updates.load_settings(paths["logs_dir"])["on_start"]:
        panel.root.after(3000, lambda: support_ui.check_updates(panel))
    panel.run()


if __name__ == "__main__":
    try:
        main()
    except Exception:
        details = traceback.format_exc()
        try:
            print(details)
        except Exception:
            pass
        # без консоли ошибка запуска была бы невидима — показываем окно
        ctypes.windll.user32.MessageBoxW(
            0, "Majestic Capture не запустился:\n\n" + details[-800:] + "\nПодробности: Logs/app_output.log",
            "Majestic Capture — ошибка", 0x10)
