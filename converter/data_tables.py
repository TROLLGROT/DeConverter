"""Spreadsheets & structured data converter (XLSX, XLS, ODS, CSV, TSV, JSON, YAML, XML, TOML, INI, HTML, MD, PDF, TXT)."""

from __future__ import annotations

import configparser
import csv
import html as html_lib
import io
import json
import threading
import tomllib
from pathlib import Path
from typing import Any, Callable, Dict, List, Tuple

from .documents import html_to_pdf_fitz
from .media import ConversionCancelled
from .utils import unique_output_path

ProgressCallback = Callable[[int, str], None]


def _read_text(src: Path) -> str:
    raw = src.read_bytes()
    for enc in ("utf-8-sig", "utf-8", "cp1251", "utf-16", "latin-1"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


def _load_table(src: Path, ext: str) -> Tuple[List[str], List[List[Any]]]:
    """Load spreadsheet/tabular file into (headers, rows)."""
    ext = ext.lower().lstrip(".")

    if ext in ("csv", "tsv"):
        text = _read_text(src)
        delim = "\t" if ext == "tsv" else ","
        if ext == "csv":
            try:
                dialect = csv.Sniffer().sniff(text[:4096], delimiters=",;\t|")
                delim = dialect.delimiter
            except Exception:
                delim = ";" if text.count(";") > text.count(",") else ","
        reader = list(csv.reader(io.StringIO(text), delimiter=delim))
        if not reader:
            return [], []
        return [str(c) for c in reader[0]], reader[1:]

    if ext == "xlsx":
        import openpyxl

        wb = openpyxl.load_workbook(src, data_only=True, read_only=True)
        try:
            ws = wb.active
            all_rows = [
                ["" if cell is None else cell for cell in row]
                for row in ws.iter_rows(values_only=True)
            ]
        finally:
            wb.close()
        if not all_rows:
            return [], []
        return [str(c) for c in all_rows[0]], all_rows[1:]

    if ext == "xls":
        import xlrd

        wb = xlrd.open_workbook(str(src))
        sh = wb.sheet_by_index(0)
        all_rows = [[sh.cell_value(r, c) for c in range(sh.ncols)] for r in range(sh.nrows)]
        if not all_rows:
            return [], []
        return [str(c) for c in all_rows[0]], all_rows[1:]

    if ext == "ods":
        from odf import teletype
        from odf.opendocument import load as load_ods
        from odf.table import Table, TableCell, TableRow

        doc = load_ods(str(src))
        tables = doc.getElementsByType(Table)
        if not tables:
            return [], []
        all_rows: List[List[str]] = []
        for tr in tables[0].getElementsByType(TableRow):
            row_vals: List[str] = []
            for tc in tr.getElementsByType(TableCell):
                rep = int(tc.getAttribute("numbercolumnsrepeated") or 1)
                val = teletype.extractText(tc)
                if rep > 50 and not val:
                    continue
                row_vals.extend([val] * min(rep, 200))
            while row_vals and row_vals[-1] == "":
                row_vals.pop()
            if row_vals:
                all_rows.append(row_vals)
        if not all_rows:
            return [], []
        return all_rows[0], all_rows[1:]

    raise RuntimeError(f"Неподдерживаемый табличный формат: {ext}")


def _table_to_records(headers: List[str], rows: List[List[Any]]) -> List[Dict[str, Any]]:
    clean_headers = [h if h else f"col_{i + 1}" for i, h in enumerate(headers)]
    records: List[Dict[str, Any]] = []
    for row in rows:
        rec = {}
        for i, h in enumerate(clean_headers):
            rec[h] = row[i] if i < len(row) else ""
        records.append(rec)
    return records


def _data_to_table(data: Any) -> Tuple[List[str], List[List[Any]]]:
    """Flatten arbitrary JSON/YAML/XML/TOML structure into tabular headers & rows."""
    if isinstance(data, list) and data and all(isinstance(x, dict) for x in data):
        headers: List[str] = []
        for item in data:
            for k in item.keys():
                ks = str(k)
                if ks not in headers:
                    headers.append(ks)
        rows = [
            [
                json.dumps(item.get(h, ""), ensure_ascii=False)
                if isinstance(item.get(h), (dict, list))
                else item.get(h, "")
                for h in headers
            ]
            for item in data
        ]
        return headers, rows

    if isinstance(data, dict):
        # If single key wraps a list of dicts (common in XML)
        if len(data) == 1:
            only_val = next(iter(data.values()))
            if isinstance(only_val, list) and only_val and isinstance(only_val[0], dict):
                return _data_to_table(only_val)
            if isinstance(only_val, dict) and len(only_val) == 1:
                inner = next(iter(only_val.values()))
                if isinstance(inner, list) and inner and isinstance(inner[0], dict):
                    return _data_to_table(inner)
        headers = ["Key", "Value"]
        rows = [
            [
                str(k),
                json.dumps(v, ensure_ascii=False) if isinstance(v, (dict, list)) else v,
            ]
            for k, v in data.items()
        ]
        return headers, rows

    if isinstance(data, list):
        return ["Value"], [[x] for x in data]

    return ["Value"], [[data]]


def _load_structured_data(src: Path, ext: str) -> Any:
    ext = ext.lower().lstrip(".")
    text = _read_text(src)

    if ext == "json":
        return json.loads(text)
    if ext in ("yaml", "yml"):
        import yaml

        return yaml.safe_load(text)
    if ext == "xml":
        import xmltodict

        return xmltodict.parse(text)
    if ext == "toml":
        return tomllib.loads(text)
    if ext in ("ini", "cfg"):
        cp = configparser.ConfigParser()
        cp.read_string(text)
        result: Dict[str, Any] = {}
        if cp.defaults():
            result["DEFAULT"] = dict(cp.defaults())
        for sec in cp.sections():
            result[sec] = dict(cp.items(sec))
        return result
    raise RuntimeError(f"Неподдерживаемый формат данных: {ext}")


def _table_to_html(headers: List[str], rows: List[List[Any]]) -> str:
    parts = ["<table><thead><tr>"]
    for h in headers:
        parts.append(f"<th>{html_lib.escape(str(h))}</th>")
    parts.append("</tr></thead><tbody>")
    for row in rows:
        parts.append("<tr>")
        for i in range(len(headers)):
            val = row[i] if i < len(row) else ""
            parts.append(f"<td>{html_lib.escape(str(val))}</td>")
        parts.append("</tr>")
    parts.append("</tbody></table>")
    return "".join(parts)


def _table_to_markdown(headers: List[str], rows: List[List[Any]]) -> str:
    if not headers:
        return ""
    esc = lambda v: str(v).replace("|", "\\|").replace("\n", " ")
    lines = [
        "| " + " | ".join(esc(h) for h in headers) + " |",
        "| " + " | ".join("---" for _ in headers) + " |",
    ]
    for row in rows:
        vals = [esc(row[i] if i < len(row) else "") for i in range(len(headers))]
        lines.append("| " + " | ".join(vals) + " |")
    return "\n".join(lines) + "\n"


def _save_table_ods(headers: List[str], rows: List[List[Any]], dst: Path) -> None:
    from odf.opendocument import OpenDocumentSpreadsheet
    from odf.table import Table, TableCell, TableRow
    from odf.text import P

    doc = OpenDocumentSpreadsheet()
    table = Table(name="Sheet1")
    for row in ([headers] if headers else []) + rows:
        tr = TableRow()
        for val in row:
            tc = TableCell()
            tc.addElement(P(text=str(val)))
            tr.addElement(tc)
        table.addElement(tr)
    doc.spreadsheet.addElement(table)
    doc.save(str(dst))


def _sanitize_for_toml(obj: Any) -> Any:
    """TOML requires top-level dict and does not allow None values."""
    if isinstance(obj, dict):
        return {str(k): _sanitize_for_toml(v) for k, v in obj.items() if v is not None}
    if isinstance(obj, list):
        return [_sanitize_for_toml(x) for x in obj if x is not None]
    if obj is None:
        return ""
    if isinstance(obj, (str, int, float, bool)):
        return obj
    return str(obj)


def convert_data_or_table(
    src: Path,
    src_ext: str,
    category: str,
    output_dir: Path,
    stem: str,
    target_ext: str,
    progress_cb: ProgressCallback,
    cancel_event: threading.Event,
) -> Path:
    """Convert between spreadsheets (XLSX/XLS/ODS/CSV/TSV) and structured data (JSON/YAML/XML/TOML/INI/HTML/MD/PDF/TXT)."""
    in_ext = src_ext.lower().lstrip(".")
    out_ext = target_ext.lower().lstrip(".")

    progress_cb(15, f"Чтение {in_ext.upper()}…")
    if cancel_event.is_set():
        raise ConversionCancelled("Конвертация отменена.")

    is_table_in = category == "spreadsheet" or in_ext in ("xlsx", "xls", "ods", "csv", "tsv")
    headers: List[str] = []
    rows: List[List[Any]] = []
    data: Any = None

    if is_table_in:
        headers, rows = _load_table(src, in_ext)
        data = _table_to_records(headers, rows)
    else:
        data = _load_structured_data(src, in_ext)
        headers, rows = _data_to_table(data)

    if cancel_event.is_set():
        raise ConversionCancelled("Конвертация отменена.")

    progress_cb(55, f"Запись {out_ext.upper()}…")
    dst = unique_output_path(output_dir, stem, out_ext)

    if out_ext == "xlsx":
        import openpyxl

        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = "Data"
        if headers:
            ws.append(headers)
        total = max(1, len(rows))
        for idx, r in enumerate(rows):
            ws.append([str(c) if isinstance(c, (dict, list)) else c for c in r])
            if idx % 200 == 0:
                pct = 55 + int((idx + 1) / total * 40)
                progress_cb(pct, f"Запись строк {idx + 1}/{total}…")
        wb.save(dst)

    elif out_ext in ("csv", "tsv"):
        delim = "\t" if out_ext == "tsv" else ","
        with dst.open("w", encoding="utf-8-sig", newline="") as f:
            writer = csv.writer(f, delimiter=delim)
            if headers:
                writer.writerow(headers)
            writer.writerows(rows)

    elif out_ext == "ods":
        _save_table_ods(headers, rows, dst)

    elif out_ext == "json":
        dst.write_text(json.dumps(data, ensure_ascii=False, indent=2, default=str), encoding="utf-8")

    elif out_ext in ("yaml", "yml"):
        import yaml

        dst.write_text(
            yaml.safe_dump(data, allow_unicode=True, sort_keys=False, default_flow_style=False),
            encoding="utf-8",
        )

    elif out_ext == "xml":
        import xmltodict

        if isinstance(data, dict) and len(data) == 1:
            xml_obj = data
        elif isinstance(data, list):
            xml_obj = {"root": {"item": data}}
        else:
            xml_obj = {"root": data}
        xml_str = xmltodict.unparse(xml_obj, pretty=True)
        dst.write_text(xml_str, encoding="utf-8")

    elif out_ext == "toml":
        import tomli_w

        clean = _sanitize_for_toml(data)
        if not isinstance(clean, dict):
            clean = {"items": clean}
        dst.write_text(tomli_w.dumps(clean), encoding="utf-8")

    elif out_ext == "ini":
        cp = configparser.ConfigParser()
        if isinstance(data, dict):
            for k, v in data.items():
                if isinstance(v, dict):
                    cp[str(k)] = {str(ik): str(iv) for ik, iv in v.items()}
                else:
                    if "DEFAULT" not in cp:
                        cp["DEFAULT"] = {}
                    cp["DEFAULT"][str(k)] = str(v)
        else:
            cp["DATA"] = {"value": json.dumps(data, ensure_ascii=False, default=str)}
        with dst.open("w", encoding="utf-8") as f:
            cp.write(f)

    elif out_ext == "html":
        tbl_html = _table_to_html(headers, rows)
        full = (
            '<!DOCTYPE html><html><head><meta charset="utf-8">'
            f"<title>{html_lib.escape(stem)}</title>"
            "<style>body{font-family:Segoe UI,sans-serif;padding:20px;}"
            "table{border-collapse:collapse;width:100%;}"
            "th,td{border:1px solid #ccc;padding:6px 10px;text-align:left;}"
            "th{background:#f1f5f9;}</style></head><body>"
            f"{tbl_html}</body></html>"
        )
        dst.write_text(full, encoding="utf-8")

    elif out_ext == "md":
        dst.write_text(_table_to_markdown(headers, rows), encoding="utf-8")

    elif out_ext == "pdf":
        tbl_html = f"<h1>{html_lib.escape(stem)}</h1>" + _table_to_html(headers, rows)
        html_to_pdf_fitz(tbl_html, dst, title=stem)

    elif out_ext == "txt":
        if is_table_in:
            lines = ["\t".join(str(h) for h in headers)]
            lines.extend("\t".join(str(c) for c in r) for r in rows)
            dst.write_text("\n".join(lines) + "\n", encoding="utf-8")
        else:
            dst.write_text(json.dumps(data, ensure_ascii=False, indent=2, default=str), encoding="utf-8")

    else:
        raise RuntimeError(f"Конвертация {in_ext} → {out_ext} не поддерживается.")

    progress_cb(100, "Готово")
    return dst
