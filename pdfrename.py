import os
import re
import sys
import shutil
import threading
import configparser
import tkinter as tk
from tkinter import filedialog, messagebox, scrolledtext

#на выбор два "движка" OCR и извлечения текста
import ocr as ocr
#на выбор два "движка" для коннекта с ai - c openai и простой urllib
#import aiurllib as ai
import aiopenai as ai

DEFAULT_AI_TEMPLATE = '{name} - {ai}'
DEFAULT_PATTERN = r'(\S*)'
DEFAULT_TEMPLATE = '{name} - {0}'


def load_settings(path, log):
    """Читает settings.ini. Возвращает ConfigParser или None."""
    parser = configparser.ConfigParser(interpolation=None)
    try:
        # preserve case ключей (server, api_key — не критично, но удобно)
        parser.optionxform = str
        with open(path, "r", encoding="utf-8") as f:
            parser.read_file(f)
        return parser
    except OSError as e:
        log(f"[НАСТРОЙКИ] Не удалось прочитать {path}: {e}\n")
        return None
    except configparser.Error as e:
        log(f"[НАСТРОЙКИ] Ошибка в {path}: {e}\n")
        return None




def script_dir():
    if getattr(sys, "frozen", False):
        return os.path.dirname(sys.executable)
    return os.path.dirname(os.path.abspath(__file__))


def open_debug_log():
    path = os.path.join(script_dir(), "log.txt")
    try:
        return open(path, "w", encoding="utf-8")
    except OSError as e:
        raise
        return None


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
    rules = []
    try:
        with open(path, "r", encoding="utf-8") as f:
            lines = f.readlines()
    except OSError as e:
        log(f"[ОШИБКА] Не удалось прочитать файл правил: {e}\n")
        return None

    for lineno, raw in enumerate(lines, 1):
        line = raw.rstrip("\n").rstrip("\r")
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        parts = line.split("\t")
        if len(parts) < 2:
            log(f"[ПРАВИЛА] Строка {lineno}: мало полей (нужно 2–3 через TAB), пропущена\n")
            continue
        pattern, name_tpl = parts[0], parts[1]
        subfolder = parts[2].strip() if len(parts) >= 3 else ""
        try:
            regex = re.compile(pattern)
        except re.error as e:
            log(f"[ПРАВИЛА] Строка {lineno}: ошибка regex: {e}, пропущена\n")
            continue
        rules.append((regex, name_tpl, subfolder))

    if not rules:
        log("[ПРАВИЛА] Не загружено ни одного валидного правила.\n")
        return None
    return rules


