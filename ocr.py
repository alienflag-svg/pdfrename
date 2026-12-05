"""Извлечение текста из PDF. Внешний интерфейс: extract_text(path, stop_event=None, max_pages=...).

Используется только PyMuPDF (fitz) и Pillow (PIL) для конвертации изображения
"""

import io

try:
    import pymupdf as fitz
except ImportError:
    fitz = None

try:
    import pytesseract
    from PIL import Image
    # Настройки OCR — единственное место, где они задаются
    pytesseract.pytesseract.tesseract_cmd = r"D:\Program Files\Tesseract-OCR\tesseract.exe"
    OCR_LANG = "rus+eng"
    OCR_DPI = 300
    OCR_AVAILABLE = True
except Exception:
    OCR_AVAILABLE = False

MAX_PAGES = 1 

def extract_text(pdf_path, stop_event=None, max_pages = MAX_PAGES):
    """Возвращает текст PDF или None, если текста нет и OCR недоступен.
    stop_event: threading.Event; если взведён — прерываем OCR между страницами.
    max_pages: ограничение числа обрабатываемых страниц (1 = только первая).
    """
    def stopped():
        return stop_event is not None and stop_event.is_set()

    if fitz is None:
        return None
    
    try:
        doc = fitz.open(pdf_path)
    except Exception:
        return None
    
    
    try:
        total = len(doc)
        limit = total if max_pages is None else min(max_pages, total)
    
        # 1) Текстовый слой
        parts = [doc[i].get_text("text") for i in range(limit)]
        text = "\n".join(parts)
        if text.strip():
            return text # если получили непустой текст, возвращаем его
         

        # 2) OCR-фолбэк (текстового слоя нет)
        if not OCR_AVAILABLE or stopped():
            return None
        
        ocr_parts = []
        for i in range(limit):
            if stopped():
                return None
            try:
                pix = doc[i].get_pixmap(dpi=OCR_DPI)
                img = Image.open(io.BytesIO(pix.tobytes("png")))
                ocr_parts.append(pytesseract.image_to_string(img, lang=OCR_LANG))
            except pytesseract.TesseractNotFoundError:
                return None
            except Exception:
                ocr_parts.append("")
        text = "\n".join(ocr_parts)
        return text if text.strip() else None
    finally:
        try:
            doc.close()
        except Exception:
            pass