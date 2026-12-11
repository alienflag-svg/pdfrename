import os
import re
import sys
import shutil
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, scrolledtext
import pymupdf as fitz  # PyMuPDF

try:
    import pytesseract
    from pdf2image import convert_from_path
    pytesseract.pytesseract.tesseract_cmd = r"D:\Program Files\Tesseract-OCR\tesseract.exe"
    POPPLER_PATH = r"D:\poppler\Library\bin"
    OCR_AVAILABLE = True
except Exception:
    OCR_AVAILABLE = False
    
try:
    from openai import OpenAI
    OPENAI_AVAILABLE = True
except ImportError:
    OPENAI_AVAILABLE = False



def load_ai_config(path, log):
    """Читает prompts.txt. Возвращает dict или None при ошибке."""
    cfg = {}
    try:
        with open(path, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                key, _, val = line.partition("=")
                cfg[key.strip()] = val.strip()
    except OSError as e:
        log(f"[AI] Couldn't read prompts.txt: {e}\n")
        return None

    required = ("server", "api_key", "model", "prompt")
    missing = [k for k in required if not cfg.get(k)]
    if missing:
        log(f"[AI] In prompts.txt fields missing: {', '.join(missing)}\n")
        return None
    return cfg


def ai_generate_name(text, cfg, log):
    """Отправляет текст в модель, возвращает имя файла (без расширения) или None."""
    if not OPENAI_AVAILABLE:
        log("[AI] Lib openai not installed (pip install openai)\n")
        return None

    try:
        client = OpenAI(base_url=cfg["server"], api_key=cfg["api_key"])
        response = client.chat.completions.create(
            model=cfg["model"],
            messages=[
                {"role": "system", "content": cfg["prompt"]},
                {"role": "user", "content": text[:12000]},  # ограничение на длину
            ],
            temperature=0.2,
        )
        raw = response.choices[0].message.content or ""
        name = raw.strip().strip('"').strip("'").strip()
        # Убираем возможное расширение, если модель его добавила
        if name.lower().endswith(".pdf"):
            name = name[:-4]
        return name if name else None
    except Exception as e:
        log(f"[ИИ] Ошибка запроса: {e}\n")
        return None





def open_debug_log():
    """Открывает log.txt рядом со скриптом/exe на перезапись. Возвращает файл или None."""
    path = os.path.join(script_dir(), "log.txt")
    try:
        return open(path, "w", encoding="utf-8")
    except OSError:
        return None


def script_dir():
    """Каталог скрипта (или exe при сборке Nuitka)."""
    if getattr(sys, "frozen", False):
        return os.path.dirname(sys.executable)
    return os.path.dirname(os.path.abspath(__file__))


def extract_text(pdf_path, stop_event=None):
    """Текстовый слой; если пусто — OCR через Tesseract."""
    def stopped():
        return stop_event is not None and stop_event.is_set()
    
    try:
        doc = fitz.open(pdf_path)
        parts = [page.get_text("text") for page in doc]
        doc.close()
        text = "\n".join(parts)
        if text.strip():
            return text
    except Exception:
        pass

    if not OCR_AVAILABLE  or stopped():
        return None

    try:
        pages = convert_from_path(
            pdf_path, dpi=300,
            poppler_path=POPPLER_PATH if POPPLER_PATH else None,
        )
    except Exception:
        return None

    ocr_parts = []
    for img in pages:
        if stopped():
            return None  # прерываем OCR
        try:
            ocr_parts.append(pytesseract.image_to_string(img, lang="rus+eng"))
        except pytesseract.TesseractNotFoundError:
            return None
        except Exception:
            ocr_parts.append("")
    text = "\n".join(ocr_parts)
    return text if text.strip() else None


def safe_filename(name):
    return re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", name).strip().rstrip(".")


def unique_path(dst):
    if not os.path.exists(dst):
        return dst
    base, ext = os.path.splitext(dst)
    i = 1
    while os.path.exists(f"{base}_{i}{ext}"):
        i += 1
    return f"{base}_{i}{ext}"


def load_rules(path, log):
    """Загружает правила. Возвращает список (regex, name_template, subfolder)."""
    rules = []
    try:
        with open(path, "r", encoding="utf-8") as f:
            lines = f.readlines()
    except OSError as e:
        log(f"[ERROR] Couldn't read rule file: {e}\n")
        return None

    for lineno, raw in enumerate(lines, 1):
        line = raw.rstrip("\n").rstrip("\r")
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        parts = line.split("\t")
        if len(parts) < 2:
            log(f"[RULES] Line {lineno}: not enough fields (2–3 needed, TAB-separated), skipped\n")
            continue
        pattern = parts[0]
        name_tpl = parts[1]
        subfolder = parts[2].strip() if len(parts) >= 3 else ""
        try:
            regex = re.compile(pattern)
        except re.error as e:
            log(f"[RULES] Line {lineno}: regex error: {e}, skipped\n")
            continue
        rules.append((regex, name_tpl, subfolder))

    if not rules:
        log("[RULES] No valid rule loaded.\n")
        return None
    return rules


def process_folder(folder, search_pattern, name_template,
                   do_rename, do_move, dest_folder, log,
                   use_rules=False, rules_path=None,stop_event=None,debug_log=None, use_ai=False, ai_cfg=None):
    
    def stopped():
        return stop_event is not None and stop_event.is_set()
    
    # Режим набора правил
    if use_rules:
        rules = load_rules(rules_path, log)
        if rules is None:
            return
        log(f"Rules loaded: {len(rules)}\n")
    else:
        try:
            regex = re.compile(search_pattern)
        except re.error as e:
            log(f"Error in search pattern: {e}\n")
            return
        rules = [(regex, name_template, "")]

    files = [f for f in os.listdir(folder) if f.lower().endswith(".pdf")]

    if not files:
        log("No PDF files in folder.\n")
        return

    log(f"Found PDF files: {len(files)}\n"
        f"Actions: Rename={do_rename}, Move={do_move}"
        + (f" -> {dest_folder}" if do_move else "") + "\n"
        + "=" * 60 + "\n")

    for filename in files:
        if stopped():
            log("\n[STOPPED] Stop at user's request.\n")
            return
        
        src = os.path.join(folder, filename)
        base, ext = os.path.splitext(filename)

        text = extract_text(src)

        # --- отладочный лог ---
        if debug_log is not None:
            try:
                debug_log.write(f"{filename}:\n")
                debug_log.write(text if text else "[no text received]")
                debug_log.write("\n\n")
                debug_log.flush()
            except Exception:
                pass
        # ----------------------
        
        if stopped():
            log("\n[STOPPED] Stop at user's request.\n")
            return
        
        if text is None:
            log(f"[SKIP] {filename} — no text received (no text layer and no OCR available)\n")
            continue

        # === Ветка ИИ ===
        if use_ai:
            ai_name = ai_generate_name(text, ai_cfg, log)
            if not ai_name:
                log(f"[ПРОПУСК] {filename} — AI didn't return any name\n")
                continue
            new_name = safe_filename(ai_name) + ext
        else:
        # Ищем первое подходящее правило (в обычном режиме — единственное)
            matched = None
            for regex, name_tpl, subfolder in rules:
                m = regex.search(text)
                if m:
                    matched = (m, name_tpl, subfolder)
                    break
            if not matched:
                log(f"[SKIP] {filename} — no rule matches\n")
                continue
            match, name_tpl, subfolder = matched
            # Имя
            if do_rename:
                groups = match.groups()
                try:
                    new_base = name_tpl.format(*groups, name=base)
                except (IndexError, KeyError) as e:
                    log(f"[SKIP] {filename} — wrong rename pattern: {e}\n")
                    continue
                new_base = safe_filename(new_base)
                if not new_base:
                    log(f"[SKIP] {filename} — result file name is empty\n")
                    continue
                new_name = new_base + ext
            else:
                new_name = filename
        
        # Перед изменением файловой системы — ещё одна проверка
        if stopped():
            log("\n[STOPPED] Stop at user's request.\n")
            return
        
        # Переносим и или переименовываем
        if do_move:
            sub = "" if subfolder in ("", "@") else subfolder
            target_dir = os.path.join(dest_folder, sub) if sub else dest_folder
            try:
                os.makedirs(target_dir, exist_ok=True)
            except OSError as e:
                log(f"[ERROR] {filename}: couldn't make folder {target_dir}: {e}\n")
                continue
            dst = os.path.join(target_dir, new_name)
            if os.path.abspath(dst) == os.path.abspath(src):
                log(f"[NO CHANGE] {filename}  (match: '{match.group(0)}')\n")
                continue
            if os.path.exists(dst):
                dst = unique_path(dst)
            try:
                shutil.move(src, dst)
                log(f"[OK] {filename} -> {os.path.relpath(dst, dest_folder)}  "
                    f"(match: '{match.group(0)}')\n")
            except OSError as e:
                log(f"[ERROR] {filename}: {e}\n")
        else:
            dst = os.path.join(folder, new_name)
            if os.path.abspath(dst) == os.path.abspath(src):
                log(f"[NO CHANGE] {filename}  (match: '{match.group(0)}')\n")
                continue
            if os.path.exists(dst):
                log(f"[SKIP] {filename} — file '{new_name}' already existed\n")
                continue
            try:
                os.rename(src, dst)
                log(f"[OK] {filename} -> {new_name}  (match: '{match.group(0)}')\n")
            except OSError as e:
                log(f"[ERROR] {filename}: {e}\n")

    log("=" * 60 + "\nDone.\n")


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("AS PDF Arranger")
        self.geometry("800x680")
        self.resizable(True, True)

        pad = {"padx": 6, "pady": 4}

        # Папка-источник
        tk.Label(self, text="Folder with PDFs:").grid(row=0, column=0, sticky="w", **pad)
        self.folder_var = tk.StringVar()
        tk.Entry(self, textvariable=self.folder_var, width=70).grid(
            row=0, column=1, sticky="we", **pad)
        tk.Button(self, text="View…", command=self.choose_folder).grid(
            row=0, column=2, **pad)

        # Шаблон поиска
        tk.Label(self, text="Search pattern (regex):").grid(row=1, column=0, sticky="w", **pad)
        self.search_var = tk.StringVar(value=r"Account\s*\S*\s+(\d+)")
        self.search_entry = tk.Entry(self, textvariable=self.search_var, width=70)
        self.search_entry.grid(row=1, column=1, sticky="we", **pad)

        # Шаблон имени
        tk.Label(self, text="Rename pattern:").grid(row=2, column=0, sticky="w", **pad)
        self.name_var = tk.StringVar(value="Account_{0}")
        self.name_entry = tk.Entry(self, textvariable=self.name_var, width=70)
        self.name_entry.grid(row=2, column=1, sticky="we", **pad)

        tk.Label(
            self,
            text="Help: {0},{1}… — regex groups; {name} — original file name.",
            fg="gray",
        ).grid(row=3, column=0, columnspan=3, sticky="w", **pad)

        # Отладочный чекбокс
        self.debug_var = tk.BooleanVar(value=False)
        tk.Checkbutton(self, text="OCR log (log.txt at the script folder)",
               variable=self.debug_var).grid(row=4, column=0, columnspan=3, sticky="w", **pad)

        # Анализ через ИИ
        ai_frame = tk.LabelFrame(self, text="AI analisys", padx=6, pady=6)
        ai_frame.grid(row=5, column=0, columnspan=3, sticky="we", **pad)

        self.use_ai_var = tk.BooleanVar(value=False)
        tk.Checkbutton(ai_frame, text="Use AI for finding out file name",
                    variable=self.use_ai_var,
                    command=self._toggle_ai).grid(row=0, column=0, sticky="w", padx=4)

        tk.Label(ai_frame, text="AI settings file (prompts.txt):").grid(row=1, column=0, sticky="w", padx=4, pady=(6, 0))
        self.ai_var = tk.StringVar(value=os.path.join(script_dir(), "prompts.txt"))
        self.ai_entry = tk.Entry(ai_frame, textvariable=self.ai_var, width=60, state="disabled")
        self.ai_entry.grid(row=1, column=1, sticky="we", padx=4, pady=(6, 0))
        self.ai_btn = tk.Button(ai_frame, text="View...", state="disabled",
                                command=self.choose_ai_file)
        self.ai_btn.grid(row=1, column=2, padx=4, pady=(6, 0))
        ai_frame.grid_columnconfigure(1, weight=1)

        # Набор правил
        rules_frame = tk.LabelFrame(self, text="Rule set", padx=6, pady=6)
        rules_frame.grid(row=6, column=0, columnspan=3, sticky="we", **pad)

        self.use_rules_var = tk.BooleanVar(value=False)
        tk.Checkbutton(rules_frame, text="Use rule set",
                       variable=self.use_rules_var,
                       command=self._toggle_rules).grid(row=0, column=0, sticky="w", padx=4)

        tk.Label(rules_frame, text="File with rules:").grid(row=1, column=0, sticky="w", padx=4, pady=(6, 0))
        self.rules_var = tk.StringVar(value=os.path.join(script_dir(), "matches.txt"))
        self.rules_entry = tk.Entry(rules_frame, textvariable=self.rules_var, width=60, state="disabled")
        self.rules_entry.grid(row=1, column=1, sticky="we", padx=4, pady=(6, 0))
        self.rules_btn = tk.Button(rules_frame, text="View…", state="disabled",
                                   command=self.choose_rules)
        self.rules_btn.grid(row=1, column=2, padx=4, pady=(6, 0))
        rules_frame.grid_columnconfigure(1, weight=1)



        # Действия
        actions = tk.LabelFrame(self, text="Actions", padx=6, pady=6)
        actions.grid(row=7, column=0, columnspan=3, sticky="we", **pad)

        self.rename_var = tk.BooleanVar(value=True)
        tk.Checkbutton(actions, text="Rename",
                       variable=self.rename_var).grid(row=0, column=0, sticky="w", padx=4)

        self.move_var = tk.BooleanVar(value=False)
        tk.Checkbutton(actions, text="Move to destination folder",
                       variable=self.move_var,
                       command=self._toggle_dest).grid(row=0, column=1, sticky="w", padx=4)

        tk.Label(actions, text="Destination folder:").grid(row=1, column=0, sticky="w", padx=4, pady=(6, 0))
        self.dest_var = tk.StringVar()
        self.dest_entry = tk.Entry(actions, textvariable=self.dest_var, width=60, state="disabled")
        self.dest_entry.grid(row=1, column=1, sticky="we", padx=4, pady=(6, 0))
        self.dest_btn = tk.Button(actions, text="View...", state="disabled",
                                  command=self.choose_dest)
        self.dest_btn.grid(row=1, column=2, padx=4, pady=(6, 0))
        actions.grid_columnconfigure(1, weight=1)

        #кнопка прерывания:
        self.stop_event = threading.Event()

        # Контейнер для кнопок
        btn_frame = tk.Frame(self)
        btn_frame.grid(row=8, column=0, columnspan=3, sticky="we", **pad)

        self.run_btn = tk.Button(btn_frame, text="Start", command=self.start, height=2)
        self.run_btn.pack(side="left", fill="x", expand=True, padx=(0, 4))

        self.stop_btn = tk.Button(btn_frame, text="Stop", command=self.stop, height=2, state="disabled")
        self.stop_btn.pack(side="left", fill="x", expand=True, padx=(4, 0))

        # Кнопка запуска
        # self.run_btn = tk.Button(self, text="Запуск", command=self.start, height=2)
        # self.run_btn.grid(row=6, column=0, columnspan=3, sticky="we", **pad)

        # Лог
        self.log_widget = scrolledtext.ScrolledText(self, height=16, state="disabled")
        self.log_widget.grid(row=9, column=0, columnspan=3, sticky="nsew", **pad)

        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(10, weight=1)

    def _toggle_rules(self):
        use = self.use_rules_var.get()
        # Активируем поле файла правил
        state_rules = "normal" if use else "disabled"
        self.rules_entry.configure(state=state_rules)
        self.rules_btn.configure(state=state_rules)
        # Блокируем ручные шаблоны, если используется набор правил
        state_manual = "disabled" if (use or self.use_ai_var.get()) else "normal"
        self.search_entry.configure(state=state_manual)
        self.name_entry.configure(state=state_manual)

    def _toggle_dest(self):
        state = "normal" if self.move_var.get() else "disabled"
        self.dest_entry.configure(state=state)
        self.dest_btn.configure(state=state)

    def _toggle_ai(self):
        use = self.use_ai_var.get()
        state = "normal" if use else "disabled"
        self.ai_entry.configure(state=state)
        self.ai_btn.configure(state=state)
        # При включении ИИ можно визуально блокировать ручные шаблоны и правила
        if use:
            self.search_entry.configure(state="disabled")
            self.name_entry.configure(state="disabled")
            # и чекбокс набора правил, если хотите — опционально
        else:
            # вернуть в зависимости от use_rules
            self._toggle_rules()  # если такой метод есть

    def choose_folder(self):
        folder = filedialog.askdirectory(title="Source PDF files folder")
        if folder:
            self.folder_var.set(folder)

    def choose_dest(self):
        folder = filedialog.askdirectory(title="Destination folder")
        if folder:
            self.dest_var.set(folder)

    def choose_rules(self):
        path = filedialog.askopenfilename(
            title="File with rules",
            filetypes=[("Text files", "*.txt"), ("All files", "*.*")],
        )
        if path:
            self.rules_var.set(path)

    def choose_ai_file(self):
        path = filedialog.askopenfilename(
            title="Файл prompts.txt",
            filetypes=[("Текстовые файлы", "*.txt"), ("Все файлы", "*.*")],
        )
        if path:
            self.ai_var.set(path)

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
        use_rules = self.use_rules_var.get()
        rules_path = self.rules_var.get().strip()
        use_ai = self.use_ai_var.get()
        ai_path = self.ai_var.get().strip()

        # Если используется ИИ
        if use_ai:
            if not ai_path or not os.path.isfile(ai_path):
                messagebox.showerror("Error", "Choose existing prompts.txt.")
                return
            ai_cfg = load_ai_config(ai_path, self.log)
            if ai_cfg is None:
                return
        else:
            ai_cfg = None

        if not folder or not os.path.isdir(folder):
            messagebox.showerror("Error", "Source PDF folder must exist.")
            return
        if not do_rename and not do_move:
            messagebox.showerror("Error", "Choose at least one action.")
            return

        if use_rules:
            if not rules_path or not os.path.isfile(rules_path):
                messagebox.showerror("Error", "Choose existing file with rules.")
                return
        else:
            if not search:
                messagebox.showerror("Error", "Fill in correct search pattern.")
                return
            if do_rename and not name_tpl:
                messagebox.showerror("Error", "Fill in correct rename pattern.")
                return

        if do_move:
            if not dest or not os.path.isdir(dest):
                messagebox.showerror("Error", "Choose existing destination folder.")
                return
            if os.path.abspath(dest) == os.path.abspath(folder):
                messagebox.showerror("Error", "Destination folder is the same as source folder.")
                return

        self.stop_event.clear()
        self.run_btn.configure(state="disabled")
        self.stop_btn.configure(state="normal")
        self.log_widget.configure(state="normal")
        self.log_widget.delete("1.0", "end")
        self.log_widget.configure(state="disabled")

        debug_log = open_debug_log() if self.debug_var.get() else None

        def worker():
            try:
                process_folder(folder, search, name_tpl,
                           do_rename, do_move, dest, self.log,
                           use_rules=use_rules, rules_path=rules_path,
                           stop_event=self.stop_event, debug_log=debug_log, 
                           use_ai=use_ai, ai_cfg=ai_cfg)
            finally:
                # закрываем лог
                if debug_log is not None:
                    try:
                        debug_log.close()
                    except Exception:
                        pass
                # Возвращаем кнопки в исходное состояние из главного потока
                self.after(0, self._reset_buttons)

        threading.Thread(target=worker, daemon=True).start()

    def _reset_buttons(self):
        self.run_btn.configure(state="normal")
        self.stop_btn.configure(state="disabled")
        self.stop_event.clear()

    def stop(self):
        self.stop_event.set()
        self.stop_btn.configure(state="disabled")
        self.log("\n[ЗАПРОС] Stopping… wait until current operation stops.\n")






if __name__ == "__main__":
    App().mainloop()