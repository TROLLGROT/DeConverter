"""Offline document & ebook converter (PDF, DOCX, DOC, ODT, RTF, PPTX, MD, HTML, TXT, EPUB, FB2, MOBI, XPS, CBZ)."""

from __future__ import annotations

import html as html_lib
import os
import re
import sys
import tempfile
import threading
from pathlib import Path
from typing import Callable, List, Optional

from PIL import Image

from .media import ConversionCancelled
from .utils import unique_output_dir, unique_output_path

ProgressCallback = Callable[[int, str], None]

try:
    import pillow_heif

    pillow_heif.register_heif_opener()
    if hasattr(pillow_heif, "register_avif_opener"):
        pillow_heif.register_avif_opener()
except Exception:
    pass


def _find_cyrillic_font_dir_and_files() -> tuple[Optional[Path], str, str]:
    """Locate Windows fonts directory and a clean Unicode/Cyrillic TTF pair."""
    win_fonts = Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts"
    candidates = [
        ("segoeui.ttf", "segoeuib.ttf"),
        ("arial.ttf", "arialbd.ttf"),
        ("calibri.ttf", "calibrib.ttf"),
        ("tahoma.ttf", "tahomabd.ttf"),
    ]
    if win_fonts.is_dir():
        for reg, bold in candidates:
            if (win_fonts / reg).is_file():
                b = bold if (win_fonts / bold).is_file() else reg
                return win_fonts, reg, b
    return None, "", ""


def html_to_pdf_fitz(html_body: str, dst: Path, title: str = "") -> None:
    """Render HTML with full Cyrillic support to a crisp vector PDF offline using PyMuPDF Story."""
    import pymupdf as fitz

    fonts_dir, reg_font, bold_font = _find_cyrillic_font_dir_and_files()
    font_css = ""
    if fonts_dir and reg_font:
        font_css = f"""
        @font-face {{
            font-family: "DocFont";
            src: url("{reg_font}");
            font-weight: normal;
        }}
        @font-face {{
            font-family: "DocFont";
            src: url("{bold_font}");
            font-weight: bold;
        }}
        """

    full_html = f"""<!DOCTYPE html>
<html>
<head>
<meta charset="utf-8">
<title>{html_lib.escape(title)}</title>
<style>
{font_css}
body {{
    font-family: "DocFont", sans-serif;
    font-size: 11pt;
    line-height: 1.45;
    color: #111827;
}}
h1 {{ font-size: 18pt; margin: 12pt 0 6pt 0; color: #0f172a; }}
h2 {{ font-size: 15pt; margin: 10pt 0 5pt 0; color: #1e293b; }}
h3 {{ font-size: 13pt; margin: 8pt 0 4pt 0; color: #334155; }}
p {{ margin: 0 0 7pt 0; }}
pre, code {{
    font-family: "DocFont", monospace;
    background-color: #f3f4f6;
    font-size: 9.5pt;
}}
pre {{ padding: 6pt; white-space: pre-wrap; }}
table {{
    border-collapse: collapse;
    width: 100%;
    margin: 8pt 0;
    font-size: 9.5pt;
}}
th, td {{
    border: 0.75pt solid #cbd5e1;
    padding: 4pt 6pt;
    text-align: left;
    vertical-align: top;
}}
th {{ background-color: #e2e8f0; font-weight: bold; }}
blockquote {{
    border-left: 2.5pt solid #6366f1;
    padding-left: 8pt;
    color: #475569;
    margin: 6pt 0;
}}
</style>
</head>
<body>
{html_body}
</body>
</html>"""

    archive = fitz.Archive(str(fonts_dir)) if fonts_dir else None
    story = fitz.Story(html=full_html, archive=archive)
    mediabox = fitz.paper_rect("a4")
    where = mediabox + (42, 42, -42, -42)

    writer = fitz.DocumentWriter(str(dst))
    try:
        more = True
        page_guard = 0
        while more and page_guard < 5000:
            page_guard += 1
            dev = writer.begin_page(mediabox)
            more, _ = story.place(where)
            story.draw(dev)
            writer.end_page()
    finally:
        writer.close()


