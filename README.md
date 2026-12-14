PDF Renamer

A small Windows GUI tool that renames and/or moves PDF files based on
text found inside them. Works with the PDF text layer; scanned PDFs
without a layer can be OCR'd with Tesseract or pdf_oxide with ONNX runtine. 
Extracted text is checked whit regular expression or sent to a AI model 
with prompt to get a file name based on file content.

Features
- Regex search, first match per file or AI analysys for getting file name (external AI model needed)
- Name templates: {0},{1}... for groups, {name} for original file name, {ai} for AI-given file name
- Optional rules file (TAB-separated): pattern, name template, subfolder
- Rename in place and/or move to a destination folder (with subfolders)
- Safe Stop button
- Optional debug log.txt (file name + extracted text, overwritten per run)

Known issues 
- Paths to Tesseract OCR binaries sould be set in settings.ini, as otherwise 
there were problems locating them. 
- pdf_oxide may not find your OCR models by default, so you need to specify paths to them in settings.ini. You need
detection model (onnx), recognition model (onnx) and dictionary file (txt) suited for recognition model. 

Requirements
- Python 3.14+ with: pdf_oxide, pytesseract (if needed), pillow (only needed with pytesseract)
- Tesseract OCR (if want to use pytesseract for OCR)
- OCR models files for OCR with pdf_oxide
- If you want to use AI for analyse file content for getting file name, you need a runnig model.
Yoo can use any with OpenAI format support, local or cloud one.
- Optional: Nuitka for building a standalone .exe

Install
```
pip install pdf_oxide[onnx] pytesseract pillow
```

If you want to use Tesseract, download and install its binaries too  (https://github.com/UB-Mannheim/tesseract/wiki)

Setup

Set up settings.ini:
```
[AI]
; server: path to your AI model's API endpoint
server = http://127.0.0.1:8080/v1
; api_key and model: any for local models
api_key = sk-no-key
model = local-model
; prompt or prompt_file — at least one shoud be set; if both, prompt_file is a priority 
prompt_file = prompt.txt
; prompt = Ты — помощник по именованию документов.
; prompt = На основе текста придумай короткое имя файла.
[OCR]
;engine: must be oxide|tesseract 
engine = oxide
; split: for future versions 
split = false
; path to your Tesseract instalation. Needed if you want to use Tesseract for OCR
path = D:\Program Files\Tesseract-OCR\tesseract.exe
;next are files of OCR models for pdf_oxide. Needed if you want to use pdf_oxide[onnx] for OCR
oxide_det = PP-OCRv6_tiny_det.onnx
oxide_rec = cyrillic_PP-OCRv6_tiny_infer.onnx
oxide_dic = ppocrv5_cyrillic_dict.txt
oxide_model_dir = ./models/
; How many pages of the PDF is used for analysys. Default is None: every page
max_page = 1
```

Rules file example (TAB between fields)
```
  Invoice\s*#\s*(\d+)    Invoice_{0}      Invoices
  Contract\s*#\s*(\d+) Contract_{0}   Contracts
  acc\.\s+0000(\d{3}) Account_{0}       @
```

Run
```
  python pdfrename.py
```
