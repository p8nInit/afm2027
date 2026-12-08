"""
Download formats for contact lists: a tidy Excel workbook and a printable PDF.
Both take a plain table (pandas DataFrame of text columns) and return the file as bytes.
"""
from datetime import datetime
from io import BytesIO
from numbers import Number
from xml.sax.saxutils import escape

import pandas as pd
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

NAVY = "14213d"
BLUE = "1c5cab"
CREAM = "f4f2ed"
EVENT = "Annual Faculty Meet 2027"


def _cell(value):
    """Numbers stay numbers (so Excel can sort them); everything else becomes text."""
    if isinstance(value, Number) and not isinstance(value, bool) and not pd.isna(value):
        return value.item() if hasattr(value, "item") else value
    return _text(value)


def _text(value):
    return "" if value is None or (not isinstance(value, str) and pd.isna(value)) else str(value)


# ---------------------------------------------------------------- Excel
def to_xlsx(table, sheet="Contacts", notes=False):
    """One sheet, header row frozen and filterable. notes=True adds an empty 'My notes' column."""
    return to_xlsx_sheets({sheet: table}, notes=notes)


def to_xlsx_sheets(tables, notes=False):
    """A workbook with one styled sheet per entry of {sheet name: table}."""
    wb = Workbook()
    wb.remove(wb.active)
    for sheet, table in tables.items():
        _fill_sheet(wb.create_sheet(sheet[:31]), table, notes)
    out = BytesIO()
    wb.save(out)
    return out.getvalue()


def _fill_sheet(ws, table, notes):
    headers = list(table.columns) + (["My notes"] if notes else [])
    ws.append(headers)
    for row in table.itertuples(index=False):
        ws.append([_cell(v) for v in row] + ([""] if notes else []))

    head_font = Font(name="Arial", size=11, bold=True, color="FFFFFF")
    head_fill = PatternFill("solid", fgColor=NAVY)
    for cell in ws[1]:
        cell.font, cell.fill = head_font, head_fill
        cell.alignment = Alignment(vertical="center", wrap_text=True)
    ws.row_dimensions[1].height = 24

    body = Font(name="Arial", size=10)
    link = Font(name="Arial", size=10, color=BLUE, underline="single")
    for r, row in enumerate(ws.iter_rows(min_row=2), start=2):
        for cell in row:
            cell.font = body
            cell.alignment = Alignment(vertical="top", wrap_text=True)
            if headers[cell.column - 1] == "Email" and cell.value:
                cell.hyperlink = f"mailto:{cell.value}"
                cell.font = link
        if r % 2 == 1:
            for cell in row:
                cell.fill = PatternFill("solid", fgColor=CREAM)

    for i, name in enumerate(headers, start=1):
        longest = max([len(str(name))] + [len(_text(v)) for v in (table[name] if name in table else [])])
        ws.column_dimensions[get_column_letter(i)].width = 38 if name == "My notes" else min(max(longest + 2, 10), 42)
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = ws.dimensions
    ws.page_setup.orientation = "landscape"
    ws.page_setup.fitToWidth, ws.page_setup.fitToHeight = 1, 0
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.print_title_rows = "1:1"


# ---------------------------------------------------------------- PDF
def _pdf_safe(value):
    """The built-in PDF fonts only cover Western European characters; anything else becomes '?'."""
    return _text(value).encode("latin-1", "replace").decode("latin-1")


