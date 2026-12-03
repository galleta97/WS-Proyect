"""
Reportes de Vigía: se arman en el servidor y se exportan a Excel o PDF.

  - Excel con openpyxl  (el equivalente en Python de Apache POI)
  - PDF con reportlab   (el equivalente en Python de Jasper Reports)
  - Envío por correo con smtplib + email (el equivalente de Java Mail API)

Cada reporte es un diccionario con título, subtítulo, columnas y filas, así
los dos exportadores y la vista previa de la pantalla usan los mismos datos.
"""

import io
import os
import re
import smtplib
from datetime import date, datetime, timedelta
from email.message import EmailMessage

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from sqlalchemy.orm import joinedload

from inventory import price_comparisons, stock_status
from models import Product, StockMovement


class ReportError(ValueError):
    """Error de validación al pedir un reporte (se muestra al usuario)."""


# Tipos de columna: text, int, money, pct, datetime
REPORTS = {
    "stock": {
        "title": "Stock valorizado",
        "description": "Todos los productos activos con su stock, estado frente al mínimo y valor a costo.",
        "columns": [
            ("code", "Código", "text", 12), ("name", "Producto", "text", 42),
            ("category", "Categoría", "text", 22), ("unit", "Unidad", "text", 9),
            ("stock", "Stock", "int", 8), ("minStock", "Mínimo", "int", 8),
            ("status", "Estado", "text", 11), ("cost", "Costo", "money", 11),
            ("price", "Precio venta", "money", 12), ("value", "Valor a costo", "money", 14),
        ],
        "total": "value",
    },
    "reposicion": {
        "title": "Productos a reponer",
        "description": "Productos en o bajo el stock mínimo, con la cantidad sugerida para volver al doble del mínimo y su último proveedor.",
        "columns": [
            ("code", "Código", "text", 12), ("name", "Producto", "text", 42),
            ("status", "Estado", "text", 11), ("stock", "Stock", "int", 8),
            ("minStock", "Mínimo", "int", 8), ("suggested", "Sugerido", "int", 10),
            ("cost", "Costo", "money", 11), ("estimated", "Costo estimado", "money", 14),
            ("supplier", "Último proveedor", "text", 34),
        ],
        "total": "estimated",
    },
    "precios": {
        "title": "Precios frente a la competencia",
        "description": "Precio propio frente al competidor más barato con stock (Promart, Sodimac y demás tiendas capturadas).",
        "columns": [
            ("code", "Código", "text", 12), ("name", "Producto", "text", 42),
            ("category", "Categoría", "text", 22), ("ownPrice", "Precio propio", "money", 13),
            ("competitorPrice", "Menor competencia", "money", 16), ("retail", "Tienda", "text", 12),
            ("diffPct", "Diferencia", "pct", 11), ("position", "Posición", "text", 13),
        ],
    },
    "kardex": {
        "title": "Movimientos de almacén",
        "description": "Entradas, salidas y ajustes de todos los productos en el rango de fechas elegido.",
        "columns": [
            ("createdAt", "Fecha", "datetime", 17), ("code", "Código", "text", 12),
            ("name", "Producto", "text", 38), ("type", "Tipo", "text", 9),
            ("quantity", "Cantidad", "int", 10), ("resultingStock", "Saldo", "int", 8),
            ("reason", "Motivo / guía", "text", 28), ("supplier", "Proveedor", "text", 30),
            ("user", "Usuario", "text", 16),
        ],
        "dated": True,
    },
}

POSITION_LABEL = {"mas_caro": "Más caro", "mas_barato": "Más barato", "igual_mercado": "Igual"}
STATUS_LABEL = {"OK": "OK", "BAJO": "Bajo", "CRITICO": "Crítico", "SIN_STOCK": "Sin stock"}
MAX_KARDEX_DAYS = 366


def _status(p):
    return "SIN_STOCK" if p.stock == 0 else stock_status(p)


def _parse_range(desde, hasta):
    try:
        end = date.fromisoformat(hasta) if hasta else date.today()
        start = date.fromisoformat(desde) if desde else end - timedelta(days=30)
    except ValueError:
        raise ReportError("Fecha no válida (usa AAAA-MM-DD).")
    if start > end:
        raise ReportError("La fecha 'desde' es posterior a 'hasta'.")
    if (end - start).days > MAX_KARDEX_DAYS:
        raise ReportError("El rango máximo es de un año.")
    return start, end


def _rows_stock():
    products = (Product.query.filter_by(active=True).order_by(Product.code).all())
    return [{
        "code": p.code, "name": p.name, "category": p.category.code if p.category else "",
        "unit": p.unit, "stock": p.stock, "minStock": p.min_stock,
        "status": STATUS_LABEL[_status(p)], "cost": float(p.cost), "price": float(p.sale_price),
        "value": round(float(p.cost) * p.stock, 2),
    } for p in products]


