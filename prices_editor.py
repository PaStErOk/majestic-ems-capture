"""Универсальный редактор вложенных числовых JSON-прайсов (prices.json, gov_prices.json).
Рекурсивно находит все числовые "листья" в структуре и делает для каждого поле ввода,
подписанное полным путём (Раздел > Подраздел > ... > ключ). Сохраняет обратно с той же
вложенностью, не трогая структуру файла.
"""
import tkinter as tk
from pathlib import Path
from tkinter import messagebox, ttk

import jsonio


def _collect_leaves(data, path=()):
    """Возвращает список (path_tuple, value) для всех числовых листьев."""
    leaves = []
    if isinstance(data, dict):
        for key, value in data.items():
            leaves.extend(_collect_leaves(value, path + (key,)))
    elif isinstance(data, (int, float)) and not isinstance(data, bool):
        leaves.append((path, data))
    return leaves


def _set_by_path(data, path, value):
    node = data
    for key in path[:-1]:
        node = node.setdefault(key, {})
    node[path[-1]] = value


def apply_changes(json_path: Path, old_values: dict, new_values: dict) -> list:
    """Перечитывает файл и меняет только исправленные значения: пока редактор открыт, программа
    могла дописать в него новое (например, название MEM-мероприятия). Возвращает список правок."""
    changed = {path: v for path, v in new_values.items() if old_values.get(path) != v}
    if not changed:
        return []
    data = jsonio.read_json(json_path)
    for path, value in changed.items():
        _set_by_path(data, path, value)
    jsonio.write_json(json_path, data)
    return [f"{' > '.join(p)}: {old_values.get(p)} -> {v}" for p, v in changed.items()]


def open_price_editor(parent, json_path: Path, title: str, on_saved=None):
    try:
        data = jsonio.read_json(json_path)
    except Exception as e:
        messagebox.showerror("Ошибка", f"Не удалось открыть {json_path}:\n{e}")
        return

    leaves = _collect_leaves(data)

    popup = tk.Toplevel(parent)
    popup.title(title)
    popup.geometry("520x600")

    canvas = tk.Canvas(popup, borderwidth=0)
    scrollbar = ttk.Scrollbar(popup, orient="vertical", command=canvas.yview)
    inner = tk.Frame(canvas)
    inner.bind("<Configure>", lambda e: canvas.configure(scrollregion=canvas.bbox("all")))
    canvas.create_window((0, 0), window=inner, anchor="nw")
    canvas.configure(yscrollcommand=scrollbar.set)
    # canvas/scrollbar упаковываются В КОНЦЕ (ниже): иначе они забирают всё окно, а кнопки и
    # статус, упакованные после них, оказываются зажаты сбоку списка

    entries = {}
    last_section = None
    row = 0
    for path, value in leaves:
        section = path[0]
        if section != last_section:
            tk.Label(inner, text=section, font=("Segoe UI", 10, "bold")).grid(
                row=row, column=0, columnspan=2, sticky="w", pady=(10, 2)
            )
            row += 1
            last_section = section

        label_text = " > ".join(path[1:]) if len(path) > 1 else path[0]
        tk.Label(inner, text=label_text, wraplength=320, justify="left").grid(
            row=row, column=0, sticky="w", padx=(12, 6), pady=1
        )
        var = tk.StringVar(value=str(value))
        entry = tk.Entry(inner, textvariable=var, width=8)
        entry.grid(row=row, column=1, sticky="e", padx=(0, 8), pady=1)
        entries[path] = var
        row += 1

    status_var = tk.StringVar(value="")
    status_lbl = tk.Label(popup, textvariable=status_var, fg="#206020")

    old_values = dict(leaves)

    def save():
        new_values = {}
        try:
            for path, var in entries.items():
                num = float(var.get().strip().replace(",", "."))
                new_values[path] = int(num) if num.is_integer() else num
        except ValueError as e:
            status_var.set(f"⚠️ Некорректное число: {e}")
            return

        try:
            changes = apply_changes(json_path, old_values, new_values)
        except Exception as e:
            status_var.set(f"⚠️ Не удалось сохранить: {e}")
            return

        status_var.set("✅ Сохранено")
        old_values.update(new_values)
        if on_saved is not None:
            on_saved(changes)

    btn_frame = tk.Frame(popup)
    tk.Button(btn_frame, text="Сохранить", command=save).pack(side="right", padx=4)
    tk.Button(btn_frame, text="Закрыть", command=popup.destroy).pack(side="right")

    # порядок упаковки важен: сначала нижние элементы (кнопки, над ними статус), потом список
    btn_frame.pack(side="bottom", fill="x", padx=6, pady=(0, 6))
    status_lbl.pack(side="bottom", pady=(0, 4))
    canvas.pack(side="left", fill="both", expand=True, padx=(6, 0), pady=6)
    scrollbar.pack(side="right", fill="y", pady=6)
