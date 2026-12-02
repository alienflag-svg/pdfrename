import os
import re
import shutil
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, scrolledtext

import pytesseract
from pdf2image import convert_from_path

# Если Tesseract не в PATH — укажите явно:
#pytesseract.pytesseract.tesseract_cmd = r"C:\Program Files\Tesseract-OCR\tesseract.exe"

# Если Poppler не в PATH — укажите путь к его bin:
#POPPLER_PATH = r"C:\poppler\Library\bin"  # замените на ваш путь

import pymupdf as fitz  # PyMuPDF; старый import fitz вызывает FutureWarning


# def extract_text(pdf_path):
#     """Извлекает весь текст из PDF. Возвращает строку или None, если текстового слоя нет."""
#     try:
#         doc = fitz.open(pdf_path)
#     except Exception:
#         return None
#     try:
#         parts = [page.get_text("text") for page in doc]
#     finally:
#         doc.close()
#     text = "\n".join(parts)
#     return text if text.strip() else None

def extract_text(pdf_path):
    """Пытается извлечь текстовый слой; если его нет — делает OCR через Tesseract."""
    # 1) Пробуем текстовый слой
    try:
        doc = fitz.open(pdf_path)
        parts = [page.get_text("text") for page in doc]
        doc.close()
        text = "\n".join(parts)
        if text.strip():
            return text
    except Exception:
        pass

    # 2) Текстового слоя нет — рендерим страницы и распознаём
    try:
        pages = convert_from_path(
            pdf_path,
            dpi=300,
            poppler_path=POPPLER_PATH if POPPLER_PATH else None,
        )
    except Exception:
        return None

    ocr_parts = []
    for img in pages:
        try:
            page_text = pytesseract.image_to_string(img, lang="rus+eng")
        except pytesseract.TesseractNotFoundError:
            return None
        except Exception:
            page_text = ""
        ocr_parts.append(page_text)

    text = "\n".join(ocr_parts)
    return text if text.strip() else None


def safe_filename(name):
    """Убирает недопустимые для Windows символы из имени файла."""
    return re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", name).strip().rstrip(".")


def unique_path(dst):
    """Если файл существует — добавляет суффикс _1, _2, ..."""
    if not os.path.exists(dst):
        return dst
    base, ext = os.path.splitext(dst)
    i = 1
    while os.path.exists(f"{base}_{i}{ext}"):
        i += 1
    return f"{base}_{i}{ext}"