def _text_to_rtf(text: str) -> str:
    """Encode Unicode text (including Russian Cyrillic) into valid RTF."""
    parts = [r"{\rtf1\ansi\ansicpg1251\deff0{\fonttbl{\f0 Segoe UI;}}\fs22 "]
    for ch in text:
        code = ord(ch)
        if ch == "\\":
            parts.append(r"\\")
        elif ch == "{":
            parts.append(r"\{")
        elif ch == "}":
            parts.append(r"\}")
        elif ch == "\r":
            continue
        elif ch == "\n":
            parts.append(r"\par" + "\n")
        elif ch == "\t":
            parts.append(r"\tab ")
        elif 32 <= code < 127:
            parts.append(ch)
        else:
            # Signed 16-bit for RTF \uN?
            signed = code if code < 32768 else code - 65536
            parts.append(f"\\u{signed}?")
    parts.append("}")
    return "".join(parts)


def _text_to_odt(text: str, dst: Path) -> None:
    """Create a valid OpenDocument Text (.odt) file from plain text."""
    from odf.opendocument import OpenDocumentText
    from odf.text import P

    doc = OpenDocumentText()
    for line in text.splitlines():
        doc.text.addElement(P(text=line))
    doc.save(str(dst))


def _html_to_docx(html_body: str, dst: Path) -> None:
    """Convert structured HTML into a clean DOCX document."""
    from bs4 import BeautifulSoup
    from docx import Document

    soup = BeautifulSoup(html_body, "html.parser")
    body = soup.body or soup
    doc = Document()

    def _add_block(node):
        if getattr(node, "name", None) is None:
            txt = str(node).strip()
            if txt:
                doc.add_paragraph(txt)
            return
        name = node.name.lower()
        if name in ("h1", "h2", "h3", "h4", "h5", "h6"):
            level = min(int(name[1]), 4)
            doc.add_heading(node.get_text(" ", strip=True), level=level)
        elif name == "p":
            txt = node.get_text(" ", strip=True)
            if txt:
                doc.add_paragraph(txt)
        elif name in ("ul", "ol"):
            style = "List Bullet" if name == "ul" else "List Number"
            for li in node.find_all("li", recursive=False):
                doc.add_paragraph(li.get_text(" ", strip=True), style=style)
        elif name == "table":
            rows = node.find_all("tr")
            if rows:
                cols = max(len(r.find_all(["th", "td"])) for r in rows)
                if cols > 0:
                    tbl = doc.add_table(rows=len(rows), cols=cols)
                    tbl.style = "Table Grid"
                    for r_idx, tr in enumerate(rows):
                        cells = tr.find_all(["th", "td"])
                        for c_idx, cell in enumerate(cells):
                            tbl.cell(r_idx, c_idx).text = cell.get_text(" ", strip=True)
        elif name == "pre":
            doc.add_paragraph(node.get_text())
        elif name in ("div", "section", "article", "main", "blockquote", "body"):
            for child in node.children:
                _add_block(child)
        else:
            txt = node.get_text(" ", strip=True)
            if txt:
                doc.add_paragraph(txt)

    for child in body.children:
        _add_block(child)

    if not doc.paragraphs and not doc.tables:
        plain = soup.get_text("\n")
        for line in plain.splitlines():
            doc.add_paragraph(line)

    doc.save(str(dst))


def _pdf_to_docx(
    src: Path,
    dst: Path,
    progress_cb: ProgressCallback,
    cancel_event: threading.Event,
) -> None:
    """Convert PDF to DOCX offline with real page-by-page progress via pdf2docx."""
    from docx import Document as DocxDocument
    from pdf2docx import Converter

    cv = Converter(str(src))
    try:
        settings = cv.default_settings
        progress_cb(5, "Открытие PDF…")
        cv.load_pages()
        if cancel_event.is_set():
            raise ConversionCancelled("Конвертация отменена.")

        progress_cb(15, "Анализ структуры PDF…")
        cv.parse_document(**settings)
        if cancel_event.is_set():
            raise ConversionCancelled("Конвертация отменена.")

        pages = [p for p in cv.pages if not p.skip_parsing]
        total = max(1, len(pages))

        for idx, page in enumerate(pages, start=1):
            if cancel_event.is_set():
                raise ConversionCancelled("Конвертация отменена.")
            pct = 15 + int(idx / total * 55)
            progress_cb(pct, f"Разбор страницы {idx} из {total}…")
            page.parse(**settings)

        parsed_pages = [p for p in cv.pages if p.finalized]
        docx_file = DocxDocument()
        p_total = max(1, len(parsed_pages))
        for idx, page in enumerate(parsed_pages, start=1):
            if cancel_event.is_set():
                raise ConversionCancelled("Конвертация отменена.")
            pct = 70 + int(idx / p_total * 24)
            progress_cb(pct, f"Сборка DOCX: стр. {idx} из {p_total}…")
            page.make_docx(docx_file)

        progress_cb(96, "Сохранение DOCX…")
        docx_file.save(str(dst))
    finally:
        try:
            cv.close()
        except Exception:
            pass


