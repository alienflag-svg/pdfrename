PDF RENAMER — quick help

Source folder      Folder with PDF files to process.
Search pattern     Regex. First match in the document text is used.
                   Example: Счет\s*№\s*(\d+)
Name template      Uses {0},{1}... for regex groups and {name} for the
                   original file name (without extension).
                   Example: Счет_{0}  or  {name}_{0}
Rules file         Optional. One rule per line, TAB-separated:
                   search_pattern <TAB> name_template <TAB> subfolder
                   subfolder "@" or empty = destination root.
                   First matching rule wins; otherwise the file is skipped.
                   When enabled, the manual patterns above are ignored.
Rename             Rename files in place.
Move               Move files to the destination folder (subfolders are
                   created as needed). If both are on, the renamed file
                   is moved.
Run / Stop         Start processing / stop safely after the current step.
Debug log          Writes log.txt next to the script: file name + extracted
                   text, overwritten on each run.
OCR                If a PDF has no text layer, Tesseract OCR is used
                   (requires Tesseract (https://github.com/UB-Mannheim/tesseract/wiki) and Poppler (https://github.com/oschwartz10612/poppler-windows) installed).
