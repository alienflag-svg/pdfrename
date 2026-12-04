"""Работа с ИИ-моделью. Внешний интерфейс:
   load_config(path, log) -> dict | None
   generate_name(text, cfg, log) -> str | None
"""

import os

try:
    from openai import OpenAI
    OPENAI_AVAILABLE = True
except ImportError:
    OPENAI_AVAILABLE = False

# import logging
# import sys

# # Настройка логирования для httpx (который использует openai)
# logging.basicConfig(
#     level=logging.DEBUG,
#     format='%(asctime)s [%(levelname)s] %(name)s: %(message)s',
#     stream=sys.stdout  # или sys.stderr, зависит от того, куда выводится лог
# )
# # Можно отдельно для httpx, чтобы не было слишком много шума
# logging.getLogger("httpx").setLevel(logging.DEBUG)


def load_config(path, log):
    """Читает aisettings (key=value). Возвращает dict или None.

    Обязательные поля: server, api_key, model.
    Должен быть задан хотя бы один из: prompt, prompt_file.
    Если задан prompt_file — prompt игнорируется.
    """
    cfg = {}
    try:
        with open(path, "r", encoding="utf-8") as f:
            for raw in f:
                line = raw.rstrip("\n").rstrip("\r")
                if not line.strip() or line.lstrip().startswith("#") or "=" not in line:
                    continue
                key, _, val = line.partition("=")
                key = key.strip()
                val = val.strip()
                # Повторяющиеся prompt= дописываются (для многострочного промпта)
                if key == "prompt" and key in cfg:
                    cfg[key] += "\n" + val
                else:
                    cfg[key] = val
    except OSError as e:
        log(f"[ИИ] Не удалось прочитать файл с настройками AI: {e}\n")
        return None

    required = ("server", "api_key", "model")
    missing = [k for k in required if not cfg.get(k)]
    if missing:
        log(f"[ИИ] В aisettings отсутствуют поля: {', '.join(missing)}\n")
        return None

    # prompt / prompt_file: файл имеет приоритет
    prompt_file = cfg.get("prompt_file", "").strip()
    prompt_text = cfg.get("prompt", "").strip()

    if prompt_file:
        p = prompt_file
        if not os.path.isabs(p):
            p = os.path.join(os.path.dirname(os.path.abspath(path)), p)
        try:
            with open(p, "r", encoding="utf-8") as pf:
                cfg["prompt"] = pf.read().strip()
        except OSError as e:
            log(f"[ИИ] Не удалось прочитать prompt_file '{p}': {e}\n")
            return None
        if not cfg["prompt"]:
            log(f"[ИИ] prompt_file '{p}' пуст\n")
            return None
    elif prompt_text:
        cfg["prompt"] = prompt_text
    else:
        log("[ИИ] В aisettings должен быть задан prompt или prompt_file\n")
        return None

    return cfg


def generate_name(text, cfg, log):
    """Отправляет текст в модель, возвращает имя файла без расширения или None."""
    if not OPENAI_AVAILABLE:
        log("[ИИ] Библиотека openai не установлена (pip install openai)\n")
        return None

    try:
        client = OpenAI(base_url=cfg["server"], api_key=cfg["api_key"])
        
        response = client.chat.completions.create(
            model=cfg["model"],
            messages=[
                {"role": "system", "content": cfg["prompt"]},
                {"role": "user", "content": text[:12000]},
            ],
            
        )

        raw = response.choices[0].message.content or ""
        name = raw.strip().strip('"').strip("'").strip()
        if name.lower().endswith(".pdf"):
            name = name[:-4]
        return name if name else None
    except Exception as e:
        log(f"[ИИ] Ошибка запроса: {e}\n")
        # Попробуйте вывести более подробную информацию (если она есть)
        if hasattr(e, 'response') and e.response is not None:
            try:
                log(f"[ИИ] Детали ответа: {e.response.text}\n")
            except Exception:
                pass
        return None
    # except Exception as e:
    #     log(f"[ИИ] Ошибка запроса: {e}\n")
    #     return None