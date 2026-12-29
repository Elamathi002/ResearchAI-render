import csv
from pathlib import Path
from typing import Any

from docx import Document as DocxDocument
from fpdf import FPDF
from openpyxl import Workbook


def _safe_latin(text: str) -> str:
    return text.encode("latin-1", errors="replace").decode("latin-1")


def export_report_pdf(output_path: Path, report: dict[str, Any]) -> Path:
    pdf = FPDF()
    pdf.set_auto_page_break(auto=True, margin=15)
    pdf.add_page()
    width = pdf.epw

    # Cover header
    pdf.set_font("Helvetica", "B", 18)
    pdf.set_x(pdf.l_margin)
    pdf.multi_cell(width, 9, _safe_latin(report.get("title") or "ResearchAI Academic Report"))
    pdf.ln(3)
    pdf.set_font("Helvetica", "", 11)
    pdf.set_x(pdf.l_margin)
    pdf.multi_cell(width, 7, _safe_latin(f"Topic: {report.get('topic', 'General Research')}"))
    pdf.set_x(pdf.l_margin)
    pdf.multi_cell(width, 7, _safe_latin(f"Generated: {report.get('generated_at', '')}"))
    pdf.ln(6)

    for section in report.get("sections", []):
        pdf.set_font("Helvetica", "B", 13)
        pdf.set_x(pdf.l_margin)
        pdf.multi_cell(width, 8, _safe_latin(str(section.get("heading", "Section"))))
        pdf.ln(1)
        pdf.set_font("Helvetica", "", 10)
        body = section.get("content") or ""
        if isinstance(body, list):
            for item in body:
                pdf.set_x(pdf.l_margin)
                pdf.multi_cell(width, 6, _safe_latin(f"- {item}"))
        else:
            pdf.set_x(pdf.l_margin)
            pdf.multi_cell(width, 6, _safe_latin(str(body)))
        pdf.ln(4)

    output_path.parent.mkdir(parents=True, exist_ok=True)
    pdf.output(str(output_path))
    return output_path


def export_report_docx(output_path: Path, report: dict[str, Any]) -> Path:
    doc = DocxDocument()
    doc.add_heading(report.get("title") or "ResearchAI Academic Report", level=0)
    doc.add_paragraph(f"Research Topic: {report.get('topic', '')}")
    doc.add_paragraph(f"Generated: {report.get('generated_at', '')}")

    for section in report.get("sections", []):
        doc.add_heading(str(section.get("heading", "Section")), level=1)
        body = section.get("content") or ""
        if isinstance(body, list):
            for item in body:
                doc.add_paragraph(str(item), style="List Bullet")
        else:
            doc.add_paragraph(str(body))

    output_path.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(output_path))
    return output_path


def export_table_csv(output_path: Path, rows: list[dict[str, Any]]) -> Path:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    headers: list[str] = []
    for row in rows:
        for k in row.keys():
            if k not in headers:
                headers.append(k)

    with output_path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=headers or ["item", "value"])
        writer.writeheader()
        for row in rows:
            writer.writerow({k: _stringify(row.get(k)) for k in headers})
    return output_path


def export_table_xlsx(output_path: Path, rows: list[dict[str, Any]], sheet_name: str = "ResearchData") -> Path:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    wb = Workbook()
    ws = wb.active
    ws.title = sheet_name[:31]

    headers: list[str] = []
    for row in rows:
        for k in row.keys():
            if k not in headers:
                headers.append(k)

    if headers:
        ws.append(headers)
        for row in rows:
            ws.append([_stringify(row.get(k)) for k in headers])
    else:
        ws.append(["Status"])
        ws.append(["No structured rows available"])

    wb.save(str(output_path))
    return output_path


def _stringify(val: Any) -> str:
    if val is None:
        return ""
    if isinstance(val, list):
        return "; ".join(str(x) for x in val)
    if isinstance(val, dict):
        return "; ".join(f"{k}: {v}" for k, v in val.items())
    return str(val)