def _rows_reposicion():
    products = [p for p in Product.query.filter_by(active=True).all() if _status(p) != "OK"]
    order = {"SIN_STOCK": 0, "CRITICO": 1, "BAJO": 2}
    products.sort(key=lambda p: (order[_status(p)], p.code))
    # Último proveedor de cada producto: la entrada más reciente con proveedor.
    last_supplier = {}
    if products:
        rows = (StockMovement.query
                .filter(StockMovement.product_id.in_([p.id for p in products]),
                        StockMovement.supplier_id.isnot(None))
                .order_by(StockMovement.created_at).all())
        for m in rows:
            last_supplier[m.product_id] = m.supplier.business_name
    out = []
    for p in products:
        suggested = max(2 * p.min_stock - p.stock, 1)
        out.append({
            "code": p.code, "name": p.name, "status": STATUS_LABEL[_status(p)],
            "stock": p.stock, "minStock": p.min_stock, "suggested": suggested,
            "cost": float(p.cost), "estimated": round(float(p.cost) * suggested, 2),
            "supplier": last_supplier.get(p.id, "—"),
        })
    return out


def _rows_precios():
    comparisons, last_capture = price_comparisons(Product.query.filter_by(active=True).all())
    rows = [{**c, "position": POSITION_LABEL[c["position"]]} for c in comparisons]
    return rows, last_capture


def _rows_kardex(start, end):
    moves = (StockMovement.query
             .options(joinedload(StockMovement.supplier), joinedload(StockMovement.user))
             .filter(StockMovement.created_at >= datetime.combine(start, datetime.min.time()),
                     StockMovement.created_at < datetime.combine(end + timedelta(days=1), datetime.min.time()))
             .order_by(StockMovement.created_at, StockMovement.id).all())
    products = {p.id: p for p in Product.query.all()}
    return [{
        "createdAt": m.created_at, "code": products[m.product_id].code,
        "name": products[m.product_id].name, "type": m.type.capitalize(),
        "quantity": m.quantity, "resultingStock": m.resulting_stock, "reason": m.reason or "",
        "supplier": m.supplier.business_name if m.supplier else "",
        "user": m.user.name if m.user else "",
    } for m in moves]


def build_report(kind, desde=None, hasta=None):
    """Arma el reporte pedido. Lanza ReportError si el tipo o las fechas no sirven."""
    spec = REPORTS.get(kind)
    if spec is None:
        raise ReportError("Reporte no encontrado.")
    now = datetime.now()
    subtitle = f"Generado el {now:%d/%m/%Y %H:%M}"
    if kind == "stock":
        rows = _rows_stock()
    elif kind == "reposicion":
        rows = _rows_reposicion()
    elif kind == "precios":
        rows, last_capture = _rows_precios()
        if last_capture:
            subtitle += f" · última captura de precios: {last_capture:%d/%m/%Y}"
    else:
        start, end = _parse_range(desde, hasta)
        rows = _rows_kardex(start, end)
        subtitle = f"Del {start:%d/%m/%Y} al {end:%d/%m/%Y} · " + subtitle

    report = {
        "kind": kind, "title": spec["title"], "subtitle": subtitle,
        "description": spec["description"], "columns": spec["columns"], "rows": rows,
        "generatedAt": now,
    }
    if spec.get("total"):
        report["total"] = (spec["total"], round(sum(r[spec["total"]] for r in rows), 2))
    if kind == "kardex":
        report["summary"] = {
            "Entradas": sum(r["quantity"] for r in rows if r["type"] == "Entrada"),
            "Salidas": -sum(r["quantity"] for r in rows if r["type"] == "Salida"),
            "Ajustes": sum(1 for r in rows if r["type"] == "Ajuste"),
        }
    return report


def filename(report, ext):
    return f"vigia_{report['kind']}_{report['generatedAt']:%Y%m%d_%H%M}.{ext}"


def _fmt(value, kind):
    if value is None or value == "":
        return ""
    if kind == "money":
        return f"S/ {value:,.2f}"
    if kind == "pct":
        return f"{value:+.1f} %"
    if kind == "datetime":
        return f"{value:%d/%m/%Y %H:%M}"
    if kind == "int":
        return f"{value:,}"
    return str(value)


