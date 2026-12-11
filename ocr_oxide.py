"""Извлечение текста из PDF через pdf_oxide. Интерфейс: extract_text(path, stop_event=None) -> str | None."""

try:
    from pdf_oxide import PdfDocument, OcrEngine
    PDF_OXIDE_AVAILABLE = True
except ImportError:
    PDF_OXIDE_AVAILABLE = False

# --- Настройки моделей (пути можно вынести в settings.ini позже) ---

DET_MODEL = "./models/PP-OCRv5_mobile_det_infer.onnx"
REC_MODEL = "./models/eslav_PP-OCRv5_mobile_rec_infer.onnx"
DICT_FILE = "./models/ppocrv5_eslav_dict.txt"
PAGE_MAX = 1

# Глобальный движок — создаётся один раз за запуск программы
_ocr_engine = None


def _get_engine():
    """Ленивая инициализация OcrEngine. Возвращает движок или None."""
    global _ocr_engine
    if _ocr_engine is not None:
        return _ocr_engine
    if not PDF_OXIDE_AVAILABLE:
        return None
    try:
        _ocr_engine = OcrEngine(
            det_model_path=DET_MODEL,
            rec_model_path=REC_MODEL,
            dict_path=DICT_FILE,
        )
        return _ocr_engine
    except Exception:
        # Модели не найдены или ONNX Runtime недоступен — OCR не будет работать
        return None


def extract_text(pdf_path, stop_event=None):
    """Распознавание текста из PDF - сразу используем extract_text_ocr"""

    def stopped():
        return stop_event is not None and stop_event.is_set()

    if not PDF_OXIDE_AVAILABLE:
        return None
    
    
    try:
        doc = PdfDocument(pdf_path)
        ocr_parts = []
        engine = _get_engine()
        
        if engine is None:
            return None
        
        for i in range(min(doc.page_count(),PAGE_MAX)):
            if stopped():
                return None
            page_text = doc.extract_text_ocr(page=i, engine=engine)
            ocr_parts.append(page_text)
        text = "\n".join(ocr_parts)
        return text if text.strip() else None
    except Exception:
        return None
        