def _convert_fitz_document(
    src: Path,
    output_dir: Path,
    stem: str,
    target_ext: str,
    progress_cb: ProgressCallback,
    cancel_event: threading.Event,
) -> Path:
    """Convert PDF / EPUB / FB2 / MOBI / XPS / CBZ using PyMuPDF (and pdf2docx for DOCX)."""
    import pymupdf as fitz

    ext = target_ext.lower().lstrip(".")
    src_ext = src.suffix.lower().lstrip(".")

    if ext == "docx":
        dst = unique_output_path(output_dir, stem, "docx")
        if src_ext == "pdf":
            _pdf_to_docx(src, dst, progress_cb, cancel_event)
            progress_cb(100, "Готово")
            return dst
        # Ebook -> temp PDF -> DOCX
        progress_cb(10, "Преобразование книги в PDF…")
        doc = fitz.open(str(src))
        try:
            pdf_bytes = doc.convert_to_pdf()
        finally:
            doc.close()
        with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as tf:
            tf.write(pdf_bytes)
            tmp_pdf = Path(tf.name)
        try:
            _pdf_to_docx(tmp_pdf, dst, progress_cb, cancel_event)
            progress_cb(100, "Готово")
            return dst
        finally:
            try:
                tmp_pdf.unlink()
            except OSError:
                pass

    doc = fitz.open(str(src))
    try:
        total = max(1, doc.page_count)
        progress_cb(5, f"Страниц: {total}…")

        if ext == "pdf":
            dst = unique_output_path(output_dir, stem, "pdf")
            if src_ext == "pdf":
                doc.save(str(dst), deflate=True, garbage=3)
            else:
                pdf_bytes = doc.convert_to_pdf()
                dst.write_bytes(pdf_bytes)
            progress_cb(100, "Готово")
            return dst

        if ext in ("txt", "md"):
            dst = unique_output_path(output_dir, stem, ext)
            chunks: List[str] = []
            for idx, page in enumerate(doc):
                if cancel_event.is_set():
                    raise ConversionCancelled("Конвертация отменена.")
                pct = 5 + int((idx + 1) / total * 90)
                progress_cb(pct, f"Извлечение текста: стр. {idx + 1}/{total}…")
                page_text = page.get_text("text")
                if ext == "md" and total > 1:
                    chunks.append(f"<!-- Страница {idx + 1} -->\n\n{page_text}")
                else:
                    chunks.append(page_text)
            dst.write_text("\n\n".join(chunks), encoding="utf-8")
            progress_cb(100, "Готово")
            return dst

        if ext == "html":
            dst = unique_output_path(output_dir, stem, "html")
            parts = [
                '<!DOCTYPE html><html><head><meta charset="utf-8">'
                f"<title>{html_lib.escape(stem)}</title></head><body>"
            ]
            for idx, page in enumerate(doc):
                if cancel_event.is_set():
                    raise ConversionCancelled("Конвертация отменена.")
                pct = 5 + int((idx + 1) / total * 90)
                progress_cb(pct, f"Экспорт HTML: стр. {idx + 1}/{total}…")
                parts.append(f'<div class="page" data-page="{idx + 1}">')
                parts.append(page.get_text("html"))
                parts.append("</div><hr/>")
            parts.append("</body></html>")
            dst.write_text("\n".join(parts), encoding="utf-8")
            progress_cb(100, "Готово")
            return dst

        if ext == "svg":
            if total == 1:
                dst = unique_output_path(output_dir, stem, "svg")
                dst.write_text(doc[0].get_svg_image(), encoding="utf-8")
                progress_cb(100, "Готово")
                return dst
            out_folder = unique_output_dir(output_dir, f"{stem}_svg")
            out_folder.mkdir(parents=True, exist_ok=True)
            for idx, page in enumerate(doc):
                if cancel_event.is_set():
                    raise ConversionCancelled("Конвертация отменена.")
                pct = 5 + int((idx + 1) / total * 90)
                progress_cb(pct, f"Экспорт SVG: стр. {idx + 1}/{total}…")
                (out_folder / f"page_{idx + 1:03d}.svg").write_text(
                    page.get_svg_image(), encoding="utf-8"
                )
            progress_cb(100, f"Готово ({total} стр.)")
            return out_folder

        # Raster image outputs: png, jpg, webp, tiff, bmp, avif
        if ext in ("tiff", "tif"):
            dst = unique_output_path(output_dir, stem, "tiff")
            pil_pages: List[Image.Image] = []
            mat = fitz.Matrix(2.0, 2.0)
            for idx, page in enumerate(doc):
                if cancel_event.is_set():
                    raise ConversionCancelled("Конвертация отменена.")
                pct = 5 + int((idx + 1) / total * 85)
                progress_cb(pct, f"Рендер страницы {idx + 1}/{total}…")
                pix = page.get_pixmap(matrix=mat, alpha=False)
                pil_pages.append(Image.frombytes("RGB", (pix.width, pix.height), pix.samples))
            progress_cb(94, "Сохранение многостраничного TIFF…")
            if len(pil_pages) == 1:
                pil_pages[0].save(dst, format="TIFF", compression="tiff_deflate")
            else:
                pil_pages[0].save(
                    dst,
                    format="TIFF",
                    save_all=True,
                    append_images=pil_pages[1:],
                    compression="tiff_deflate",
                )
            progress_cb(100, "Готово")
            return dst

        # Other raster formats
        mat = fitz.Matrix(2.0, 2.0)
        fmt_map = {"png": "PNG", "jpg": "JPEG", "jpeg": "JPEG", "webp": "WEBP", "bmp": "BMP", "avif": "AVIF"}
        pil_fmt = fmt_map.get(ext, "PNG")

        if total == 1:
            dst = unique_output_path(output_dir, stem, ext)
            progress_cb(40, "Рендер страницы…")
            pix = doc[0].get_pixmap(matrix=mat, alpha=False)
            im = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
            progress_cb(80, f"Сохранение {ext.upper()}…")
            im.save(dst, format=pil_fmt)
            progress_cb(100, "Готово")
            return dst

        out_folder = unique_output_dir(output_dir, f"{stem}_{ext}")
        out_folder.mkdir(parents=True, exist_ok=True)
        for idx, page in enumerate(doc):
            if cancel_event.is_set():
                raise ConversionCancelled("Конвертация отменена.")
            pct = 5 + int((idx + 1) / total * 92)
            progress_cb(pct, f"Рендер стр. {idx + 1}/{total}…")
            pix = page.get_pixmap(matrix=mat, alpha=False)
            im = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
            im.save(out_folder / f"page_{idx + 1:03d}.{ext}", format=pil_fmt)
        progress_cb(100, f"Готово ({total} стр.)")
        return out_folder
    finally:
        doc.close()


