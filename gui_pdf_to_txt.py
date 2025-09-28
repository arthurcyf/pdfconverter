#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
GUI: PDF → TXT Converter (with optional OCR fallback)
- Text extraction via pdfminer.six
- Optional OCR via pypdfium2 + pytesseract (requires system Tesseract)

Build to EXE (Windows):
  pip install -r requirements.txt pyinstaller
  pyinstaller --name "PDFtoTXT-GUI" --noconsole --onefile gui_pdf_to_txt.py

Build to App (macOS):
  pip install -r requirements.txt pyinstaller
  pyinstaller --name "PDFtoTXT-GUI" --noconsole --onefile gui_pdf_to_txt.py
"""
from __future__ import annotations

import os
import sys
import threading
import queue
from pathlib import Path
from typing import List, Optional

import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from tkinter.scrolledtext import ScrolledText

# Core extraction
from pdfminer.high_level import extract_text

# Optional OCR deps
try:
    import pypdfium2 as pdfium
except Exception:
    pdfium = None

try:
    import pytesseract
except Exception:
    pytesseract = None


APP_TITLE = "PDF → TXT Converter"
DEFAULT_OUTDIR = "out_txt"
SETTINGS_FILE = Path.home() / ".pdf_to_txt_gui_settings.json"


def has_meaningful_text(s: str, min_len: int = 20) -> bool:
    if not s:
        return False
    stripped = ''.join(ch for ch in s if not ch.isspace())
    return len(stripped) >= min_len


def extract_pdf_text(pdf_path: Path, keep_layout: bool = False, max_pages: Optional[int] = None) -> str:
    from pdfminer.layout import LAParams
    laparams = LAParams() if keep_layout else None
    text = extract_text(str(pdf_path), laparams=laparams, maxpages=max_pages) or ""
    return text


def render_page_to_pil(page, scale: float):
    """Try multiple pypdfium2 APIs for portability across versions."""
    # Newer pypdfium2 often has render_topil()
    if hasattr(page, "render_topil"):
        return page.render_topil(scale=scale)
    # Fallback to bitmap -> PIL
    bitmap = page.render(scale=scale)
    if hasattr(bitmap, "to_pil"):
        return bitmap.to_pil()
    # Older API
    if hasattr(page, "render_to"):
        return page.render_to(pdfium.BitmapConv.pil_image, scale=scale)
    raise RuntimeError("Unsupported pypdfium2 version: cannot render page to PIL image.")


def ocr_pdf(pdf_path: Path, lang: str = "eng", max_pages: Optional[int] = None, dpi: int = 300,
            tesseract_cmd: Optional[str] = None, cancel_event: Optional[threading.Event] = None,
            progress_callback=None) -> str:
    if pdfium is None or pytesseract is None:
        raise RuntimeError("OCR requires 'pypdfium2' and 'pytesseract'. Please install them and Tesseract OCR.")

    if tesseract_cmd:
        pytesseract.pytesseract.tesseract_cmd = tesseract_cmd

    doc = pdfium.PdfDocument(str(pdf_path))
    page_count = len(doc)
    if max_pages is not None:
        page_count = min(page_count, max_pages)

    scale = max(72, dpi) / 72.0
    pieces: List[str] = []
    for i in range(page_count):
        if cancel_event and cancel_event.is_set():
            break
        page = doc[i]
        pil_img = render_page_to_pil(page, scale=scale)
        text = pytesseract.image_to_string(pil_img, lang=lang) or ""
        pieces.append(text)
        if progress_callback:
            progress_callback(i + 1, page_count)

    return "\n".join(pieces)


def iter_pdfs_in_folder(folder: Path):
    for p in folder.rglob("*.pdf"):
        if p.is_file():
            yield p


class ConverterWorker(threading.Thread):
    def __init__(self, files: List[Path], out_dir: Path, ocr: bool, lang: str, keep_layout: bool,
                 max_pages: Optional[int], dpi: int, tesseract_cmd: Optional[str],
                 ui_queue: queue.Queue, cancel_event: threading.Event):
        super().__init__(daemon=True)
        self.files = files
        self.out_dir = out_dir
        self.ocr = ocr
        self.lang = lang
        self.keep_layout = keep_layout
        self.max_pages = max_pages
        self.dpi = dpi
        self.tesseract_cmd = tesseract_cmd
        self.ui_queue = ui_queue
        self.cancel_event = cancel_event

    def log(self, msg: str):
        self.ui_queue.put(("log", msg))

    def progress(self, current: int, total: int):
        self.ui_queue.put(("file_progress", current, total))

    def page_progress(self, current: int, total: int):
        self.ui_queue.put(("page_progress", current, total))

    def run(self):
        converted = 0
        total = len(self.files)
        self.ui_queue.put(("start_total", total))

        self.out_dir.mkdir(parents=True, exist_ok=True)

        for idx, pdf_path in enumerate(self.files, start=1):
            if self.cancel_event.is_set():
                break
            try:
                self.ui_queue.put(("current_file", pdf_path.name))
                self.progress(idx - 1, total)

                out_path = self.out_dir / (pdf_path.stem + ".txt")

                # 1) Text extraction
                try:
                    text = extract_pdf_text(pdf_path, keep_layout=self.keep_layout, max_pages=self.max_pages)
                except Exception as e:
                    text = ""
                    self.log(f"[warn] Failed text extraction for {pdf_path.name}: {e}")

                # 2) OCR fallback
                if self.ocr and not has_meaningful_text(text):
                    def cb(cur, tot):
                        self.page_progress(cur, tot)
                    try:
                        text = ocr_pdf(pdf_path, lang=self.lang, max_pages=self.max_pages, dpi=self.dpi,
                                       tesseract_cmd=self.tesseract_cmd, cancel_event=self.cancel_event,
                                       progress_callback=cb)
                    except Exception as e:
                        self.log(f"[error] OCR failed for {pdf_path.name}: {e}")
                        text = text or ""

                # 3) Write out
                with out_path.open("w", encoding="utf-8", newline="\n") as f:
                    f.write(text)

                self.log(f"[ok] {pdf_path} → {out_path}")
                converted += 1
                self.progress(idx, total)

            except Exception as e:
                self.log(f"[error] {pdf_path}: {e}")

        self.ui_queue.put(("done", converted, total))


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title(APP_TITLE)
        self.geometry("780x560")
        self.minsize(720, 520)

        self.files: List[Path] = []
        self.folder_selected: Optional[Path] = None
        self.queue = queue.Queue()
        self.cancel_event = threading.Event()
        self.worker: Optional[ConverterWorker] = None

        self._build_ui()
        self._load_settings()
        self._poll_queue()

    def _build_ui(self):
        # Input frame
        input_frame = ttk.LabelFrame(self, text="Input")
        input_frame.pack(fill="x", padx=10, pady=8)

        self.input_mode = tk.StringVar(value="files")
        ttk.Radiobutton(input_frame, text="Files", variable=self.input_mode, value="files", command=self._refresh_mode).grid(row=0, column=0, sticky="w", padx=6, pady=6)
        ttk.Radiobutton(input_frame, text="Folder", variable=self.input_mode, value="folder", command=self._refresh_mode).grid(row=0, column=1, sticky="w", padx=6, pady=6)

        self.btn_choose_files = ttk.Button(input_frame, text="Choose PDFs…", command=self.choose_files)
        self.btn_choose_files.grid(row=0, column=2, padx=6, pady=6)

        self.btn_choose_folder = ttk.Button(input_frame, text="Choose Folder…", command=self.choose_folder)
        self.btn_choose_folder.grid(row=0, column=3, padx=6, pady=6)

        self.lbl_selected = ttk.Label(input_frame, text="No input selected")
        self.lbl_selected.grid(row=0, column=4, sticky="w", padx=6, pady=6)

        # Output frame
        out_frame = ttk.LabelFrame(self, text="Output")
        out_frame.pack(fill="x", padx=10, pady=8)

        ttk.Label(out_frame, text="Output folder:").grid(row=0, column=0, sticky="w", padx=6, pady=6)
        self.out_dir_var = tk.StringVar(value=str(Path(DEFAULT_OUTDIR).resolve()))
        self.entry_out_dir = ttk.Entry(out_frame, textvariable=self.out_dir_var, width=60)
        self.entry_out_dir.grid(row=0, column=1, sticky="we", padx=6, pady=6)
        out_frame.columnconfigure(1, weight=1)
        ttk.Button(out_frame, text="Browse…", command=self.choose_out_dir).grid(row=0, column=2, padx=6, pady=6)

        # Options frame
        opt_frame = ttk.LabelFrame(self, text="Options")
        opt_frame.pack(fill="x", padx=10, pady=8)

        self.keep_layout = tk.BooleanVar(value=False)
        ttk.Checkbutton(opt_frame, text="Keep layout", variable=self.keep_layout).grid(row=0, column=0, sticky="w", padx=6, pady=6)

        self.max_pages_var = tk.StringVar(value="")
        ttk.Label(opt_frame, text="Max pages (blank = all):").grid(row=0, column=1, sticky="e", padx=6, pady=6)
        ttk.Entry(opt_frame, textvariable=self.max_pages_var, width=8).grid(row=0, column=2, padx=6, pady=6)

        self.ocr_enabled = tk.BooleanVar(value=False)
        self.cb_ocr = ttk.Checkbutton(opt_frame, text="Enable OCR fallback", variable=self.ocr_enabled, command=self._toggle_ocr_fields)
        self.cb_ocr.grid(row=1, column=0, sticky="w", padx=6, pady=6)

        ttk.Label(opt_frame, text="OCR lang:").grid(row=1, column=1, sticky="e", padx=6, pady=6)
        self.ocr_lang_var = tk.StringVar(value="eng")
        self.entry_lang = ttk.Entry(opt_frame, textvariable=self.ocr_lang_var, width=10)
        self.entry_lang.grid(row=1, column=2, padx=6, pady=6)

        ttk.Label(opt_frame, text="OCR DPI:").grid(row=1, column=3, sticky="e", padx=6, pady=6)
        self.ocr_dpi_var = tk.StringVar(value="300")
        self.entry_dpi = ttk.Entry(opt_frame, textvariable=self.ocr_dpi_var, width=8)
        self.entry_dpi.grid(row=1, column=4, padx=6, pady=6)

        ttk.Label(opt_frame, text="Tesseract path (optional):").grid(row=2, column=0, sticky="e", padx=6, pady=6)
        self.tess_path_var = tk.StringVar(value="")
        self.entry_tess = ttk.Entry(opt_frame, textvariable=self.tess_path_var, width=52)
        self.entry_tess.grid(row=2, column=1, columnspan=3, sticky="we", padx=6, pady=6)
        ttk.Button(opt_frame, text="Browse…", command=self.choose_tesseract).grid(row=2, column=4, padx=6, pady=6)

        # Controls frame
        ctrl_frame = ttk.Frame(self)
        ctrl_frame.pack(fill="x", padx=10, pady=8)
        self.btn_start = ttk.Button(ctrl_frame, text="Start", command=self.start_conversion)
        self.btn_start.pack(side="left", padx=4)
        self.btn_stop = ttk.Button(ctrl_frame, text="Stop", command=self.stop_conversion, state="disabled")
        self.btn_stop.pack(side="left", padx=4)
        ttk.Button(ctrl_frame, text="Open Output Folder", command=self.open_output).pack(side="right", padx=4)

        # Progress & log
        prog_frame = ttk.LabelFrame(self, text="Progress")
        prog_frame.pack(fill="both", expand=True, padx=10, pady=8)

        self.file_progress = ttk.Progressbar(prog_frame, maximum=100)
        self.file_progress.pack(fill="x", padx=8, pady=6)

        self.page_progress = ttk.Progressbar(prog_frame, maximum=100, mode="determinate")
        self.page_progress.pack(fill="x", padx=8, pady=6)

        self.lbl_status = ttk.Label(prog_frame, text="Ready.")
        self.lbl_status.pack(fill="x", padx=8, pady=6)

        self.log = ScrolledText(prog_frame, height=12, wrap="word")
        self.log.pack(fill="both", expand=True, padx=8, pady=6)

        self._refresh_mode()
        self._toggle_ocr_fields()

    def _refresh_mode(self):
        mode = self.input_mode.get()
        if mode == "files":
            self.btn_choose_files.state(["!disabled"])
            self.btn_choose_folder.state(["disabled"])
            self._update_selected_label()
        else:
            self.btn_choose_files.state(["disabled"])
            self.btn_choose_folder.state(["!disabled"])
            self._update_selected_label()

    def _toggle_ocr_fields(self):
        state = "normal" if self.ocr_enabled.get() else "disabled"
        self.entry_lang.configure(state=state)
        self.entry_dpi.configure(state=state)
        self.entry_tess.configure(state=state)

    def choose_files(self):
        paths = filedialog.askopenfilenames(title="Choose PDF files", filetypes=[("PDF files", "*.pdf")])
        if paths:
            self.files = [Path(p) for p in paths]
            self.folder_selected = None
            self._update_selected_label()

    def choose_folder(self):
        p = filedialog.askdirectory(title="Choose folder with PDFs")
        if p:
            self.folder_selected = Path(p)
            self.files = list(iter_pdfs_in_folder(self.folder_selected))
            self._update_selected_label()

    def choose_out_dir(self):
        p = filedialog.askdirectory(title="Choose output folder")
        if p:
            self.out_dir_var.set(p)

    def choose_tesseract(self):
        path = filedialog.askopenfilename(title="Locate tesseract executable",
                                          filetypes=[("Executable", "*.exe;*"), ("All files", "*.*")])
        if path:
            self.tess_path_var.set(path)

    def _update_selected_label(self):
        if self.input_mode.get() == "files":
            n = len(self.files)
            self.lbl_selected.configure(text=f"{n} file(s) selected" if n else "No input selected")
        else:
            if self.folder_selected:
                self.lbl_selected.configure(text=f"Folder: {self.folder_selected}  ({len(self.files)} PDFs found)")
            else:
                self.lbl_selected.configure(text="No folder selected")

    def start_conversion(self):
        if self.worker and self.worker.is_alive():
            return
        if not self.files:
            messagebox.showwarning("No input", "Please select files or a folder with PDFs.")
            return

        out_dir = Path(self.out_dir_var.get())
        try:
            max_pages = int(self.max_pages_var.get()) if self.max_pages_var.get().strip() else None
        except ValueError:
            messagebox.showerror("Invalid input", "Max pages must be an integer.")
            return

        try:
            dpi = int(self.ocr_dpi_var.get() or "300")
        except ValueError:
            messagebox.showerror("Invalid input", "OCR DPI must be an integer.")
            return

        self.cancel_event.clear()
        self.file_progress["value"] = 0
        self.page_progress["value"] = 0
        self.log.delete("1.0", "end")
        self.lbl_status.configure(text="Starting…")
        self.btn_start.configure(state="disabled")
        self.btn_stop.configure(state="normal")

        self._save_settings()

        self.worker = ConverterWorker(
            files=self.files,
            out_dir=out_dir,
            ocr=self.ocr_enabled.get(),
            lang=self.ocr_lang_var.get().strip() or "eng",
            keep_layout=self.keep_layout.get(),
            max_pages=max_pages,
            dpi=dpi,
            tesseract_cmd=self.tess_path_var.get().strip() or None,
            ui_queue=self.queue,
            cancel_event=self.cancel_event,
        )
        self.worker.start()

    def stop_conversion(self):
        if self.worker and self.worker.is_alive():
            self.cancel_event.set()
            self.lbl_status.configure(text="Stopping…")

    def open_output(self):
        out_dir = self.out_dir_var.get()
        if not out_dir:
            return
        p = Path(out_dir)
        p.mkdir(parents=True, exist_ok=True)
        try:
            if sys.platform.startswith("win"):
                os.startfile(str(p))
            elif sys.platform == "darwin":
                os.system(f'open "{p}"')
            else:
                os.system(f'xdg-open "{p}"')
        except Exception:
            messagebox.showinfo("Open Folder", f"Output folder: {p}")

    def _poll_queue(self):
        try:
            while True:
                item = self.queue.get_nowait()
                self._handle_queue_item(item)
        except queue.Empty:
            pass
        self.after(100, self._poll_queue)

    def _handle_queue_item(self, item):
        kind = item[0]
        if kind == "log":
            self.log.insert("end", item[1] + "\n")
            self.log.see("end")
        elif kind == "start_total":
            total = item[1]
            self.file_progress["maximum"] = total if total else 1
        elif kind == "current_file":
            name = item[1]
            self.lbl_status.configure(text=f"Processing: {name}")
            self.page_progress["value"] = 0
        elif kind == "file_progress":
            cur, tot = item[1], item[2]
            self.file_progress["value"] = cur
        elif kind == "page_progress":
            cur, tot = item[1], item[2]
            self.page_progress["maximum"] = max(tot, 1)
            self.page_progress["value"] = cur
        elif kind == "done":
            converted, total = item[1], item[2]
            self.lbl_status.configure(text=f"Done. Converted {converted}/{total} file(s).")
            self.btn_start.configure(state="normal")
            self.btn_stop.configure(state="disabled")

    def _load_settings(self):
        try:
            if SETTINGS_FILE.exists():
                data = json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
                self.out_dir_var.set(data.get("out_dir", self.out_dir_var.get()))
                self.keep_layout.set(bool(data.get("keep_layout", False)))
                self.ocr_enabled.set(bool(data.get("ocr", False)))
                self.ocr_lang_var.set(data.get("ocr_lang", "eng"))
                self.ocr_dpi_var.set(str(data.get("ocr_dpi", "300")))
                self.tess_path_var.set(data.get("tesseract_cmd", ""))
                self._toggle_ocr_fields()
        except Exception:
            pass

    def _save_settings(self):
        data = dict(
            out_dir=self.out_dir_var.get(),
            keep_layout=self.keep_layout.get(),
            ocr=self.ocr_enabled.get(),
            ocr_lang=self.ocr_lang_var.get(),
            ocr_dpi=int(self.ocr_dpi_var.get() or "300"),
            tesseract_cmd=self.tess_path_var.get(),
        )
        try:
            SETTINGS_FILE.write_text(json.dumps(data, indent=2), encoding="utf-8")
        except Exception:
            pass


def main():
    app = App()
    app.mainloop()


if __name__ == "__main__":
    main()
