"""Работа с ИИ-моделью через OpenAI-совместимый HTTP API, без сторонних библиотек.

Внешний интерфейс:
    load_config(section, base_dir, log) -> dict | None
    generate_name(text, cfg, log) -> str | None
"""

import json
import os
import urllib.request
import urllib.error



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


def _build_url(server):
    """Собирает URL /chat/completions из base_url с учётом /v1."""
    base = server.rstrip("/")
    if base.endswith("/chat/completions"):
        return base
    if not base.endswith("/v1"):
        base += "/v1"
    return base + "/chat/completions"


def generate_name(text, cfg, log):
    """Отправляет текст в модель, возвращает имя файла без расширения или None."""
    
    url = _build_url(cfg["server"])
    
    payload = {
        "model": cfg["model"],
        "messages": [
            {"role": "system", "content": cfg["prompt"]},
            {"role": "user", "content": text[:12000]},
        ],
        "temperature": cfg.get("temperature", 0.1),
        "timeout": cfg.get("timeout",600),
        "max_tokens": cfg.get("max_tokens",256),
        "chat_template_kwargs": {
            "enable_thinking": cfg.get("enable_thinking",False)
        }
    }

    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")

    req = urllib.request.Request(
        url,
        data=data,
        method="POST",
        headers={
            "Content-Type": "application/json; charset=utf-8",
            "Authorization": f"Bearer {cfg['api_key']}",
        },
    )

    try:
        with urllib.request.urlopen(req, timeout=120) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as e:
        body = ""
        try:
            body = e.read().decode("utf-8", errors="replace")
        except Exception:
            pass
        log(f"[ИИ] HTTP {e.code} {e.reason} на {url}\n")
        if body:
            log(f"[ИИ] Ответ сервера: {body[:1000]}\n")
        return None
    except urllib.error.URLError as e:
        log(f"[ИИ] Сетевая ошибка на {url}: {e.reason}\n")
        return None
    except Exception as e:
        log(f"[ИИ] Ошибка запроса: {e}\n")
        return None

    try:
        obj = json.loads(raw)
        content = obj["choices"][0]["message"]["content"] or ""
    except (KeyError, IndexError, json.JSONDecodeError) as e:
        log(f"[ИИ] Неожиданный ответ сервера: {e}\n")
        log(f"[ИИ] Тело ответа: {raw[:1000]}\n")
        return None

    name = content.strip().strip('"').strip("'").strip()

    if name.lower().endswith(".pdf"):
        name = name[:-4]
        
    return name if name else None