def _docx_to_html_and_text(src: Path) -> tuple[str, str]:
    """Read DOCX into clean HTML body and plain text."""
    from docx import Document

    doc = Document(str(src))
    html_parts: List[str] = []
    text_parts: List[str] = []

    for para in doc.paragraphs:
        raw = para.text
        style_name = (para.style.name or "").lower() if para.style else ""
        text_parts.append(raw)
        if not raw.strip():
            continue
        escaped = html_lib.escape(raw)
        if "heading 1" in style_name or style_name == "title":
            html_parts.append(f"<h1>{escaped}</h1>")
        elif "heading 2" in style_name:
            html_parts.append(f"<h2>{escaped}</h2>")
        elif "heading 3" in style_name:
            html_parts.append(f"<h3>{escaped}</h3>")
        else:
            # Preserve inline bold/italic runs
            run_html: List[str] = []
            for run in para.runs:
                rtxt = html_lib.escape(run.text)
                if not rtxt:
                    continue
                if run.bold:
                    rtxt = f"<strong>{rtxt}</strong>"
                if run.italic:
                    rtxt = f"<em>{rtxt}</em>"
                run_html.append(rtxt)
            html_parts.append(f"<p>{''.join(run_html) or escaped}</p>")

    for tbl in doc.tables:
        html_parts.append("<table>")
        for r_idx, row in enumerate(tbl.rows):
            html_parts.append("<tr>")
            row_cells = []
            for cell in row.cells:
                ctxt = cell.text.strip()
                row_cells.append(ctxt)
                tag = "th" if r_idx == 0 else "td"
                html_parts.append(f"<{tag}>{html_lib.escape(ctxt)}</{tag}>")
            html_parts.append("</tr>")
            text_parts.append("\t".join(row_cells))
        html_parts.append("</table>")

    return "\n".join(html_parts), "\n".join(text_parts)