def process_folder(folder, search_pattern, name_template,
                   do_rename, do_move, dest_folder, log):
    try:
        regex = re.compile(search_pattern)
    except re.error as e:
        log(f"Ошибка в шаблоне поиска: {e}\n")
        return

    files = [f for f in os.listdir(folder) if f.lower().endswith(".pdf")]
    if not files:
        log("В папке нет PDF-файлов.\n")
        return

    log(f"Найдено PDF: {len(files)}\n"
        f"Действия: переименовать={do_rename}, перенести={do_move}"
        + (f" -> {dest_folder}" if do_move else "") + "\n"
        + "=" * 60 + "\n")

    for filename in files:
        src = os.path.join(folder, filename)
        base, ext = os.path.splitext(filename)

        text = extract_text(src)
        if text is None:
            log(f"[ПРОПУСК] {filename} — нет текстового слоя\n")
            continue

        match = regex.search(text)
        if not match:
            log(f"[ПРОПУСК] {filename} — шаблон не найден\n")
            continue

        # Итоговое имя (если переименование выключено — оставляем исходное)
        if do_rename:
            groups = match.groups()
            try:
                new_base = name_template.format(*groups, name=base)
            except (IndexError, KeyError) as e:
                log(f"[ПРОПУСК] {filename} — ошибка в шаблоне имени: {e}\n")
                continue
            new_base = safe_filename(new_base)
            if not new_base:
                log(f"[ПРОПУСК] {filename} — пустое имя после подстановки\n")
                continue
            new_name = new_base + ext
        else:
            new_name = filename

        # Если переноса нет — работаем в исходной папке
        if not do_move:
            dst = os.path.join(folder, new_name)
            if os.path.abspath(dst) == os.path.abspath(src):
                log(f"[БЕЗ ИЗМЕНЕНИЙ] {filename}  (совпадение: '{match.group(0)}')\n")
                continue
            if os.path.exists(dst):
                log(f"[ПРОПУСК] {filename} — файл '{new_name}' уже существует\n")
                continue
            try:
                os.rename(src, dst)
                log(f"[OK] {filename} -> {new_name}  (совпадение: '{match.group(0)}')\n")
            except OSError as e:
                log(f"[ОШИБКА] {filename}: {e}\n")
            continue

        # Перенос (с переименованием или без)
        dst = os.path.join(dest_folder, new_name)
        if os.path.abspath(dst) == os.path.abspath(src):
            log(f"[БЕЗ ИЗМЕНЕНИЙ] {filename}  (совпадение: '{match.group(0)}')\n")
            continue

        # Защита от перезаписи: если файл уже есть — добавляем суффикс
        if os.path.exists(dst):
            dst = unique_path(dst)

        try:
            shutil.move(src, dst)
            log(f"[OK] {filename} -> {os.path.basename(dst)}  "
                f"(перенесён в {dest_folder}; совпадение: '{match.group(0)}')\n")
        except OSError as e:
            log(f"[ОШИБКА] {filename}: {e}\n")

    log("=" * 60 + "\nГотово.\n")


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("PDF Renamer (по шаблону)")
        self.geometry("780x600")
        self.resizable(True, True)

        pad = {"padx": 6, "pady": 4}

        # Папка-источник
        tk.Label(self, text="Папка с PDF:").grid(row=0, column=0, sticky="w", **pad)
        self.folder_var = tk.StringVar()
        tk.Entry(self, textvariable=self.folder_var, width=70).grid(
            row=0, column=1, sticky="we", **pad)
        tk.Button(self, text="Обзор…", command=self.choose_folder).grid(
            row=0, column=2, **pad)

        # Шаблон поиска
        tk.Label(self, text="Шаблон поиска (regex):").grid(row=1, column=0, sticky="w", **pad)
        self.search_var = tk.StringVar(value=r"лс/ч\s+001234(\d{3})")
        tk.Entry(self, textvariable=self.search_var, width=70).grid(
            row=1, column=1, sticky="we", **pad)

        # Шаблон имени
        tk.Label(self, text="Шаблон имени:").grid(row=2, column=0, sticky="w", **pad)
        self.name_var = tk.StringVar(value="Док_{0}")
        tk.Entry(self, textvariable=self.name_var, width=70).grid(
            row=2, column=1, sticky="we", **pad)

        tk.Label(
            self,
            text="Подсказка: {0},{1}… — группы захвата regex; {name} — исходное имя файла.",
            fg="gray",
        ).grid(row=3, column=0, columnspan=3, sticky="w", **pad)

        # Действия
        actions = tk.LabelFrame(self, text="Действия", padx=6, pady=6)
        actions.grid(row=4, column=0, columnspan=3, sticky="we", **pad)

        self.rename_var = tk.BooleanVar(value=True)
        tk.Checkbutton(actions, text="Переименовать",
                       variable=self.rename_var).grid(row=0, column=0, sticky="w", padx=4)

        self.move_var = tk.BooleanVar(value=False)
        tk.Checkbutton(actions, text="Перенести в папку",
                       variable=self.move_var,
                       command=self._toggle_dest).grid(row=0, column=1, sticky="w", padx=4)

        tk.Label(actions, text="Папка назначения:").grid(row=1, column=0, sticky="w", padx=4, pady=(6, 0))
        self.dest_var = tk.StringVar()
        self.dest_entry = tk.Entry(actions, textvariable=self.dest_var, width=60, state="disabled")
        self.dest_entry.grid(row=1, column=1, sticky="we", padx=4, pady=(6, 0))
        self.dest_btn = tk.Button(actions, text="Обзор…", state="disabled",
                                  command=self.choose_dest)
        self.dest_btn.grid(row=1, column=2, padx=4, pady=(6, 0))
        actions.grid_columnconfigure(1, weight=1)

        # Кнопка запуска
        self.run_btn = tk.Button(self, text="Запуск", command=self.start, height=2)
        self.run_btn.grid(row=5, column=0, columnspan=3, sticky="we", **pad)

        # Лог
        self.log_widget = scrolledtext.ScrolledText(self, height=20, state="disabled")
        self.log_widget.grid(row=6, column=0, columnspan=3, sticky="nsew", **pad)

        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(6, weight=1)

    def _toggle_dest(self):
        state = "normal" if self.move_var.get() else "disabled"
        self.dest_entry.configure(state=state)
        self.dest_btn.configure(state=state)

    def choose_folder(self):
        folder = filedialog.askdirectory()
        if folder:
            self.folder_var.set(folder)

    def choose_dest(self):
        folder = filedialog.askdirectory()
        if folder:
            self.dest_var.set(folder)

    def log(self, msg):
        self.log_widget.configure(state="normal")
        self.log_widget.insert("end", msg)
        self.log_widget.see("end")
        self.log_widget.configure(state="disabled")

    def start(self):
        folder = self.folder_var.get().strip()
        search = self.search_var.get()
        name_tpl = self.name_var.get().strip()
        do_rename = self.rename_var.get()
        do_move = self.move_var.get()
        dest = self.dest_var.get().strip()

        if not folder or not os.path.isdir(folder):
            messagebox.showerror("Ошибка", "Выберите существующую папку с PDF.")
            return
        if not do_rename and not do_move:
            messagebox.showerror("Ошибка", "Выберите хотя бы одно действие.")
            return
        if do_rename and (not search or not name_tpl):
            messagebox.showerror("Ошибка", "Заполните шаблон поиска и шаблон имени.")
            return
        if not search:
            messagebox.showerror("Ошибка", "Заполните шаблон поиска.")
            return
        if do_move:
            if not dest or not os.path.isdir(dest):
                messagebox.showerror("Ошибка", "Выберите существующую папку назначения.")
                return
            if os.path.abspath(dest) == os.path.abspath(folder):
                messagebox.showerror("Ошибка", "Папка назначения совпадает с исходной.")
                return

        self.run_btn.configure(state="disabled")
        self.log_widget.configure(state="normal")
        self.log_widget.delete("1.0", "end")
        self.log_widget.configure(state="disabled")

        def worker():
            try:
                process_folder(folder, search, name_tpl,
                               do_rename, do_move, dest, self.log)
            finally:
                self.run_btn.configure(state="normal")

        threading.Thread(target=worker, daemon=True).start()


if __name__ == "__main__":
    App().mainloop()