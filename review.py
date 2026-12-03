"""Ручной разбор скринов из папки 'на проверку' (те, что OCR не смог распознать
автоматически). Показывает превью по одному, кнопки — категории для переноса."""
import tkinter as tk
from pathlib import Path
from tkinter import messagebox

from PIL import Image, ImageTk

CATEGORIES = [
    "ПМП", "ПМП отмена", "ПМП с интерном", "ПМП таблетка", "ПМП вакцина",
    "Таблетки город", "Таблетки Сэнди", "Таблетки Палето",
    "Вакцина город", "Вакцина Сэндик", "Вакцина Палето",
    "Справка город", "Справка Сэндик", "Справка Палето",
    "Дежурство город", "Дежурство пригород", "Дежурство ПМП",
    "МП", "Мероприятия",
]

IMAGE_EXT = (".png", ".jpg", ".jpeg")


def open_review_popup(parent, unsorted_dir: Path, review_folder_name: str, on_action=None):
    review_dir = unsorted_dir / review_folder_name
    trash_dir = review_dir / "_корзина"

    files = []
    if review_dir.exists():
        files = sorted(
            p for p in review_dir.iterdir()
            if p.is_file() and p.suffix.lower() in IMAGE_EXT
        )

    if not files:
        messagebox.showinfo("Проверка скриншотов", "Папка 'на проверку' пуста — разбирать нечего.")
        return

    popup = tk.Toplevel(parent)
    popup.title("Проверка скриншотов")
    popup.geometry("640x640")

    state = {"index": 0, "files": files, "raw_img": None, "resize_job": None}
    photo_ref = {"img": None}  # держим ссылку на PhotoImage, иначе Tk соберёт мусор и картинка пропадёт

    img_label = tk.Label(popup, bg="#202020")
    img_label.pack(pady=6, padx=6, fill="both", expand=True)

    info_var = tk.StringVar()
    tk.Label(popup, textvariable=info_var, font=("Segoe UI", 9)).pack()

    def render_image():
        img = state["raw_img"]
        if img is None:
            return
        # подгоняем превью под текущий размер окна (а не фиксированный), чтобы при
        # разворачивании окна на весь экран скриншот тоже увеличивался
        w = max(img_label.winfo_width(), 100)
        h = max(img_label.winfo_height(), 100)
        fitted = img.copy()
        fitted.thumbnail((w, h))
        photo = ImageTk.PhotoImage(fitted)
        photo_ref["img"] = photo
        img_label.config(image=photo, text="")

    def on_label_resize(event):
        if state["resize_job"]:
            popup.after_cancel(state["resize_job"])
        state["resize_job"] = popup.after(150, render_image)

    img_label.bind("<Configure>", on_label_resize)

    def load_current():
        idx = state["index"]
        if idx >= len(state["files"]):
            info_var.set("Готово — больше нечего разбирать")
            img_label.config(image="", text="Всё разобрано ✅", fg="white", font=("Segoe UI", 14))
            photo_ref["img"] = None
            state["raw_img"] = None
            return
        path = state["files"][idx]
        try:
            state["raw_img"] = Image.open(path)
            render_image()
        except Exception as e:
            img_label.config(image="", text=f"Не удалось открыть:\n{e}", fg="white")
            photo_ref["img"] = None
            state["raw_img"] = None
        info_var.set(f"{idx + 1} из {len(state['files'])}: {path.name}")

    def current_path():
        idx = state["index"]
        if idx >= len(state["files"]):
            return None
        return state["files"][idx]

    def move_to(category):
        path = current_path()
        if path is None:
            return
        target_dir = unsorted_dir / category
        target_dir.mkdir(parents=True, exist_ok=True)
        try:
            path.rename(target_dir / path.name)
        except Exception as e:
            messagebox.showerror("Ошибка", f"Не удалось перенести файл:\n{e}")
            return
        if on_action:
            on_action(f"Проверка скринов: в «{category}»", path.name)
        state["index"] += 1
        load_current()

    def skip():
        state["index"] += 1
        load_current()

    def to_trash():
        path = current_path()
        if path is None:
            return
        trash_dir.mkdir(parents=True, exist_ok=True)
        try:
            path.rename(trash_dir / path.name)
        except Exception as e:
            messagebox.showerror("Ошибка", f"Не удалось убрать файл:\n{e}")
            return
        if on_action:
            on_action("Проверка скринов: в корзину", path.name)
        state["index"] += 1
        load_current()

    btn_frame = tk.Frame(popup)
    btn_frame.pack(fill="x", padx=6, pady=6)
    cols = 4
    for i, cat in enumerate(CATEGORIES):
        tk.Button(btn_frame, text=cat, width=16, command=lambda c=cat: move_to(c)).grid(
            row=i // cols, column=i % cols, padx=2, pady=2
        )

    bottom = tk.Frame(popup)
    bottom.pack(fill="x", padx=6, pady=(0, 6))
    tk.Button(bottom, text="Пропустить", command=skip).pack(side="left", padx=4)
    tk.Button(bottom, text="Не нужен (в корзину)", command=to_trash, fg="#a00000").pack(side="left", padx=4)
    tk.Button(bottom, text="Закрыть", command=popup.destroy).pack(side="right")

    load_current()