def _odt_to_html_and_text(src: Path) -> tuple[str, str]:
    """Read ODT into clean HTML body and plain text."""
    from odf import teletype
    from odf.opendocument import load as load_odt
    from odf.text import H, P

    doc = load_odt(str(src))
    html_parts: List[str] = []
    text_parts: List[str] = []

    for elem in doc.text.childNodes:
        tag = getattr(elem, "qname", (None, ""))[1]
        txt = teletype.extractText(elem)
        if txt.strip():
            text_parts.append(txt)
            esc = html_lib.escape(txt)
            if tag == "h":
                html_parts.append(f"<h2>{esc}</h2>")
            else:
                html_parts.append(f"<p>{esc}</p>")

    if not text_parts:
        for p in doc.getElementsByType(P):
            t = teletype.extractText(p)
            text_parts.append(t)
            html_parts.append(f"<p>{html_lib.escape(t)}</p>")
        for h in doc.getElementsByType(H):
            t = teletype.extractText(h)
            text_parts.append(t)
            html_parts.append(f"<h2>{html_lib.escape(t)}</h2>")

    return "\n".join(html_parts), "\n".join(text_parts)


def _pptx_to_html_and_text(src: Path) -> tuple[str, str]:
    """Extract slides from PPTX into structured HTML and plain text."""
    from pptx import Presentation

    prs = Presentation(str(src))
    html_parts: List[str] = []
    text_parts: List[str] = []

    for idx, slide in enumerate(prs.slides, start=1):
        html_parts.append(f"<h2>Слайд {idx}</h2>")
        text_parts.append(f"=== Слайд {idx} ===")
        for shape in slide.shapes:
            if shape.has_text_frame:
                for para in shape.text_frame.paragraphs:
                    txt = para.text.strip()
                    if txt:
                        html_parts.append(f"<p>{html_lib.escape(txt)}</p>")
                        text_parts.append(txt)
            if shape.has_table:
                html_parts.append("<table>")
                for r_idx, row in enumerate(shape.table.rows):
                    html_parts.append("<tr>")
                    cells = []
                    for cell in row.cells:
                        c = cell.text.strip()
                        cells.append(c)
                        tag = "th" if r_idx == 0 else "td"
                        html_parts.append(f"<{tag}>{html_lib.escape(c)}</{tag}>")
                    html_parts.append("</tr>")
                    text_parts.append("\t".join(cells))
                html_parts.append("</table>")
        html_parts.append("<hr/>")
        text_parts.append("")

    return "\n".join(html_parts), "\n".join(text_parts)


def _convert_doc_via_word_com(src: Path, dst: Path, target_ext: str) -> bool:
    """Use installed Microsoft Word COM automation for legacy .doc files (Windows only)."""
    if sys.platform != "win32":
        return False
    try:
        import pythoncom
        import win32com.client
    except ImportError:
        return False

    wd_format_map = {
        "docx": 16,  # wdFormatDocumentDefault
        "pdf": 17,   # wdFormatPDF
        "rtf": 6,    # wdFormatRTF
        "txt": 7,    # wdFormatUnicodeText
        "html": 8,   # wdFormatHTML
    }
    fmt_code = wd_format_map.get(target_ext)
    if fmt_code is None:
        return False

    pythoncom.CoInitialize()
    word = None
    doc = None
    try:
        word = win32com.client.DispatchEx("Word.Application")
        word.Visible = False
        word.DisplayAlerts = 0
        doc = word.Documents.Open(str(src.resolve()), ReadOnly=True)
        doc.SaveAs2(str(dst.resolve()), FileFormat=fmt_code)
        return True
    except Exception:
        return False
    finally:
        try:
            if doc is not None:
                doc.Close(False)
        except Exception:
            pass
        try:
            if word is not None:
                word.Quit()
        except Exception:
            pass
        pythoncom.CoUninitialize()


