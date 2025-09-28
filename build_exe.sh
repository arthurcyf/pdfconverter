#!/usr/bin/env bash
set -euo pipefail
python -m pip install --upgrade pip
pip install -r requirements.txt pyinstaller
pyinstaller --name "PDFtoTXT-GUI" --noconsole --onefile gui_pdf_to_txt.py
echo "Build complete. See the dist/ folder."
