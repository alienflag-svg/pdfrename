"""Работа с ИИ-моделью. Внешний интерфейс:
   load_config(section, base_dir, log) -> dict | None
   generate_name(text, cfg, log) -> str | None
"""

import os

try:
    from openai import OpenAI
    OPENAI_AVAILABLE = True
except ImportError:
    OPENAI_AVAILABLE = False

import httpx
import logging
import sys

# # # Настройка логирования для httpx (который использует openai)
# logging.basicConfig(
#     level=logging.DEBUG,
#     format='%(asctime)s [%(levelname)s] %(name)s: %(message)s',
#     stream=sys.stdout  # или sys.stderr, зависит от того, куда выводится лог
# )
# # # Можно отдельно для httpx, чтобы не было слишком много шума
# logging.getLogger("httpx").setLevel(logging.DEBUG)


def load_config(section, base_dir, log):
    """Принимает секцию [AI] (dict-подобный объект configparser) и каталог
    для разрешения относительных путей.

    Валидация значений — здесь. Возвращает dict с ключами
    server, api_key, model, prompt или None при ошибке.
    """
    # configparser: section.get(key, fallback)
    def get(key, default=""):
        try:
            return (section.get(key, default) or "").strip()
        except Exception:
            return default

    cfg = {
        "server": get("server"),
        "api_key": get("api_key"),
        "model": get("model"),
        "prompt": get("prompt"),
        "prompt_file": get("prompt_file"),
    }

    required = ("server", "api_key", "model")
    missing = [k for k in required if not cfg[k]]
    if missing:
        log(f"[ИИ] В секции [AI] отсутствуют поля: {', '.join(missing)}\n")
        return None

    # prompt / prompt_file: файл имеет приоритет
    if cfg["prompt_file"]:
        p = cfg["prompt_file"]
        if not os.path.isabs(p):
            p = os.path.join(base_dir, p)
        try:
            with open(p, "r", encoding="utf-8") as pf:
                cfg["prompt"] = pf.read().strip()
        except OSError as e:
            log(f"[ИИ] Не удалось прочитать prompt_file '{p}': {e}\n")
            return None
        if not cfg["prompt"]:
            log(f"[ИИ] prompt_file '{p}' пуст\n")
            return None
    elif cfg["prompt"]:
        pass  # уже в cfg["prompt"]
    else:
        log("[ИИ] В секции [AI] должен быть задан prompt или prompt_file\n")
        return None

    return cfg


def generate_name(text, cfg, log):
    """Отправляет текст в модель, возвращает имя файла без расширения или None."""
    if not OPENAI_AVAILABLE:
        log("[ИИ] Библиотека openai не установлена (pip install openai)\n")
        return None

    try:
        client = OpenAI(
            base_url=cfg["server"], 
            api_key=cfg["api_key"],
            http_client=httpx.Client( #отключаем использование системного прокси. Если прокси все же нужен, меняем код ниже
                trust_env=False,
                timeout=600.0
            )
        )
        
        response = client.chat.completions.create(
            model=cfg["model"],
            messages=[
                {"role": "system", "content": cfg["prompt"]},
                {"role": "user", "content": text[:12000]},
            ],
            temperature = cfg.get("temperature", 0.1),
            timeout = cfg.get("timeout",600),
            max_tokens = cfg.get("max_tokens",256),
            extra_body={
                "chat_template_kwargs": {
                    "enable_thinking": cfg.get("enable_thinking",False)
                }
            }
            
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
