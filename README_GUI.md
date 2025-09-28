# PDF → TXT Converter — GUI

A simple Tkinter GUI for extracting text from PDFs with optional OCR fallback.

## Features
- Select individual PDF files or an entire folder (recursive)
- Output folder chooser
- Options: Keep layout, Max pages, OCR fallback (lang, DPI), optional Tesseract path
- Progress bars for files and pages; live log
- Saves your settings to `~/.pdf_to_txt_gui_settings.json`

## Run (dev)
```bash
# 1) Create & activate venv (recommended)
python -m venv .venv
# Windows: .venv\Scripts\activate
# macOS/Linux:
# . .venv/bin/activate

# 2) Install
pip install -r requirements.txt

# 3) Launch
python gui_pdf_to_txt.py
```

## Build a standalone executable

### Windows (.exe)
```bash
pip install pyinstaller
pyinstaller --name "PDFtoTXT-GUI" --noconsole --onefile gui_pdf_to_txt.py
# Your EXE will be in the dist/ folder
```

### macOS / Linux (single-file binary)
```bash
pip install pyinstaller
pyinstaller --name "PDFtoTXT-GUI" --noconsole --onefile gui_pdf_to_txt.py
# App/binary will be in dist/
```
> Note: OCR requires the **Tesseract** system binary (not bundled by PyInstaller). Install Tesseract and, if needed, set its path in the GUI:
> - Windows: typically `C:\\Program Files\\Tesseract-OCR\\tesseract.exe`
> - macOS: `brew install tesseract`
> - Linux (Debian/Ubuntu): `sudo apt-get install tesseract-ocr`

## Troubleshooting
- If OCR fails: ensure `pypdfium2`, `pytesseract`, and **Tesseract** itself are installed.
- For layout-sensitive PDFs, toggle **Keep layout**.
- If the window freezes on huge files, it shouldn't—the work runs in a background thread; please report reproducible cases.
