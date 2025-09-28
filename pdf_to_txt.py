#!/usr/bin/env python3
"""
PDF → TXT Converter (with optional OCR fallback)
------------------------------------------------
- Extracts text from PDFs using pdfminer.six.
- If no extractable text is found (e.g., scanned PDFs), optionally falls back to OCR (pytesseract) by rendering pages with pypdfium2.

Usage examples:
  # Single file, pure text extraction
  python pdf_to_txt.py input.pdf

  # Single file with OCR fallback
  python pdf_to_txt.py input.pdf --ocr --lang eng

  # Convert all PDFs in a folder (recursively) to an output folder
  python pdf_to_txt.py /path/to/folder -o out_texts --ocr --lang eng

  # Limit to first N pages (useful for testing)
  python pdf_to_txt.py input.pdf --max-pages 5
"""
import argparse
import sys
import os
from pathlib import Path

# Core extraction (text-first)
from pdfminer.high_level import extract_text

# Optional OCR fallback dependencies
# - pypdfium2 to render PDF pages -> images
# - pytesseract to OCR rendered images (requires Tesseract installed on system)
try:
    import pypdfium2 as pdfium
except Exception:
    pdfium = None

try:
    import pytesseract
except Exception:
    pytesseract = None

# Optional progress bar
try:
    from tqdm import tqdm
except Exception:
    def tqdm(x, **kwargs):
        return x


def has_meaningful_text(s: str, min_len: int = 20) -> bool:
    """Heuristic to decide if extracted text is meaningful (not just whitespace)."""
    if not s:
        return False
    stripped = ''.join(ch for ch in s if not ch.isspace())
    return len(stripped) >= min_len


def ocr_pdf(pdf_path: Path, lang: str = "eng", max_pages: int | None = None, dpi: int = 300) -> str:
    """OCR a PDF by rendering each page to an image and running Tesseract.
    
    Requires pypdfium2 and pytesseract, and that Tesseract is installed on the system.
    """
    if pdfium is None or pytesseract is None:
        raise RuntimeError("OCR requested but 'pypdfium2' and/or 'pytesseract' not available. "
                           "Install them and ensure Tesseract is installed on your system.")

    doc = pdfium.PdfDocument(str(pdf_path))
    page_count = len(doc)
    if max_pages is not None:
        page_count = min(page_count, max_pages)

    scale = dpi / 72  # PDF points→pixels scaling
    pieces: list[str] = []
    for i in tqdm(range(page_count), desc=f"OCR {pdf_path.name}"):
        page = doc[i]
        # Render to bitmap and convert to PIL.Image
        # Note: render returns a Bitmap; .to_pil() returns a Pillow image
        bitmap = page.render(scale=scale)
        pil_img = bitmap.to_pil()

        text = pytesseract.image_to_string(pil_img, lang=lang) or ""
        pieces.append(text)

    return "\n".join(pieces)


def extract_pdf_text(pdf_path: Path, keep_layout: bool = False, max_pages: int | None = None) -> str:
    """Extract text using pdfminer.six. If keep_layout=True, honors layout more strongly."""
    from pdfminer.layout import LAParams
    laparams = None
    if keep_layout:
        # LAParams parameters can be tuned; defaults are reasonable for most PDFs
        laparams = LAParams()
    try:
        text = extract_text(str(pdf_path), laparams=laparams, maxpages=max_pages)
    except Exception as e:
        # Some PDFs (encrypted/corrupt) may fail; surface the exception for caller
        raise e
    return text or ""


def convert_single(pdf_path: Path, out_dir: Path, ocr: bool, lang: str, keep_layout: bool, max_pages: int | None, dpi: int) -> Path:
    """Convert a single PDF to .txt with optional OCR fallback. Returns output .txt path."""
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / (pdf_path.stem + ".txt")

    # 1) Try text extraction first
    try:
        text = extract_pdf_text(pdf_path, keep_layout=keep_layout, max_pages=max_pages)
    except Exception as e:
        # If text extraction fails, optionally try OCR; otherwise re-raise
        if ocr:
            text = ""
        else:
            raise RuntimeError(f"Failed to extract text from {pdf_path.name}: {e}") from e

    # 2) Fallback to OCR if requested and text seems empty
    if ocr and not has_meaningful_text(text):
        text = ocr_pdf(pdf_path, lang=lang, max_pages=max_pages, dpi=dpi)

    # 3) Write result
    with out_path.open("w", encoding="utf-8", newline="\n") as f:
        f.write(text)

    return out_path


def iter_pdfs(path: Path):
    """Yield PDF files from a path (single file or recursively under a directory)."""
    if path.is_file() and path.suffix.lower() == ".pdf":
        yield path
    elif path.is_dir():
        for p in path.rglob("*.pdf"):
            if p.is_file():
                yield p
    else:
        raise FileNotFoundError(f"No such file or directory: {path}")


def main():
    ap = argparse.ArgumentParser(description="Convert PDF(s) to TXT with optional OCR fallback.")
    ap.add_argument("input", type=Path, help="PDF file or directory containing PDFs")
    ap.add_argument("-o", "--out-dir", type=Path, default=Path("out_txt"), help="Output directory (default: ./out_txt)")
    ap.add_argument("--ocr", action="store_true", help="Enable OCR fallback if no text is found")
    ap.add_argument("--lang", default="eng", help="Tesseract language code for OCR (default: eng)")
    ap.add_argument("--keep-layout", action="store_true", help="Preserve PDF layout more closely (pdfminer LAParams)")
    ap.add_argument("--max-pages", type=int, default=None, help="Limit number of pages processed (for testing)")
    ap.add_argument("--dpi", type=int, default=300, help="Render DPI for OCR (default: 300)")
    args = ap.parse_args()

    in_path = args.input
    out_dir = args.out_dir

    converted = []
    errors = []
    try:
        pdfs = list(iter_pdfs(in_path))
    except Exception as e:
        print(f"[error] {e}", file=sys.stderr)
        sys.exit(1)

    for pdf_path in tqdm(pdfs, desc="Converting PDFs"):
        try:
            out_path = convert_single(
                pdf_path=pdf_path,
                out_dir=out_dir,
                ocr=args.ocr,
                lang=args.lang,
                keep_layout=args.keep_layout,
                max_pages=args.max_pages,
                dpi=args.dpi,
            )
            converted.append((pdf_path, out_path))
        except Exception as e:
            errors.append((pdf_path, str(e)))

    # Summary
    print(f"\n=== Done. Converted {len(converted)} file(s). ===")
    if converted:
        for _in, _out in converted:
            print(f" - {_in} -> {_out}")

    if errors:
        print(f"\n=== {len(errors)} error(s) ===", file=sys.stderr)
        for _in, msg in errors:
            print(f" - {_in}: {msg}", file=sys.stderr)

if __name__ == "__main__":
    main()
