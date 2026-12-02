PDF Renamer

A small Windows GUI tool that renames and/or moves PDF files based on
text found inside them. Works with the PDF text layer; scanned PDFs
without a layer can be OCR'd with Tesseract.

Features
- Regex search, first match per file
- Name templates: {0},{1}... for groups, {name} for original file name
- Optional rules file (TAB-separated): pattern, name template, subfolder
- Rename in place and/or move to a destination folder (with subfolders)
- Safe Stop button
- Optional debug log.txt (file name + extracted text, overwritten per run)

Known issues 
- Paths to Tesseract OCR and Poppler binaries are hardcoded, as otherwise 
there were problems locating them. Please update these paths to match your own setup (lines 14-15) 

Requirements
- Python 3.14+ with: pymupdf, pytesseract, pdf2image, pillow
- Tesseract OCR and Poppler (only needed for scanned PDFs)
- Optional: Nuitka for building a standalone .exe

Install
```
pip install pymupdf pytesseract pdf2image pillow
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
