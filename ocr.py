"""Извлечение текста из PDF. Внешний интерфейс: extract_text(path, stop_event=None)."""

import os

try:
    import pymupdf as fitz
except ImportError:
    fitz = None

try:
    import pytesseract
    from pdf2image import convert_from_path
    # Настройки OCR — единственное место, где они задаются
    pytesseract.pytesseract.tesseract_cmd = r"D:\Program Files\Tesseract-OCR\tesseract.exe"
    POPPLER_PATH = r"D:\Poppler\Library\bin"
    OCR_LANG = "rus+eng"
    OCR_DPI = 300
    OCR_AVAILABLE = True
except Exception:
    OCR_AVAILABLE = False


def extract_text(pdf_path, stop_event=None):
    """Возвращает текст PDF или None, если текста нет и OCR недоступен.

    stop_event: threading.Event; если взведён — прерываем OCR между страницами.
    """
    def stopped():
        return stop_event is not None and stop_event.is_set()

    # 1) Текстовый слой
    if fitz is not None:
        try:
            doc = fitz.open(pdf_path)
            parts = [page.get_text("text") for page in doc]
            doc.close()
            text = "\n".join(parts)
            if text.strip():
                return text
        except Exception:
            pass

    # 2) OCR-фолбэк
    if not OCR_AVAILABLE or stopped():
        return None

    try:
        pages = convert_from_path(
            pdf_path, dpi=OCR_DPI,
            poppler_path=POPPLER_PATH if POPPLER_PATH else None,
        )
    except Exception:
        return None

    ocr_parts = []
    for img in pages:
        if stopped():
            return None
        try:
            ocr_parts.append(pytesseract.image_to_string(img, lang=OCR_LANG))
        except pytesseract.TesseractNotFoundError:
            return None
        except Exception:
            ocr_parts.append("")

    text = "\n".join(ocr_parts)
    return text if text.strip() else None