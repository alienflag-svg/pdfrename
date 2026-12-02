import os
import re
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, scrolledtext

try:
    import pymupdf as fitz  # PyMuPDF
except ImportError:
    raise SystemExit("Установите зависимость: pip install pymupdf")


def extract_text(pdf_path):
    """Извлекает весь текст из PDF. Возвращает строку или None, если текстового слоя нет."""
    try:
        doc = fitz.open(pdf_path)
    except Exception:
        return None
    parts = []
    for page in doc:
        parts.append(page.get_text("text"))
    doc.close()
    text = "\n".join(parts)
    return text if text.strip() else None


def safe_filename(name):
    """Убирает недопустимые для Windows символы из имени файла."""
    return re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", name).strip().rstrip(".")


def process_folder(folder, search_pattern, name_template, log):
    try:
        regex = re.compile(search_pattern)
    except re.error as e:
        log(f"Ошибка в шаблоне поиска: {e}\n")
        return

    files = [f for f in os.listdir(folder) if f.lower().endswith(".pdf")]
    if not files:
        log("В папке нет PDF-файлов.\n")
        return

    log(f"Найдено PDF: {len(files)}\n{'=' * 60}\n")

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

        # Подстановка групп захвата и исходного имени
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

        dst = os.path.join(folder, new_base + ext)
        if os.path.abspath(dst) == os.path.abspath(src):
            log(f"[БЕЗ ИЗМЕНЕНИЙ] {filename}\n")
            continue
        if os.path.exists(dst):
            log(f"[ПРОПУСК] {filename} — файл '{new_base + ext}' уже существует\n")
            continue

        try:
            os.rename(src, dst)
            log(f"[OK] {filename} -> {new_base + ext}  (совпадение: '{match.group(0)}')\n")
        except OSError as e:
            log(f"[ОШИБКА] {filename}: {e}\n")

    log(f"{'=' * 60}\nГотово.\n")


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("PDF Renamer (по шаблону)")
        self.geometry("760x560")
        self.resizable(True, True)

        pad = {"padx": 6, "pady": 4}

        # Папка
        tk.Label(self, text="Папка с PDF:").grid(row=0, column=0, sticky="w", **pad)
        self.folder_var = tk.StringVar()
        tk.Entry(self, textvariable=self.folder_var, width=70).grid(row=0, column=1, sticky="we", **pad)
        tk.Button(self, text="Обзор…", command=self.choose_folder).grid(row=0, column=2, **pad)

        # Шаблон поиска
        tk.Label(self, text="Шаблон поиска (regex):").grid(row=1, column=0, sticky="w", **pad)
        self.search_var = tk.StringVar(value=r"Счет\s*№\s*(\d+)")
        tk.Entry(self, textvariable=self.search_var, width=70).grid(row=1, column=1, sticky="we", **pad)

        # Шаблон имени
        tk.Label(self, text="Шаблон имени:").grid(row=2, column=0, sticky="w", **pad)
        self.name_var = tk.StringVar(value="Счет_{0}")
        tk.Entry(self, textvariable=self.name_var, width=70).grid(row=2, column=1, sticky="we", **pad)

        tk.Label(
            self,
            text="Подсказка: {0},{1}… — группы захвата regex; {name} — исходное имя файла. Пример: Счет_{0}_{name}",
            fg="gray",
        ).grid(row=3, column=0, columnspan=3, sticky="w", **pad)

        # Кнопка запуска
        self.run_btn = tk.Button(self, text="Запуск", command=self.start, height=2)
        self.run_btn.grid(row=4, column=0, columnspan=3, sticky="we", **pad)

        # Лог
        self.log_widget = scrolledtext.ScrolledText(self, height=22, state="disabled")
        self.log_widget.grid(row=5, column=0, columnspan=3, sticky="nsew", **pad)

        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(5, weight=1)

    def choose_folder(self):
        folder = filedialog.askdirectory()
        if folder:
            self.folder_var.set(folder)

    def log(self, msg):
        self.log_widget.configure(state="normal")
        self.log_widget.insert("end", msg)
        self.log_widget.see("end")
        self.log_widget.configure(state="disabled")

    def start(self):
        folder = self.folder_var.get().strip()
        search = self.search_var.get()
        name_tpl = self.name_var.get().strip()

        if not folder or not os.path.isdir(folder):
            messagebox.showerror("Ошибка", "Выберите существующую папку.")
            return
        if not search or not name_tpl:
            messagebox.showerror("Ошибка", "Заполните шаблоны поиска и имени.")
            return

        self.run_btn.configure(state="disabled")
        self.log_widget.configure(state="normal")
        self.log_widget.delete("1.0", "end")
        self.log_widget.configure(state="disabled")

        def worker():
            try:
                process_folder(folder, search, name_tpl, self.log)
            finally:
                self.run_btn.configure(state="normal")

        threading.Thread(target=worker, daemon=True).start()


if __name__ == "__main__":
    App().mainloop()