def to_pdf(table, title, widths=None, notes=False, subtitle=""):
    """A landscape A4 contact sheet. widths = relative column widths. notes=True adds a blank Notes column."""
    cell = ParagraphStyle("cell", fontName="Helvetica", fontSize=8.5, leading=10.5, textColor=colors.HexColor("#1d2433"))
    head = ParagraphStyle("head", parent=cell, fontName="Helvetica-Bold", textColor=colors.white)
    h1 = ParagraphStyle("h1", fontName="Helvetica-Bold", fontSize=17, leading=21, textColor=colors.HexColor("#" + NAVY))
    sub = ParagraphStyle("sub", fontName="Helvetica", fontSize=9.5, leading=13, textColor=colors.HexColor("#6b7280"))

    columns = list(table.columns) + (["Notes"] if notes else [])
    weights = list(widths or [1] * len(table.columns)) + ([1.6] if notes else [])
    page = landscape(A4)
    usable = page[0] - 24 * mm
    col_widths = [usable * w / sum(weights) for w in weights]

    rows = [[Paragraph(escape(_pdf_safe(c)), head) for c in columns]]
    for record in table.itertuples(index=False):
        line = []
        for name, value in zip(table.columns, record, strict=True):
            text = escape(_pdf_safe(value))
            if name == "Email" and text:
                text = f'<link href="mailto:{text}" color="#{BLUE}">{text}</link>'
            line.append(Paragraph(text, cell))
        rows.append(line + ([Paragraph("", cell)] if notes else []))

    grid = Table(rows, colWidths=col_widths, repeatRows=1)
    style = [
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#" + NAVY)),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LINEBELOW", (0, 0), (-1, -1), 0.4, colors.HexColor("#e8e4dc")),
        ("TOPPADDING", (0, 0), (-1, -1), 5), ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
        ("LEFTPADDING", (0, 0), (-1, -1), 5), ("RIGHTPADDING", (0, 0), (-1, -1), 5),
    ]
    style += [("BACKGROUND", (0, r), (-1, r), colors.HexColor("#" + CREAM)) for r in range(2, len(rows), 2)]
    grid.setStyle(TableStyle(style))

    stamp = datetime.now().strftime("%d %b %Y")

    def footer(canvas, doc):
        canvas.saveState()
        canvas.setFont("Helvetica", 8)
        canvas.setFillColor(colors.HexColor("#9ca3af"))
        canvas.drawString(12 * mm, 8 * mm, f"{EVENT} · downloaded {stamp}")
        canvas.drawRightString(page[0] - 12 * mm, 8 * mm, f"Page {doc.page}")
        canvas.restoreState()

    out = BytesIO()
    doc = SimpleDocTemplate(out, pagesize=page, leftMargin=12 * mm, rightMargin=12 * mm,
                            topMargin=12 * mm, bottomMargin=16 * mm, title=title, author="RUB Faculty Connect")
    doc.build([Paragraph(escape(_pdf_safe(title)), h1),
               Paragraph(escape(_pdf_safe(subtitle or f"{len(table)} people")), sub),
               Spacer(1, 6 * mm), grid], onFirstPage=footer, onLaterPages=footer)
    return out.getvalue()


# ---------------------------------------------------------------- passport sheet (PDF and JPEG)
import math  # noqa: E402

from reportlab.lib.utils import simpleSplit  # noqa: E402
from reportlab.pdfgen import canvas as pdf_canvas  # noqa: E402

GOLD, GREEN, GREY, INK = "#eda100", "#1baf7a", "#9ca3af", "#1d2433"


def _wrap(text, font, size, width):
    return simpleSplit(_pdf_safe(text), font, size, width)


def _star(c, cx, cy, r, filled):
    points = [(cx + (r if i % 2 == 0 else r * 0.45) * math.cos(math.pi / 2 + i * math.pi / 5),
               cy + (r if i % 2 == 0 else r * 0.45) * math.sin(math.pi / 2 + i * math.pi / 5)) for i in range(10)]
    path = c.beginPath()
    path.moveTo(*points[0])
    for point in points[1:]:
        path.lineTo(*point)
    path.close()
    c.setStrokeColor(colors.HexColor(GOLD if filled else GREY))
    c.setFillColor(colors.HexColor(GOLD))
    c.setLineWidth(1)
    c.drawPath(path, fill=1 if filled else 0, stroke=1)


def _stamp_mark(c, cx, cy, index, earned, size=1.0):
    """A round stamp: inked and slightly tilted when earned, a dashed empty ring when not."""
    c.saveState()
    c.translate(cx, cy)
    c.scale(size, size)
    if earned:
        c.rotate((-7, 5, -3, 8, -5, 3)[index % 6])
        c.setStrokeColor(colors.HexColor("#" + NAVY))
        c.setFillColor(colors.HexColor("#eef4fc"))
        c.setLineWidth(1.8)
        c.circle(0, 0, 21, fill=1, stroke=1)
        c.setLineWidth(0.7)
        c.circle(0, 0, 17, fill=0, stroke=1)
        c.setStrokeColor(colors.HexColor(GREEN))
        c.setLineWidth(3.2)
        c.setLineCap(1)
        c.setLineJoin(1)
        path = c.beginPath()
        path.moveTo(-8, 0)
        path.lineTo(-2.5, -6)
        path.lineTo(8.5, 7)
        c.drawPath(path, fill=0, stroke=1)
    else:
        c.setStrokeColor(colors.HexColor("#cfd6e2"))
        c.setDash(3, 3)
        c.setLineWidth(1.3)
        c.circle(0, 0, 21, fill=0, stroke=1)
    c.restoreState()


