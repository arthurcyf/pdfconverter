# PDF → TXT Converter (Python)

This tool extracts text from PDFs. It tries *text extraction first* (with `pdfminer.six`). If a PDF has no embedded text (e.g., it's a scanned document), you can enable **OCR fallback** to render pages with `pypdfium2` and recognize text using `pytesseract` (requires Tesseract OCR installed on your system).

## Quick start

```bash
# 1) Create a virtual environment (optional but recommended)
python -m venv .venv && . .venv/bin/activate   # (Windows: .venv\Scripts\activate)

# 2) Install dependencies
pip install -r requirements.txt

# 3) Basic conversion (text-only)
python pdf_to_txt.py path/to/file.pdf

# 4) With OCR fallback for scanned PDFs
python pdf_to_txt.py path/to/file.pdf --ocr --lang eng

# 5) Convert a folder recursively to ./out_txt
python pdf_to_txt.py path/to/folder --ocr -o out_txt
```

> Tip: Use `--keep-layout` if you want the output to better preserve the original layout/spacing. Use `--max-pages N` while testing.

## Tesseract OCR installation

- **Windows**: Install the latest Tesseract installer from UB Mannheim builds and add its install path (e.g., `C:\Program Files\Tesseract-OCR`) to your `PATH`.  
- **macOS**: `brew install tesseract`  
- **Linux (Debian/Ubuntu)**: `sudo apt-get install tesseract-ocr`

Then `pip install pytesseract`. If Tesseract is not found on Windows, set:
```python
import pytesseract
pytesseract.pytesseract.tesseract_cmd = r"C:\Program Files\Tesseract-OCR\tesseract.exe"
```

## Notes
- Encrypted/corrupt PDFs may fail standard extraction; with `--ocr`, pages will be rendered and OCR’d where possible.
- OCR is slower than pure text extraction; consider using it only when needed.
- Output files use UTF-8 encoding and are stored in `-o / --out-dir` (default: `./out_txt`).

## Example
```bash
python pdf_to_txt.py sample.pdf --ocr --lang eng --keep-layout -o output_texts
```
