@echo off
REM Build Windows EXE for PDF→TXT GUI
python -m pip install --upgrade pip
pip install -r requirements.txt pyinstaller
pyinstaller --name "PDFtoTXT-GUI" --noconsole --onefile gui_pdf_to_txt.py
echo.
echo Build complete. See the "dist" folder.
pause
