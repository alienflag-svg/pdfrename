"""Извлечение текста из PDF с выбором движка. Интерфейс: OcrExtractor(ocr_section, log).extract_text(path, stop_event=None)."""

import os
import io

try:
    from pdf_oxide import PdfDocument, OcrEngine
    OXIDE_AVAILABLE = True
except ImportError:
    OXIDE_AVAILABLE = False

try:
    import pytesseract
    from PIL import Image
    TESSERACT_AVAILABLE = True
except ImportError:
    TESSERACT_AVAILABLE = False

MODEL_DIR = "./models/"
DET_FILENAME = "PP-OCRv5_mobile_det_infer.onnx"
REC_FILENEME = "cyrillic_PP-OCRv5_mobile_rec_infer.onnx"
DICT_FILENAME = "ppocrv5_cyrillic_dict.txt"
MAX_PAGE = 1


class OcrExtractor:
    """Владеет одним движком на время жизни экземпляра. Не передавать между потоками."""

    def __init__(self, ocr_section, log=None):
        self._log = log or (lambda msg: None)
        self._engine_type = "oxide"
        self._oxide_engine = None
        self._tesseract_cmd = None
        self._split = False

        def get(key, default=""):
            try:
                return (ocr_section.get(key, default) or "").strip()
            except Exception:
                return default

        def getint(key, default=""):
            try:
                return ocr_section.getint(key, default)
            except Exception:
                return default

        if ocr_section is None:
            self._log("[OCR] Секция [OCR] не задана, используется oxide по умолчанию\n")
        else:    
            self._engine_type = get("engine", "oxide").lower()
            self._split = get("split", "false").lower() == "true"
            self._max_page = getint("max_page", None)
        

        self._log(f"[OCR] распознавание с помощью: {self._engine_type}\n")

        if self._engine_type == "oxide":
            if not OXIDE_AVAILABLE:
                self._log("[OCR] pdf_oxide не установлен\n")
                return

            oxyde_det = ocr_section.get("oxide_det",None)
            oxyde_rec = ocr_section.get("oxide_rec",None)
            oxyde_dic = ocr_section.get("oxide_dic",None)
            # model_dir = os.environ.get("PDF_OXIDE_MODEL_DIR", "./models_cyrillic")
            oxide_model_dir = get("oxide_model_dir", None)
            try:
                self._oxide_engine = OcrEngine(
                    det_model_path=os.path.join(oxide_model_dir, oxyde_det),
                    rec_model_path=os.path.join(oxide_model_dir, oxyde_rec),
                    dict_path=os.path.join(oxide_model_dir, oxyde_dic),
                )
            except Exception as e:
                self._log(f"[OCR] Не удалось создать OcrEngine: {e} \n")
                self._oxide_engine = None
                # raise

        elif self._engine_type == "tesseract":
            if not TESSERACT_AVAILABLE:
                self._log("[OCR] pytesseract/Pillow не установлены\n")
                # raise
                return
            cmd = get("path")
            if cmd:
                pytesseract.pytesseract.tesseract_cmd = cmd
            self._tesseract_cmd = cmd
            try:
                pytesseract.get_tesseract_version()
            except Exception as e:
                self._log(f"[OCR] Ошибка при инициализации Tesseract: {e}\n")
                # raise
                return

        elif self._engine_type == "win":
            self._log("[OCR] Движок 'win' пока не реализован\n")

        else:
            self._log(f"[OCR] Неизвестный движок: {self._engine_type}\n")

    @property
    def available(self):
        if self._engine_type == "oxide":
            return self._oxide_engine is not None
        if self._engine_type == "tesseract":
            return TESSERACT_AVAILABLE
        return False

    # ---------- внутренние методы распознавания ----------

    def _extract_with_oxide(self, doc, page_index):
        """Вернуть текст страницы через pdf_oxide (слой или OCR)."""
        try:
            text = doc.extract_text_ocr(page=page_index, engine=self._oxide_engine)
            # self._log("[OXIDE] распознавание текста\n")
            return text.strip()
        except Exception as oe:
            raise

    def _extract_by_tesseract(self, doc, page_index):
        """Вернуть текст страницы через Tesseract (рендер страницы через pdf_oxide)."""
        try:
            pix_bytes = doc.render_page(page_index, dpi=300)  # уточнить имя метода
            img = Image.open(io.BytesIO(pix_bytes))
            text = pytesseract.image_to_string(img, lang="rus+eng")
            # self._log("[TESSERACT] распознавание текста\n")
            return text.strip()
        except Exception as te:
            raise

    def _extract_page(self, doc, page_index):
        """Диспетчеризация по движку."""
        try:
            if self._engine_type == "oxide": #and self._oxide_engine:
                return self._extract_with_oxide(doc, page_index)
            if self._engine_type == "tesseract" and TESSERACT_AVAILABLE:
                return self._extract_by_tesseract(doc, page_index)
            return ""
        except Exception as ce:
            raise

    # ---------- публичный интерфейс ----------

    def extract_text(self, pdf_path, stop_event=None):
        """Вернуть список страниц (split=true) или список из одного элемента (split=false).
        При ошибке — None.
        """
        def stopped():
            return stop_event is not None and stop_event.is_set()

        if not self.available:
            return None
        
        try:       
            doc = PdfDocument(pdf_path)
            total = doc.page_count()
        except Exception as e:
            self._log(f"[OCR] Не получилось открыть PDF: {e}\n")
            return None
        
        pages = []

        if self._max_page is not None:
            limit = min(total, self._max_page)  
        else:
            limit = total

        for page_index in range(limit):
            if stopped():
                return None
            try:
                if doc.has_text_layer(page_index):
                    text = doc.extract_text(page_index)
                else:
                    text = self._extract_page(doc, page_index)
            except Exception as e:
                self._log(f"[OCR] Не удалось извлечь текст: {e}\n")
                text = ""
            if not text.strip()=="":
                pages.append(text)

        if not self._split:
            return ["\n".join(pages)] if pages else None
        return pages if any(p.strip() for p in pages) else None

    def close(self):
        self._oxide_engine = None