def passport_pdf(name, subtitle, level, stats, stamps, badges, issued):
    """One A4 page: the person, their stats, college stamps and badges.
    stats = [(label, value)], stamps = [(college, [names met])], badges = [{title, text, earned, progress}]."""
    W, H = A4
    M = 36
    navy, blue, cream = colors.HexColor("#" + NAVY), colors.HexColor("#" + BLUE), colors.HexColor("#" + CREAM)
    out = BytesIO()
    c = pdf_canvas.Canvas(out, pagesize=A4)
    c.setTitle(f"Networking passport - {_pdf_safe(name)}")
    c.setAuthor("RUB Faculty Connect")

    c.setFillColor(cream)
    c.rect(0, 0, W, H, fill=1, stroke=0)

    # header band
    c.setFillColor(navy)
    c.rect(0, H - 112, W, 112, fill=1, stroke=0)
    c.setFillColor(colors.HexColor("#9fb4d9"))
    c.setFont("Helvetica-Bold", 8.5)
    c.drawString(M, H - 32, "ROYAL UNIVERSITY OF BHUTAN  ·  ANNUAL FACULTY MEET 2027")
    c.setFillColor(colors.white)
    c.setFont("Times-Bold", 34)
    c.drawString(M, H - 72, "Networking Passport")
    c.setFillColor(colors.HexColor("#c9d6ee"))
    c.setFont("Helvetica", 10)
    c.drawString(M, H - 94, "Meet colleagues. Collect stamps. Unlock badges.")

    # person card
    top, card_h = H - 112 - 16, 104
    c.setFillColor(colors.white)
    c.setStrokeColor(colors.HexColor("#e8e4dc"))
    c.setLineWidth(0.8)
    c.roundRect(M, top - card_h, W - 2 * M, card_h, 12, fill=1, stroke=1)
    c.setFillColor(navy)
    shown, room, size = _pdf_safe(name), W - 2 * M - 32 - 100 - 14, 21     # name shrinks, then is cut with "..."
    while size > 13 and c.stringWidth(shown, "Times-Bold", size) > room:
        size -= 1
    while len(shown) > 4 and c.stringWidth(shown, "Times-Bold", size) > room:
        shown = shown[:-4].rstrip() + "..."
    c.setFont("Times-Bold", size)
    c.drawString(M + 16, top - 30, shown)
    c.setFillColor(colors.HexColor("#6b7280"))
    c.setFont("Helvetica", 9.5)
    for k, line in enumerate(_wrap(subtitle, "Helvetica", 9.5, W - 2 * M - 160)[:2]):
        c.drawString(M + 16, top - 46 - 12 * k, line)
    pill_w = 100
    c.setFillColor(blue)
    c.roundRect(W - M - 16 - pill_w, top - 38, pill_w, 24, 12, fill=1, stroke=0)
    c.setFillColor(colors.white)
    c.setFont("Helvetica-Bold", 10)
    c.drawCentredString(W - M - 16 - pill_w / 2, top - 30.5, _pdf_safe(level).upper())
    col_w = (W - 2 * M - 32) / max(len(stats), 1)
    for k, (label, value) in enumerate(stats):
        x = M + 16 + k * col_w
        c.setFillColor(navy)
        c.setFont("Times-Bold", 19)
        c.drawString(x, top - 86, _pdf_safe(value))
        c.setFillColor(colors.HexColor(GREY))
        c.setFont("Helvetica-Bold", 7)
        c.drawString(x + c.stringWidth(_pdf_safe(value), "Times-Bold", 19) + 6, top - 86, _pdf_safe(label).upper())

    def section(y, title, note):
        c.setFillColor(navy)
        c.setFont("Times-Bold", 14.5)
        c.drawString(M, y, title)
        c.setFillColor(colors.HexColor(GREY))
        c.setFont("Helvetica", 8.5)
        c.drawString(M + c.stringWidth(title, "Times-Bold", 14.5) + 10, y, note)
        c.setStrokeColor(colors.HexColor("#e8e4dc"))
        c.setLineWidth(0.8)
        c.line(M, y - 7, W - M, y - 7)

    # college stamps: 3 across, smaller when there are many colleges
    y = top - card_h - 34
    n_met = sum(1 for _, who in stamps if who)
    section(y, "College stamps", f"{n_met} of {len(stamps)} colleges")
    cols = 3
    cell_w = (W - 2 * M) / cols
    rows = max(math.ceil(len(stamps) / cols), 1)
    badge_rows = max(math.ceil(len(badges) / 2), 1)
    row_h = max(34, min(62, (y - 24 - 52 - badge_rows * 33 - 60) / rows))
    size = min(1.0, row_h / 56)
    max_lines = 3 if row_h >= 52 else 2
    for i, (college, who) in enumerate(stamps):
        cx = M + (i % cols) * cell_w + 26
        cy = y - 24 - (i // cols) * row_h - row_h / 2 + 2
        _stamp_mark(c, cx, cy, i, bool(who), size)
        c.setFillColor(navy if who else colors.HexColor(GREY))
        c.setFont("Helvetica-Bold", 8.3)
        lines = _wrap(college, "Helvetica-Bold", 8.3, cell_w - 62)[:max_lines]
        for k, line in enumerate(lines):
            c.drawString(cx + 30, cy + 9 - 10 * k, line)
        c.setFillColor(colors.HexColor("#6b7280" if who else "#c4cad4"))
        c.setFont("Helvetica", 7.6)
        label = (who[0] + (f" +{len(who) - 1}" if len(who) > 1 else "")) if who else "not yet"
        c.drawString(cx + 30, cy + 9 - 10 * len(lines), _wrap(label, "Helvetica", 7.6, cell_w - 62)[0])

    # badges: 2 across
    y = y - 24 - rows * row_h - 22
    n_earned = sum(1 for b in badges if b["earned"])
    section(y, "Badges", f"{n_earned} of {len(badges)} earned")
    half = (W - 2 * M) / 2
    for i, b in enumerate(badges):
        x = M + (i % 2) * half
        by = y - 30 - (i // 2) * 33
        _star(c, x + 10, by + 3, 8.5, b["earned"])
        c.setFillColor(colors.HexColor(INK if b["earned"] else GREY))
        c.setFont("Helvetica-Bold", 9.3)
        title = b["title"] + (f"   {b['progress']}" if b["progress"] and not b["earned"] else "")
        c.drawString(x + 26, by + 5, _pdf_safe(title))
        c.setFillColor(colors.HexColor("#6b7280" if b["earned"] else "#b4bac4"))
        c.setFont("Helvetica", 7.8)
        for k, line in enumerate(_wrap(b["text"], "Helvetica", 7.8, half - 40)[:2]):
            c.drawString(x + 26, by - 6 - 9 * k, line)

    c.setFillColor(colors.HexColor(GREY))
    c.setFont("Helvetica", 7.8)
    c.drawString(M, 24, f"Issued {_pdf_safe(issued)}  ·  RUB Faculty Connect")
    c.drawRightString(W - M, 24, "A stamp is added when two colleagues scan each other's QR code")
    c.showPage()
    c.save()
    return out.getvalue()


def jpeg_available():
    try:
        import pypdfium2  # noqa: F401
        return True
    except ImportError:
        return False


def pdf_to_jpeg(pdf_bytes, scale=2.5, quality=90):
    """First page of a PDF as a JPEG (about 1500 x 2100 pixels at scale 2.5): good for sharing on a phone."""
    import pypdfium2 as pdfium

    page = pdfium.PdfDocument(pdf_bytes)[0]
    image = page.render(scale=scale).to_pil().convert("RGB")
    out = BytesIO()
    image.save(out, "JPEG", quality=quality, optimize=True)
    return out.getvalue()