def preview_json(report, limit=200):
    """Lo que muestra la pantalla: columnas, primeras filas ya formateadas y totales."""
    cols = report["columns"]
    data = {
        "title": report["title"], "subtitle": report["subtitle"], "count": len(report["rows"]),
        "columns": [{"key": k, "label": h, "type": t} for k, h, t, _ in cols],
        "rows": [{k: _fmt(r.get(k), t) for k, _, t, _ in cols} for r in report["rows"][:limit]],
    }
    if "total" in report:
        key, value = report["total"]
        data["total"] = {"label": dict((k, h) for k, h, _, _ in cols)[key], "value": _fmt(value, "money")}
    if "summary" in report:
        # Lista y no diccionario: así se mantiene el orden Entradas, Salidas, Ajustes.
        data["summary"] = [{"label": k, "value": v} for k, v in report["summary"].items()]
    return data


# ---------------------------------------------------------------------------
# Excel (openpyxl)
# ---------------------------------------------------------------------------

INDIGO = "7B6EF6"  # mismo acento que la web
NUMBER_FORMATS = {"money": '"S/" #,##0.00', "pct": '+0.0"%";-0.0"%";0.0"%"', "int": "#,##0",
                  "datetime": "dd/mm/yyyy hh:mm"}


def to_xlsx(report):
    wb = Workbook()
    ws = wb.active
    ws.title = report["title"][:31]
    cols = report["columns"]
    last_col = get_column_letter(len(cols))

    ws["A1"] = f"Vigía · {report['title']}"
    ws["A1"].font = Font(size=14, bold=True, color=INDIGO)
    ws["A2"] = report["subtitle"]
    ws["A2"].font = Font(size=9, color="6B7280")
    ws.merge_cells(f"A1:{last_col}1")
    ws.merge_cells(f"A2:{last_col}2")

    header_row = 4
    thin = Side(style="thin", color="E5E7EB")
    for i, (_, label, kind, width) in enumerate(cols, 1):
        cell = ws.cell(row=header_row, column=i, value=label)
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor=INDIGO)
        cell.alignment = Alignment(horizontal="right" if kind in NUMBER_FORMATS else "left", vertical="center")
        ws.column_dimensions[get_column_letter(i)].width = width

    for r, row in enumerate(report["rows"], header_row + 1):
        for i, (key, _, kind, _) in enumerate(cols, 1):
            cell = ws.cell(row=r, column=i, value=row.get(key))
            cell.border = Border(bottom=thin)
            if kind in NUMBER_FORMATS:
                cell.number_format = NUMBER_FORMATS[kind]

    end_row = header_row + len(report["rows"])
    if "total" in report:
        key, value = report["total"]
        idx = [c[0] for c in cols].index(key) + 1
        ws.cell(row=end_row + 1, column=idx - 1, value="Total").font = Font(bold=True)
        # Fórmula para que el total se recalcule si alguien edita el Excel.
        letter = get_column_letter(idx)
        total = ws.cell(row=end_row + 1, column=idx,
                        value=f"=SUM({letter}{header_row + 1}:{letter}{max(end_row, header_row + 1)})")
        total.font = Font(bold=True)
        total.number_format = NUMBER_FORMATS["money"]
    if "summary" in report:
        r = end_row + 2
        for label, value in report["summary"].items():
            ws.cell(row=r, column=1, value=label).font = Font(bold=True)
            ws.cell(row=r, column=2, value=value).number_format = "#,##0"
            r += 1

    ws.freeze_panes = ws.cell(row=header_row + 1, column=1)
    if report["rows"]:
        ws.auto_filter.ref = f"A{header_row}:{last_col}{end_row}"
    ws.page_setup.orientation = "landscape"
    ws.page_setup.fitToWidth = 1

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


# ---------------------------------------------------------------------------
# PDF (reportlab)
# ---------------------------------------------------------------------------

