"""Извлечение текста из PDF через pdf_oxide. Интерфейс: OcrExtractor(...).extract_text(path, stop_event=None)."""

import os

try:
    from pdf_oxide import PdfDocument, OcrEngine
    PDF_OXIDE_AVAILABLE = True
except ImportError:
    PDF_OXIDE_AVAILABLE = False



# --- Настройки моделей (пути можно вынести в settings.ini позже) ---

DET_MODEL = "./models/PP-OCRv5_mobile_det_infer.onnx"
REC_MODEL = "./models/cyrillic_PP-OCRv5_mobile_rec_infer.onnx"
DICT_FILE = "./models/ppocrv5_cyrillic_dict.txt"
#DET_MODEL = "./models/PP-OCRv5_server_det_infer.onnx"
# REC_MODEL = "./models/eslav_PP-OCRv5_mobile_rec_infer.onnx"
# DICT_FILE = "./models/ppocrv5_eslav_dict.txt"

# Эти пути используются в классе OcrExtractor
MODEL_DIR = "./models/"
DET_FILENAME = "PP-OCRv5_mobile_det_infer.onnx"
REC_FILENEME = "cyrillic_PP-OCRv5_mobile_rec_infer.onnx"
DICT_FILENAME = "ppocrv5_cyrillic_dict.txt"
#DET_FILENAME = "PP-OCRv5_server_det_infer.onnx"
# REC_FILENEME = "eslav_PP-OCRv5_mobile_rec_infer.onnx"
# DICT_FILENAME = "ppocrv5_eslav_dict.txt"

PAGE_MAX = 1

# # Глобальный движок — создаётся один раз за запуск программы
# _ocr_engine = None


def _get_engine():
    """LEGACY: Возвращаем движок OcrEngine от pdf_oxide"""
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
    """LEGACY: Распознавание текста из PDF - сразу используем extract_text_ocr"""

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
    finally:
        engine = None #освобождаем движок перед завершением



class OcrExtractor:
    """Владеет одним OcrEngine на время жизни экземпляра.

    Создавайте экземпляр в том же потоке, где будете вызывать extract_text,
    и не передавайте его между потоками: PyOcrEngine помечен как unsendable.
    """

    def __init__(self, model_dir=None, log=None):
        self._log = log or (lambda msg: None)
        self._engine = None

        if not PDF_OXIDE_AVAILABLE:
            self._log("[OCR] pdf_oxide не установлен\n")
            return

        base = model_dir or MODEL_DIR
        det = os.path.join(base, DET_FILENAME)
        rec = os.path.join(base, REC_FILENEME)
        dct = os.path.join(base, DICT_FILENAME)

        try:
            self._engine = OcrEngine(
                det_model_path=det,
                rec_model_path=rec,
                dict_path=dct,
            )
        except Exception as e:
            self._log(f"[OCR] Не удалось создать OcrEngine: {e}\n")
            self._engine = None

    @property
    def available(self):
        return self._engine is not None

    def extract_text(self, pdf_path, stop_event=None):
        """Постранично: extract_text_ocr сам вернёт слой, если он есть, иначе OCR.
        Возвращает объединённый текст или None.
        """
        def stopped():
            return stop_event is not None and stop_event.is_set()

        if self._engine is None:
            return None

        try:
            doc = PdfDocument(pdf_path)
        except Exception:
            return None

        try:
            parts = []
            for i in range(doc.page_count()):
                if stopped():
                    return None
                try:
                    parts.append(doc.extract_text_ocr(page=i, engine=self._engine))
                except Exception:
                    parts.append("")
            text = "\n".join(parts)
            return text if text.strip() else None
        finally:
            try:
                doc.close()
            except Exception:
                pass

    def close(self):
        """Явно отпускаем движок в том же потоке, где он создан."""
        self._engine = None