def process_folder(folder, settings_path, search_pattern, name_template,
                   do_rename, do_move, dest_folder, log,
                   use_rules=False, rules_path=None, stop_event=None,
                   debug_log=None, dry_run=True, 
                   use_ai=False,
                   ):
    
    def stopped():
        return stop_event is not None and stop_event.is_set()

    parser = load_settings(settings_path, log)
    if parser is None:
        return

    # Проверяем --- AI ---
    if use_ai:
        if not parser.has_section("AI"):
            log("[НАСТРОЙКИ] В settings.ini нет секции [AI]\n")
            return
        base_dir = os.path.dirname(os.path.abspath(settings_path))
        ai_cfg = ai.load_config(parser["AI"], base_dir, log)
        if ai_cfg is None:
            return

    # --- OCR ---
    ocr_section = parser["OCR"] if parser.has_section("OCR") else None
    extractor = ocr.OcrExtractor(ocr_section, log=log)
    if not extractor.available:
        log("[OCR] Движок недоступен — файлы без текстового слоя будут пропущены\n")

    # Подготовка правил (только если не ИИ-режим)
    if use_ai:
        rules = []
    elif use_rules:
        rules = load_rules(rules_path, log)
        if rules is None:
            return
        log(f"Правил загружено: {len(rules)}\n")
    else:
        try:
            regex = re.compile(search_pattern)
        except re.error as e:
            log(f"Ошибка в шаблоне поиска: {e}\n")
            return
        rules = [(regex, name_template, "")]

    files = [f for f in os.listdir(folder) if f.lower().endswith(".pdf")]
    if not files:
        log("В папке нет PDF-файлов.\n")
        return

    log(f"Найдено PDF: {len(files)}\n")
    log(f"Действия: переименовать={do_rename}, перенести={do_move}"
        + (f" -> {dest_folder}" if do_move else "")
        + (", режим ИИ" if use_ai else "") + "\n")
    log("=" * 60 + "\n")

    
    try:
        for filename in files:
            if stopped():
                log("\n[ПРЕРВАНО] Остановка по запросу пользователя.\n")
                return

            src = os.path.join(folder, filename)
            base, ext = os.path.splitext(filename)

            # text = ocr.extract_text(src, stop_event=stop_event)
            pages = extractor.extract_text(src, stop_event=stop_event)

            
            full_text = "\n".join(pages) if pages is not None else None

            if debug_log is not None:
                try:
                    debug_log.write(f"{filename}:\n")
                    debug_log.write(full_text if pages is not None else "[текст не получен]")
                    debug_log.write("\n\n")
                    debug_log.flush()
                except Exception as e:
                    log("\n[ДЕБАГ ЛОГ] Ошибка записи в лог: {e}\n")
                    pass

            if stopped():
                log("\n[ПРЕРВАНО] Остановка по запросу пользователя.\n")
                return
            if pages is None:
                log(f"[ПРОПУСК] {filename} — текст не получен\n")
                continue

            subfolder = ""

            if use_ai:
                ai_name = ai.generate_name(full_text, ai_cfg, log)
                if not ai_name:
                    log(f"[ПРОПУСК] {filename} — ИИ не вернул имя\n")
                    continue
                # Шаблон из поля имени: {name} и {ai}
                try:
                    new_base = name_template.format(name=base, ai=ai_name)
                except (IndexError, KeyError, ValueError) as e:
                    log(f"[ПРОПУСК] {filename} — ошибка в шаблоне имени: {e}\n")
                    continue
                new_base = safe_filename(new_base)
                if not new_base:
                    log(f"[ПРОПУСК] {filename} — пустое имя после подстановки\n")
                    continue
                new_name = new_base + ext
            else:
                matched = None
                for regex, name_tpl, sub in rules:
                    m = regex.search(full_text)
                    if m:
                        matched = (m, name_tpl, sub)
                        break
                if not matched:
                    log(f"[ПРОПУСК] {filename} — ни одно правило не совпало\n")
                    continue
                match, name_tpl, subfolder = matched
                if do_rename:
                    groups = match.groups()
                    try:
                        new_base = name_tpl.format(*groups, name=base)
                    except (IndexError, KeyError) as e:
                        log(f"[ПРОПУСК] {filename} — ошибка в шаблоне имени: {e}\n")
                        continue
                    new_base = safe_filename(new_base)
                    if not new_base:
                        log(f"[ПРОПУСК] {filename} — пустое имя\n")
                        continue
                    new_name = new_base + ext
                else:
                    new_name = filename

            if stopped():
                log("\n[ПРЕРВАНО] Остановка по запросу пользователя.\n")
                return

            # === Пробный прогон: только показываем результат ===
            if dry_run:
                if do_move:
                    sub = "" if subfolder in ("", "@") else subfolder
                    target_dir = os.path.join(dest_folder, sub) if sub else dest_folder
                    log(f"[ПРОБА] {filename} -> {os.path.join(target_dir, new_name)}\n")
                else:
                    log(f"[ПРОБА] {filename} -> {new_name}\n")
                continue
            #--------------------------------------------------------------

            if do_move:
                sub = "" if subfolder in ("", "@") else subfolder
                target_dir = os.path.join(dest_folder, sub) if sub else dest_folder
                try:
                    os.makedirs(target_dir, exist_ok=True)
                except OSError as e:
                    log(f"[ОШИБКА] {filename}: не создать папку {target_dir}: {e}\n")
                    continue
                dst = os.path.join(target_dir, new_name)
                if os.path.abspath(dst) == os.path.abspath(src):
                    log(f"[БЕЗ ИЗМЕНЕНИЙ] {filename}\n")
                    continue
                if os.path.exists(dst):
                    dst = unique_path(dst)
                try:
                    shutil.move(src, dst)
                    log(f"[OK] {filename} -> {os.path.relpath(dst, dest_folder)}\n")
                except OSError as e:
                    log(f"[ОШИБКА] {filename}: {e}\n")
            else:
                dst = os.path.join(folder, new_name)
                if os.path.abspath(dst) == os.path.abspath(src):
                    log(f"[БЕЗ ИЗМЕНЕНИЙ] {filename}\n")
                    continue
                if os.path.exists(dst):
                    log(f"[ПРОПУСК] {filename} — файл '{new_name}' уже существует\n")
                    continue
                try:
                    os.rename(src, dst)
                    log(f"[OK] {filename} -> {new_name}\n")
                except OSError as e:
                    log(f"[ОШИБКА] {filename}: {e}\n")

        log("=" * 60 + "\nГотово.\n")
    except Exception as e:
        raise
    finally:
        extractor.close() # Освобождаем движок


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("PDF Renamer")
        self.geometry("820x760")
        self.resizable(True, True)

        pad = {"padx": 6, "pady": 4}
        row = 0

        tk.Label(self, text="Папка с PDF:").grid(row=row, column=0, sticky="w", **pad)
        self.folder_var = tk.StringVar()
        tk.Entry(self, textvariable=self.folder_var, width=70).grid(
            row=row, column=1, sticky="we", **pad)
        tk.Button(self, text="Обзор…", command=self.choose_folder).grid(row=row, column=2, **pad)
        row += 1

        tk.Label(self, text="Шаблон поиска (regex):").grid(row=row, column=0, sticky="w", **pad)
        self.search_var = tk.StringVar(value=DEFAULT_PATTERN)
        self.search_entry = tk.Entry(self, textvariable=self.search_var, width=70)
        self.search_entry.grid(row=row, column=1, sticky="we", **pad)
        row += 1

        tk.Label(self, text="Шаблон имени:").grid(row=row, column=0, sticky="w", **pad)
        self.name_var = tk.StringVar(value=DEFAULT_TEMPLATE)
        self.name_entry = tk.Entry(self, textvariable=self.name_var, width=70)
        self.name_entry.grid(row=row, column=1, sticky="we", **pad)
        self._saved_name_template = None # сохраняем значение при переключении
        row += 1

        tk.Label(self, 
                 text="{0},{1}… — группы regex; {name} — исходное имя; {ai} — имя от ИИ (режим ИИ).",fg="gray",
                 ).grid(row=row, column=0, columnspan=3, sticky="w", **pad)
        row += 1

        # Набор правил
        rules_frame = tk.LabelFrame(self, text="Набор правил", padx=6, pady=6)
        rules_frame.grid(row=row, column=0, columnspan=3, sticky="we", **pad); row += 1
        self.use_rules_var = tk.BooleanVar(value=False)
        tk.Checkbutton(rules_frame, text="Использовать набор правил",
                       variable=self.use_rules_var,
                       command=self._toggle_rules).grid(row=0, column=0, sticky="w", padx=4)

        tk.Label(rules_frame, text="Файл правил:").grid(row=1, column=0, sticky="w", padx=4, pady=(6, 0))
        self.rules_var = tk.StringVar(value=os.path.join(script_dir(), "matches.txt"))
        self.rules_entry = tk.Entry(rules_frame, textvariable=self.rules_var, width=60, state="disabled")
        self.rules_entry.grid(row=1, column=1, sticky="we", padx=4, pady=(6, 0), columnspan=2)
        self.rules_btn = tk.Button(rules_frame, text="Обзор…", state="disabled",
                                   command=self.choose_rules)
        self.rules_btn.grid(row=1, column=3, padx=4, pady=(6, 0),sticky="e")
        
        rules_frame.grid_columnconfigure(2, weight=1)
        # tk.Label(settings, text="Файл настроек (settings.ini):").grid(row=0, column=0, padx=4, sticky="w")
        # self.settings_var = tk.StringVar(value=os.path.join(script_dir(), "settings.ini"))
        # self.settings_entry = tk.Entry(settings, textvariable=self.settings_var, width=60, state="normal")
        # self.settings_entry.grid(row=0, column=1, padx=4, sticky="we", columnspan=2)
        # self.settings_btn = tk.Button(settings, text="Обзор…", state="normal",
        #                             command=self.choose_settings)
        # self.settings_btn.grid(row=0, column=3, padx=4, pady=(6, 0),sticky="e")


        # ИИ
        ai_frame = tk.LabelFrame(self, text="Анализ через ИИ", padx=6, pady=6)
        ai_frame.grid(row=row, column=0, columnspan=3, sticky="we", **pad); row += 1

        self.use_ai_var = tk.BooleanVar(value=False)
        tk.Checkbutton(ai_frame, text="Использовать ИИ для имени файла",
                       variable=self.use_ai_var,
                       command=self._toggle_ai).grid(row=0, column=0, sticky="w", padx=4)
        ai_frame.grid_columnconfigure(1, weight=1)

        # Действия
        actions = tk.LabelFrame(self, text="Действия", padx=6, pady=6)
        actions.grid(row=row, column=0, columnspan=3, sticky="we", **pad); row += 1

        self.rename_var = tk.BooleanVar(value=True)
        tk.Checkbutton(actions, text="Переименовать",
                       variable=self.rename_var).grid(row=0, column=0, sticky="w", padx=4)

        self.move_var = tk.BooleanVar(value=False)
        tk.Checkbutton(actions, text="Перенести в папку",
                       variable=self.move_var,
                       command=self._toggle_dest).grid(row=0, column=1, sticky="w", padx=4)

        tk.Label(actions, text="Папка назначения:").grid(row=1, column=0, sticky="w", padx=4, pady=(6, 0))
        self.dest_var = tk.StringVar()
        self.dest_entry = tk.Entry(actions, textvariable=self.dest_var, width=70, state="disabled")
        self.dest_entry.grid(row=1, column=1, sticky="we", padx=4, pady=(6, 0))
        self.dest_btn = tk.Button(actions, text="Обзор…", state="disabled",
                                  command=self.choose_dest)
        self.dest_btn.grid(row=1, column=2, padx=4, pady=(6, 0))
        actions.grid_columnconfigure(1, weight=1)

        # Настройки:
        settings = tk.LabelFrame(self, text="Настройки", padx=6, pady=6)
        settings.grid(row=row, column=0, columnspan=3, sticky="we", **pad); row += 1

        # Файл настроек:
        tk.Label(settings, text="Файл настроек (settings.ini):").grid(row=0, column=0, padx=4, sticky="w")
        self.settings_var = tk.StringVar(value=os.path.join(script_dir(), "settings.ini"))
        self.settings_entry = tk.Entry(settings, textvariable=self.settings_var, width=60, state="normal")
        self.settings_entry.grid(row=0, column=1, padx=4, sticky="we", columnspan=2)
        self.settings_btn = tk.Button(settings, text="Обзор…", state="normal",
                                    command=self.choose_settings)
        self.settings_btn.grid(row=0, column=3, padx=4, pady=(6, 0),sticky="e")
        tk.Button(settings, text="✎", command=self.open_settings_file, width=2).grid(row=0, column=4, padx=4, pady=(6, 0),sticky="e")

        # Отладочный лог вкл/откл:
        self.debug_var = tk.BooleanVar(value=False)
        tk.Checkbutton(settings, text="Лог результатов OCR (log.txt рядом со скриптом)",
                       variable=self.debug_var).grid(row=1, column=0, columnspan=3, sticky="w", **pad)

        # Пробный прогон
        self.dry_run_var = tk.BooleanVar(value=True)
        tk.Checkbutton(settings, text="Пробный прогон (без переименования и переноса)",
                    variable=self.dry_run_var).grid(row=2, column=0, columnspan=3, sticky="w", **pad)
        settings.grid_columnconfigure(2, weight=4)
        row += 1

        # Кнопки
        btn_frame = tk.Frame(self)
        btn_frame.grid(row=row, column=0, columnspan=3, sticky="we", **pad); row += 1

        self.run_btn = tk.Button(btn_frame, text="Запуск", command=self.start, height=2)
        self.run_btn.pack(side="left", fill="x", expand=True, padx=(0, 4))

        self.stop_btn = tk.Button(btn_frame, text="Прервать", command=self.stop,
                                  height=2, state="disabled")
        self.stop_btn.pack(side="left", fill="x", expand=True, padx=(4, 0))

        self.stop_event = threading.Event()

        self.log_widget = scrolledtext.ScrolledText(self, height=16, state="disabled")
        self.log_widget.grid(row=row, column=0, columnspan=3, sticky="nsew", **pad)

        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(row, weight=1)

    # --- переключатели ---
    def _toggle_rules(self):
        use = self.use_rules_var.get()
        if not self.use_ai_var.get():
            manual = "disabled" if use else "normal"
            self.search_entry.configure(state=manual)
            self.name_entry.configure(state=manual) 
            st = "normal" if use else "disabled"       
            self.rules_entry.configure(state=st)
            self.rules_btn.configure(state=st)

    def _toggle_ai(self):
        use = self.use_ai_var.get()
        if use:
            # Запоминаем текущий шаблон (только если ещё не запоминали)
            if self._saved_name_template is None:
                self._saved_name_template = self.name_var.get()
            self.search_entry.configure(state="disabled")
            # Подставляем {ai} и оставляем поле активным
            self.name_var.set(DEFAULT_AI_TEMPLATE)
            self.name_entry.configure(state="normal")
            self.rules_entry.configure(state="disabled")
            self.rules_btn.configure(state="disabled")
        else:
            # Возвращаем прежний шаблон
            if self._saved_name_template is not None:
                self.name_var.set(self._saved_name_template)
                self._saved_name_template = None
            if self.use_rules_var.get():
                self.rules_entry.configure(state="normal")
                self.rules_btn.configure(state="normal")
            manual = "disabled" if self.use_rules_var.get() else "normal"
            self.search_entry.configure(state=manual)
            self.name_entry.configure(state=manual)

    def _toggle_dest(self):
        st = "normal" if self.move_var.get() else "disabled"
        self.dest_entry.configure(state=st)
        self.dest_btn.configure(state=st)

    # --- выбор файлов ---
    def choose_folder(self):
        p = filedialog.askdirectory()
        if p:
            self.folder_var.set(p)

    def choose_dest(self):
        p = filedialog.askdirectory()
        if p:
            self.dest_var.set(p)

    def choose_rules(self):
        p = filedialog.askopenfilename(
            title="Файл правил",
            filetypes=[("Текстовые файлы", "*.txt"), ("Все файлы", "*.*")])
        if p:
            self.rules_var.set(p)

    # def choose_ai_file(self):
    #     p = filedialog.askopenfilename(
    #         title="Файл aisettings.txt",
    #         filetypes=[("Текстовые файлы", "*.txt"), ("Все файлы", "*.*")])
    #     if p:
    #         self.ai_var.set(p)

    def choose_settings(self):
        p = filedialog.askopenfilename(
            title="Файл настроек",
            filetypes=[("INI", "*.ini"), ("Все файлы", "*.*")])
        if p:
            self.settings_var.set(p)

    def open_settings_file(self):
        path = self.settings_var.get().strip()
        if not path or not os.path.isfile(path):
            messagebox.showwarning("Файл не найден", "Сначала выберите options.ini")
            return
        if os.name == "nt":
            os.startfile(path)
        else:
            import subprocess
            opener = "open" if sys.platform == "darwin" else "xdg-open"
            subprocess.run([opener, path], check=False)

    # --- лог ---
    def log(self, msg):
        from datetime import datetime
        self.log_widget.configure(state="normal")
        self.log_widget.insert("end", datetime.now().strftime("%H:%M:%S")+" "+ msg)
        self.log_widget.see("end")
        self.log_widget.configure(state="disabled")

    # --- запуск/остановка ---
    def stop(self):
        self.stop_event.set()
        self.stop_btn.configure(state="disabled")
        self.log("\n[ЗАПРОС] Прерывание… дождитесь остановки текущей операции.\n")

    def _reset_buttons(self):
        self.run_btn.configure(state="normal")
        self.stop_btn.configure(state="disabled")
        self.stop_event.clear()

    def start(self):
        folder = self.folder_var.get().strip()
        do_rename = self.rename_var.get()
        do_move = self.move_var.get()
        dest = self.dest_var.get().strip()
        use_rules = self.use_rules_var.get()
        rules_path = self.rules_var.get().strip()
        use_ai = self.use_ai_var.get()
        search = self.search_var.get()
        name_tpl = self.name_var.get().strip()
        settings_path = self.settings_var.get().strip()
        dry_run = self.dry_run_var.get()

        # --- settings.ini читается ВСЕГДА, до остальных проверок ---
        if not settings_path or not os.path.isfile(settings_path):
            messagebox.showerror("Ошибка", "Файл settings.ini не найден. Укажите существующий файл.")
            return
        parser = load_settings(settings_path, self.log)
        if parser is None:
            messagebox.showerror("Ошибка", "Не удалось прочитать settings.ini (см. лог).")
            return
        
        # Общие проверки
        if not folder or not os.path.isdir(folder):
            messagebox.showerror("Ошибка", "Выберите существующую папку с PDF.")
            return
        if not do_rename and not do_move:
            messagebox.showerror("Ошибка", "Выберите хотя бы одно действие.")
            return
        
        # ---  Валидация секции [AI] только если ИИ включён ---
        ai_cfg = None
        if use_ai:
            if not parser.has_section("AI"):
                messagebox.showerror("Ошибка", "В settings.ini нет секции [AI].")
                return
            # base_dir = os.path.dirname(os.path.abspath(settings_path))
            # # ai_cfg = ai.load_config(parser["AI"], base_dir, self.log)
            # # if ai_cfg is None:
            # #     return
            if not name_tpl:
                messagebox.showerror("Ошибка", "Задайте шаблон имени (например, {ai} или {ai}_{name}).")
                return
        elif use_rules:
            if not rules_path or not os.path.isfile(rules_path):
                messagebox.showerror("Ошибка", "Выберите существующий файл правил.")
                return
        else:
            if not search:
                messagebox.showerror("Ошибка", "Заполните шаблон поиска.")
                return
            if do_rename and not name_tpl:
                messagebox.showerror("Ошибка", "Заполните шаблон имени.")
                return

        if do_move:
            if not dest or not os.path.isdir(dest):
                messagebox.showerror("Ошибка", "Выберите существующую папку назначения.")
                return
            if os.path.abspath(dest) == os.path.abspath(folder):
                messagebox.showerror("Ошибка", "Папка назначения совпадает с исходной.")
                return

        self.stop_event.clear()
        self.run_btn.configure(state="disabled")
        self.stop_btn.configure(state="normal")
        self.log_widget.configure(state="normal")
        self.log_widget.delete("1.0", "end")
        self.log_widget.configure(state="disabled")

        debug_log = None
        if self.debug_var.get():
            try:
                debug_log = open_debug_log()
            except Exception as err:
                self.log(f"[ДЕБАГ ЛОГ] Ошибка при открытии лог файла: {err}")
                debug_log = None

          

        def worker():
            try:
                process_folder(folder, settings_path, 
                               search, name_tpl,
                               do_rename, do_move, dest, 
                               self.log,
                               use_rules=use_rules, rules_path=rules_path,
                               stop_event=self.stop_event, 
                               debug_log=debug_log,
                               use_ai=use_ai,
                               dry_run=dry_run)
            except Exception as e:
                self.log(f"[ПРОЦЕСС] Ошибка в главном цикле: {e}\n")
            finally:
                if debug_log is not None:
                    try:
                        debug_log.close()
                    except Exception:
                        pass
                self.after(0, self._reset_buttons)
                self.log(f"Завершено")

        threading.Thread(target=worker, daemon=True).start()


if __name__ == "__main__":
    App().mainloop()