def to_pdf(report):
    buf = io.BytesIO()
    page = landscape(A4)
    doc = SimpleDocTemplate(buf, pagesize=page, leftMargin=12 * mm, rightMargin=12 * mm,
                            topMargin=14 * mm, bottomMargin=14 * mm,
                            title=f"Vigía · {report['title']}", author="Vigía")
    title = ParagraphStyle("t", fontName="Helvetica-Bold", fontSize=15, textColor=colors.HexColor("#" + INDIGO),
                           spaceAfter=3)
    small = ParagraphStyle("s", fontName="Helvetica", fontSize=8.5, textColor=colors.HexColor("#6B7280"))
    cell = ParagraphStyle("c", fontName="Helvetica", fontSize=7.5, leading=9)
    cell_r = ParagraphStyle("cr", parent=cell, alignment=2)
    head = ParagraphStyle("h", fontName="Helvetica-Bold", fontSize=7.5, leading=9, textColor=colors.white)
    head_r = ParagraphStyle("hr", parent=head, alignment=2)

    cols = report["columns"]
    weights = [w for *_, w in cols]
    avail = page[0] - 24 * mm
    widths = [avail * w / sum(weights) for w in weights]
    numeric = [kind in NUMBER_FORMATS for _, _, kind, _ in cols]

    data = [[Paragraph(label, head_r if numeric[i] else head) for i, (_, label, _, _) in enumerate(cols)]]
    for row in report["rows"]:
        data.append([Paragraph(_escape(_fmt(row.get(k), kind)), cell_r if numeric[i] else cell)
                     for i, (k, _, kind, _) in enumerate(cols)])
    if "total" in report:
        key, value = report["total"]
        idx = [c[0] for c in cols].index(key)
        total_row = [""] * len(cols)
        total_row[idx - 1] = Paragraph("<b>Total</b>", cell_r)
        total_row[idx] = Paragraph(f"<b>{_fmt(value, 'money')}</b>", cell_r)
        data.append(total_row)

    table = Table(data, colWidths=widths, repeatRows=1)
    style = [
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#" + INDIGO)),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("LINEBELOW", (0, 1), (-1, -1), 0.25, colors.HexColor("#E5E7EB")),
        ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
    ]
    for r in range(2, len(data), 2):
        style.append(("BACKGROUND", (0, r), (-1, r), colors.HexColor("#F8F8FB")))
    table.setStyle(TableStyle(style))

    story = [Paragraph(f"Vigía · {_escape(report['title'])}", title),
             Paragraph(_escape(report["subtitle"]) + f" · {len(report['rows'])} filas", small)]
    if "summary" in report:
        story.append(Paragraph(" · ".join(f"{k}: <b>{v:,}</b>" for k, v in report["summary"].items()), small))
    story += [Spacer(1, 5 * mm), table if report["rows"] else Paragraph("Sin datos para este reporte.", small)]

    def footer(canvas, d):
        canvas.saveState()
        canvas.setFont("Helvetica", 7.5)
        canvas.setFillColor(colors.HexColor("#6B7280"))
        canvas.drawString(12 * mm, 8 * mm, "Vigía · herramienta de pricing para ferreterías")
        canvas.drawRightString(page[0] - 12 * mm, 8 * mm, f"Página {d.page}")
        canvas.restoreState()

    doc.build(story, onFirstPage=footer, onLaterPages=footer)
    return buf.getvalue()


def _escape(text):
    return str(text).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


# ---------------------------------------------------------------------------
# Correo (smtplib)
# ---------------------------------------------------------------------------

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
MIME = {"xlsx": ("application", "vnd.openxmlformats-officedocument.spreadsheetml.sheet"),
        "pdf": ("application", "pdf")}


def smtp_configured():
    return all(os.environ.get(k) for k in ("SMTP_HOST", "SMTP_PORT", "SMTP_USER", "SMTP_PASSWORD"))


def send_report(report, fmt, recipient, sender_name):
    """Envía el reporte adjunto. Lanza ReportError con un mensaje legible si no se puede."""
    recipient = (recipient or "").strip()
    if not EMAIL_RE.match(recipient) or len(recipient) > 150:
        raise ReportError("Correo de destino no válido.")
    if fmt not in MIME:
        raise ReportError("Formato no válido (xlsx o pdf).")
    if not smtp_configured():
        raise ReportError("El envío por correo no está configurado: completa SMTP_HOST, SMTP_PORT, "
                          "SMTP_USER y SMTP_PASSWORD en el archivo .env.")

    content = to_xlsx(report) if fmt == "xlsx" else to_pdf(report)
    msg = EmailMessage()
    msg["Subject"] = f"Vigía · {report['title']} ({report['generatedAt']:%d/%m/%Y})"
    msg["From"] = os.environ.get("SMTP_FROM") or os.environ["SMTP_USER"]
    msg["To"] = recipient
    msg.set_content(
        f"Hola,\n\n{sender_name} te envía el reporte \"{report['title']}\" de Vigía.\n"
        f"{report['subtitle']} · {len(report['rows'])} filas.\n\n"
        "El archivo va adjunto.\n\n— Vigía"
    )
    maintype, subtype = MIME[fmt]
    msg.add_attachment(content, maintype=maintype, subtype=subtype, filename=filename(report, fmt))
    try:
        with smtplib.SMTP(os.environ["SMTP_HOST"], int(os.environ["SMTP_PORT"]), timeout=15) as server:
            server.starttls()
            server.login(os.environ["SMTP_USER"], os.environ["SMTP_PASSWORD"])
            server.send_message(msg)
    except (smtplib.SMTPException, OSError) as e:
        raise ReportError(f"No se pudo enviar el correo: {e}")