def _read_text_with_fallback(src: Path) -> str:
    """Read text file supporting UTF-8, UTF-8-BOM, CP1251 (Russian Windows), and UTF-16."""
    raw = src.read_bytes()
    for enc in ("utf-8-sig", "utf-8", "cp1251", "utf-16", "latin-1"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


def convert_document(
    src: Path,
    src_ext: str,
    output_dir: Path,
    stem: str,
    target_ext: str,
    progress_cb: ProgressCallback,
    cancel_event: threading.Event,
) -> Path:
    """Convert any document or ebook format offline."""
    in_ext = src_ext.lower().lstrip(".")
    out_ext = target_ext.lower().lstrip(".")

    # PDF & E-books handled natively by PyMuPDF + pdf2docx
    if in_ext in ("pdf", "epub", "fb2", "mobi", "xps", "cbz"):
        return _convert_fitz_document(src, output_dir, stem, out_ext, progress_cb, cancel_event)

    # Legacy .doc via MS Word COM if installed
    if in_ext == "doc":
        progress_cb(20, "Конвертация .DOC через Microsoft Word…")
        dst = unique_output_path(output_dir, stem, out_ext)
        if _convert_doc_via_word_com(src, dst, out_ext):
            progress_cb(100, "Готово")
            return dst
        raise RuntimeError(
            "Для конвертации устаревшего формата .doc требуется Microsoft Word (Word COM недоступен)."
        )

    progress_cb(15, f"Чтение {in_ext.upper()}…")
    if cancel_event.is_set():
        raise ConversionCancelled("Конвертация отменена.")

    html_body = ""
    plain_text = ""

    if in_ext == "docx":
        html_body, plain_text = _docx_to_html_and_text(src)
    elif in_ext == "odt":
        html_body, plain_text = _odt_to_html_and_text(src)
    elif in_ext == "pptx":
        html_body, plain_text = _pptx_to_html_and_text(src)
    elif in_ext == "rtf":
        from striprtf.striprtf import rtf_to_text

        plain_text = rtf_to_text(_read_text_with_fallback(src))
        html_body = "\n".join(
            f"<p>{html_lib.escape(line)}</p>" for line in plain_text.splitlines() if line.strip()
        )
    elif in_ext in ("md", "markdown"):
        import markdown

        plain_text = _read_text_with_fallback(src)
        html_body = markdown.markdown(plain_text, extensions=["tables", "fenced_code"])
    elif in_ext in ("html", "htm", "xhtml"):
        from bs4 import BeautifulSoup

        raw_html = _read_text_with_fallback(src)
        soup = BeautifulSoup(raw_html, "html.parser")
        html_body = str(soup.body) if soup.body else raw_html
        plain_text = soup.get_text("\n")
    else:
        # txt, log, generic text
        plain_text = _read_text_with_fallback(src)
        html_body = "\n".join(
            f"<p>{html_lib.escape(line)}</p>" if line.strip() else "<br/>"
            for line in plain_text.splitlines()
        )

    if cancel_event.is_set():
        raise ConversionCancelled("Конвертация отменена.")

    progress_cb(55, f"Запись {out_ext.upper()}…")
    dst = unique_output_path(output_dir, stem, out_ext)

    if out_ext == "pdf":
        html_to_pdf_fitz(html_body, dst, title=stem)

    elif out_ext == "docx":
        _html_to_docx(html_body, dst)

    elif out_ext == "txt":
        dst.write_text(plain_text, encoding="utf-8")

    elif out_ext == "html":
        doc_html = (
            '<!DOCTYPE html><html><head><meta charset="utf-8">'
            f"<title>{html_lib.escape(stem)}</title></head><body>\n"
            f"{html_body}\n</body></html>"
        )
        dst.write_text(doc_html, encoding="utf-8")

    elif out_ext == "md":
        import html2text

        h2t = html2text.HTML2Text()
        h2t.body_width = 0
        md_text = h2t.handle(html_body) if html_body else plain_text
        # Clean excessive blank lines
        md_text = re.sub(r"\n{3,}", "\n\n", md_text).strip() + "\n"
        dst.write_text(md_text, encoding="utf-8")

    elif out_ext == "rtf":
        dst.write_text(_text_to_rtf(plain_text), encoding="utf-8")

    elif out_ext == "odt":
        _text_to_odt(plain_text, dst)

    else:
        raise RuntimeError(f"Конвертация {in_ext} → {out_ext} не поддерживается.")

    progress_cb(100, "Готово")
    return dst
