"""Generación del reporte profesional de inventario en Excel."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from io import BytesIO
from typing import Iterable, Sequence, TYPE_CHECKING

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.worksheet import Worksheet

from formatting import (
    excel_datetime,
    excel_money_format,
    excel_quantity_format,
    format_file_timestamp,
    format_money,
    format_quantity,
    slugify,
)
from models import (
    CategorySummary,
    InventoryMetrics,
    Movement,
    MovementKind,
    Product,
    Settings,
)

if TYPE_CHECKING:
    from services import InventoryService


# ---------------------------------------------------------------------------
# Paleta y estilos
# ---------------------------------------------------------------------------
NAVY = "17324D"
TEAL = "0F766E"
TEAL_LIGHT = "E6F4F1"
LIGHT_BLUE = "EEF5FA"
WHITE = "FFFFFF"
TEXT = "1F2937"
MUTED = "64748B"
BORDER_COLOR = "D7E1E8"
SUCCESS_BG = "E8F5E9"
SUCCESS_TEXT = "1B5E20"
WARNING_BG = "FFF4D6"
WARNING_TEXT = "8A5A00"
DANGER_BG = "FDE7E7"
DANGER_TEXT = "9B1C1C"
TOTAL_BG = "DCEAF2"

TITLE_FILL = PatternFill("solid", fgColor=NAVY)
HEADER_FILL = PatternFill("solid", fgColor=TEAL)
SUBTITLE_FILL = PatternFill("solid", fgColor=LIGHT_BLUE)
ALT_FILL = PatternFill("solid", fgColor="F8FBFC")
TOTAL_FILL = PatternFill("solid", fgColor=TOTAL_BG)

THIN_SIDE = Side(style="thin", color=BORDER_COLOR)
CELL_BORDER = Border(left=THIN_SIDE, right=THIN_SIDE, top=THIN_SIDE, bottom=THIN_SIDE)
BOTTOM_BORDER = Border(bottom=Side(style="medium", color=TEAL))

TITLE_FONT = Font(name="Calibri", size=18, bold=True, color=WHITE)
SUBTITLE_FONT = Font(name="Calibri", size=10, color=MUTED)
SECTION_FONT = Font(name="Calibri", size=12, bold=True, color=NAVY)
HEADER_FONT = Font(name="Calibri", size=10, bold=True, color=WHITE)
BODY_FONT = Font(name="Calibri", size=10, color=TEXT)
BOLD_FONT = Font(name="Calibri", size=10, bold=True, color=TEXT)
TOTAL_FONT = Font(name="Calibri", size=10, bold=True, color=NAVY)
SMALL_MUTED_FONT = Font(name="Calibri", size=9, color=MUTED)

CENTER = Alignment(horizontal="center", vertical="center")
LEFT = Alignment(horizontal="left", vertical="center")
RIGHT = Alignment(horizontal="right", vertical="center")
WRAP_LEFT = Alignment(horizontal="left", vertical="top", wrap_text=True)


def build_inventory_workbook(
    service: "InventoryService",
    date_from: date,
    date_to: date,
) -> tuple[bytes, str]:
    """Construye el libro y devuelve ``(contenido_xlsx, nombre_archivo)``."""
    settings = service.get_settings()
    products = service.list_products(status="active")
    low_stock = service.low_stock_products()
    categories = service.category_summary()
    movements = service.list_movements(date_from=date_from, date_to=date_to)
    metrics = service.metrics()

    workbook = Workbook()
    workbook.properties.title = f"Inventario - {settings.business_name}"
    workbook.properties.subject = "Reporte de inventario, alertas y movimientos"
    workbook.properties.creator = "Sistema de Gestión de Inventario"
    workbook.properties.description = (
        "Valoración al costo, valor potencial de venta, alertas de stock "
        "y bitácora de movimientos."
    )

    money_format = excel_money_format(settings.currency_symbol)
    qty_format = excel_quantity_format(settings.quantity_decimals)

    _build_summary(
        workbook.active,
        settings=settings,
        metrics=metrics,
        movements=movements,
        date_from=date_from,
        date_to=date_to,
        money_format=money_format,
        qty_format=qty_format,
    )
    _build_inventory_sheet(
        workbook.create_sheet("Inventario"),
        products=products,
        settings=settings,
        money_format=money_format,
        qty_format=qty_format,
    )
    _build_alerts_sheet(
        workbook.create_sheet("Alertas"),
        low_stock=low_stock,
        settings=settings,
        money_format=money_format,
        qty_format=qty_format,
    )
    _build_movements_sheet(
        workbook.create_sheet("Movimientos"),
        movements=movements,
        settings=settings,
        date_from=date_from,
        date_to=date_to,
        money_format=money_format,
        qty_format=qty_format,
    )
    _build_categories_sheet(
        workbook.create_sheet("Por categoría"),
        categories=categories,
        settings=settings,
        money_format=money_format,
        qty_format=qty_format,
    )

    buffer = BytesIO()
    workbook.save(buffer)
    timestamp = format_file_timestamp()
    safe_name = slugify(settings.business_name, fallback="inventario")
    filename = f"inventario_{safe_name}_{timestamp}.xlsx"
    return buffer.getvalue(), filename


def build_kardex_workbook(
    service: "InventoryService",
    product_id: int,
    date_from: date,
    date_to: date,
) -> tuple[bytes, str]:
    """Genera una tarjeta de almacén individual con capas y consumos."""
    kardex = service.get_kardex(product_id, date_from, date_to)
    settings = service.get_settings()
    product = kardex.product
    layers = service.active_layers(product_id)
    consumptions: list[tuple[object, object]] = []
    for line in kardex.lines:
        if line.kind is MovementKind.OUT:
            for consumption in service.layer_consumptions(line.movement_id):
                consumptions.append((line, consumption))

    workbook = Workbook()
    workbook.properties.title = f"Kardex {product.sku} - {settings.business_name}"
    workbook.properties.creator = "Sistema de Gestión de Inventario"
    workbook.properties.description = (
        "Tarjeta de almacén con capas de costo, entradas, salidas y saldos."
    )

    money_format = excel_money_format(settings.currency_symbol)
    qty_format = excel_quantity_format(settings.quantity_decimals)

    _build_kardex_sheet(
        workbook.active,
        kardex=kardex,
        settings=settings,
        money_format=money_format,
        qty_format=qty_format,
    )
    _build_layers_sheet(
        workbook.create_sheet("Capas y consumos"),
        kardex=kardex,
        layers=layers,
        consumptions=consumptions,
        settings=settings,
        money_format=money_format,
        qty_format=qty_format,
    )

    buffer = BytesIO()
    workbook.save(buffer)
    filename = (
        f"kardex_{slugify(product.sku, 'producto')}_"
        f"{date_from.strftime('%Y%m%d')}_{date_to.strftime('%Y%m%d')}.xlsx"
    )
    return buffer.getvalue(), filename


def _build_kardex_sheet(
    ws: Worksheet,
    *,
    kardex,
    settings: Settings,
    money_format: str,
    qty_format: str,
) -> None:
    headers = [
        "Fecha",
        "Tipo",
        "Referencia",
        "Entrada cantidad",
        "Costo unit. entrada",
        "Entrada total",
        "Salida cantidad",
        "Costo unit. salida",
        "Salida total",
        "Saldo cantidad",
        "Costo unit. saldo",
        "Saldo total",
    ]
    ws.title = "Kardex"
    ws.sheet_properties.tabColor = TEAL
    _write_title(
        ws,
        f"Tarjeta de almacén · {kardex.product.sku}",
        f"{kardex.product.name} · {kardex.product.category or 'Sin categoría'} · "
        f"Costeo {kardex.method.value}",
        len(headers),
    )
    _set_widths(ws, [18, 13, 24, 15, 18, 16, 15, 18, 16, 15, 17, 17])

    ws.merge_cells("A4:F4")
    ws["A4"] = f"Producto: {kardex.product.name}"
    ws["A4"].font = BOLD_FONT
    ws["A4"].alignment = LEFT
    ws.merge_cells("G4:H4")
    ws["G4"] = f"SKU: {kardex.product.sku}"
    ws["G4"].font = BOLD_FONT
    ws.merge_cells("I4:J4")
    ws["I4"] = f"Unidad: {kardex.product.unit}"
    ws["I4"].font = BOLD_FONT
    ws.merge_cells("K4:L4")
    ws["K4"] = f"Periodo: {kardex.date_from.strftime('%d/%m/%Y')} - {kardex.date_to.strftime('%d/%m/%Y')}"
    ws["K4"].font = BOLD_FONT
    ws["K4"].alignment = RIGHT

    ws.merge_cells("A6:L6")
    summary = ws["A6"]
    _safe_text(
        summary,
        f"Saldo inicial: {format_quantity(kardex.opening_quantity, decimals=settings.quantity_decimals)} "
        f"{kardex.product.unit} · {format_money(kardex.opening_value, settings.currency_symbol)}"
        f"   |   Entradas: {format_quantity(kardex.entries_quantity, decimals=settings.quantity_decimals)}"
        f" · {format_money(kardex.entries_total, settings.currency_symbol)}"
        f"   |   Salidas: {format_quantity(kardex.exits_quantity, decimals=settings.quantity_decimals)}"
        f" · costo {format_money(kardex.exits_cost, settings.currency_symbol)}"
        f"   |   Saldo final: {format_quantity(kardex.closing_quantity, decimals=settings.quantity_decimals)}"
        f" · {format_money(kardex.closing_value, settings.currency_symbol)}",
    )
    summary.font = Font(name="Calibri", size=10, bold=True, color=NAVY)
    summary.fill = TOTAL_FILL
    summary.alignment = Alignment(
        horizontal="left", vertical="center", wrap_text=True, indent=1
    )
    summary.border = CELL_BORDER
    for col in range(2, 13):
        ws.cell(row=6, column=col).fill = TOTAL_FILL
        ws.cell(row=6, column=col).border = CELL_BORDER
    ws.row_dimensions[6].height = 32

    _write_headers(ws, headers, row=8)
    ws.freeze_panes = "A10"
    ws.auto_filter.ref = f"A8:L{8 + max(1, len(kardex.lines) + 1)}"

    opening_row = 9
    opening_values = [
        "—",
        "Saldo inicial",
        "—",
        "",
        "",
        "",
        "",
        "",
        "",
        float(kardex.opening_quantity),
        (
            float(kardex.opening_value / kardex.opening_quantity)
            if kardex.opening_quantity > 0
            else 0.0
        ),
        float(kardex.opening_value),
    ]
    for col, value in enumerate(opening_values, start=1):
        cell = ws.cell(row=opening_row, column=col)
        if isinstance(value, str):
            _safe_text(cell, value)
        else:
            cell.value = value
        _style_data_cell(cell)
        cell.fill = PatternFill("solid", fgColor="EAF2F7")

    data_row = opening_row
    for line in kardex.lines:
        data_row += 1
        values = [
            excel_datetime(line.created_at),
            line.kind.label,
            line.reference or "—",
            float(Decimal(line.entry_quantity_milli) / 1000) if line.entry_quantity_milli else "",
            (
                float(Decimal(line.entry_unit_cost_cents) / 100)
                if line.entry_quantity_milli
                else ""
            ),
            (
                float(Decimal(line.entry_total_milli_cents) / 100_000)
                if line.entry_quantity_milli
                else ""
            ),
            float(Decimal(line.exit_quantity_milli) / 1000) if line.exit_quantity_milli else "",
            (
                float(Decimal(line.exit_unit_cost_cents) / 100)
                if line.exit_quantity_milli
                else ""
            ),
            (
                float(Decimal(line.exit_total_milli_cents) / 100_000)
                if line.exit_quantity_milli
                else ""
            ),
            float(Decimal(line.balance_quantity_milli) / 1000),
            float(line.balance_unit_cost),
            float(Decimal(line.balance_value_milli_cents) / 100_000),
        ]
        for col, value in enumerate(values, start=1):
            cell = ws.cell(row=data_row, column=col)
            if isinstance(value, str):
                _safe_text(cell, value)
            else:
                cell.value = value
            _style_data_cell(cell, alternate=(data_row - opening_row) % 2 == 0)

        date_cell = ws.cell(row=data_row, column=1)
        date_cell.number_format = "dd/mm/yyyy hh:mm"
        date_cell.alignment = CENTER
        ws.cell(row=data_row, column=2).alignment = CENTER
        for col in (4, 7, 10):
            if ws.cell(row=data_row, column=col).value != "":
                ws.cell(row=data_row, column=col).number_format = qty_format
            ws.cell(row=data_row, column=col).alignment = RIGHT
        for col in (5, 6, 8, 9, 11, 12):
            if ws.cell(row=data_row, column=col).value != "":
                ws.cell(row=data_row, column=col).number_format = money_format
            ws.cell(row=data_row, column=col).alignment = RIGHT
        if line.kind is MovementKind.IN:
            ws.cell(row=data_row, column=2).fill = PatternFill(
                "solid", fgColor=SUCCESS_BG
            )
        else:
            ws.cell(row=data_row, column=2).fill = PatternFill(
                "solid", fgColor="E8EEF9"
            )

    last_row = data_row + 2
    summary_rows = [
        ("Costo de ventas del periodo", kardex.exits_cost),
        ("Ventas del periodo", kardex.exits_sale),
        ("Margen bruto del periodo", kardex.gross_margin),
    ]
    for offset, (summary_label, value) in enumerate(summary_rows):
        row = last_row + offset
        ws.merge_cells(
            start_row=row, start_column=1, end_row=row, end_column=9
        )
        label = ws.cell(row=row, column=1)
        _safe_text(label, summary_label)
        label.font = TOTAL_FONT
        label.fill = TOTAL_FILL
        label.border = CELL_BORDER
        label.alignment = LEFT
        for col in range(2, 10):
            ws.cell(row=row, column=col).fill = TOTAL_FILL
            ws.cell(row=row, column=col).border = CELL_BORDER
        ws.merge_cells(
            start_row=row, start_column=10, end_row=row, end_column=12
        )
        value_cell = ws.cell(row=row, column=10)
        value_cell.value = float(value)
        value_cell.number_format = money_format
        value_cell.font = TOTAL_FONT
        value_cell.fill = TOTAL_FILL
        value_cell.border = CELL_BORDER
        value_cell.alignment = RIGHT
        for col in (11, 12):
            ws.cell(row=row, column=col).fill = TOTAL_FILL
            ws.cell(row=row, column=col).border = CELL_BORDER

    _finish_sheet(ws)


def _build_layers_sheet(
    ws: Worksheet,
    *,
    kardex,
    layers,
    consumptions,
    settings: Settings,
    money_format: str,
    qty_format: str,
) -> None:
    ws.title = "Capas y consumos"
    ws.sheet_properties.tabColor = "6D28D9"
    _write_title(
        ws,
        f"Capas de costo · {kardex.product.sku}",
        f"Método {kardex.method.label}. Las capas vigentes se muestran al "
        "momento de generar el reporte.",
        7,
    )
    _set_widths(ws, [19, 15, 20, 18, 18, 17, 18])

    ws["A4"] = "Capas vigentes"
    ws["A4"].font = SECTION_FONT
    layer_headers = [
        "Fecha de entrada",
        "Movimiento",
        "Cantidad recibida",
        "Cantidad disponible",
        "Costo unitario",
        "Valor disponible",
        "Estado",
    ]
    _write_headers(ws, layer_headers, row=5)
    row = 6
    if not layers:
        ws.merge_cells(start_row=row, start_column=1, end_row=row, end_column=7)
        cell = ws.cell(row=row, column=1)
        _safe_text(cell, "No hay capas vigentes para este producto.")
        cell.font = SMALL_MUTED_FONT
        cell.alignment = CENTER
        for col in range(1, 8):
            ws.cell(row=row, column=col).border = CELL_BORDER
        row += 1
    else:
        for index, layer in enumerate(layers):
            values = [
                excel_datetime(layer.received_at),
                f"#{layer.movement_id}",
                float(layer.quantity_received),
                float(layer.quantity_remaining),
                float(layer.unit_cost),
                float(layer.remaining_value),
                "Con saldo",
            ]
            for col, value in enumerate(values, start=1):
                cell = ws.cell(row=row, column=col)
                if isinstance(value, str):
                    _safe_text(cell, value)
                else:
                    cell.value = value
                _style_data_cell(cell, alternate=index % 2 == 1)
            ws.cell(row=row, column=1).number_format = "dd/mm/yyyy hh:mm"
            ws.cell(row=row, column=1).alignment = CENTER
            for col in (3, 4):
                ws.cell(row=row, column=col).number_format = qty_format
                ws.cell(row=row, column=col).alignment = RIGHT
            for col in (5, 6):
                ws.cell(row=row, column=col).number_format = money_format
                ws.cell(row=row, column=col).alignment = RIGHT
            ws.cell(row=row, column=7).alignment = CENTER
            row += 1

    row += 2
    ws.merge_cells(start_row=row, start_column=1, end_row=row, end_column=7)
    section = ws.cell(row=row, column=1)
    _safe_text(section, "Consumos de capas en las salidas del periodo")
    section.font = SECTION_FONT
    section.alignment = LEFT
    row += 1
    consumption_headers = [
        "Fecha de salida",
        "Mov. salida",
        "Referencia",
        "Lote / fecha de entrada",
        "Cantidad consumida",
        "Costo unitario",
        "Costo total",
    ]
    _write_headers(ws, consumption_headers, row=row)
    row += 1

    if not consumptions:
        ws.merge_cells(start_row=row, start_column=1, end_row=row, end_column=7)
        cell = ws.cell(row=row, column=1)
        _safe_text(cell, "No hay consumos de capas en el periodo seleccionado.")
        cell.font = SMALL_MUTED_FONT
        cell.alignment = CENTER
        for col in range(1, 8):
            ws.cell(row=row, column=col).border = CELL_BORDER
    else:
        for index, (line, consumption) in enumerate(consumptions):
            values = [
                excel_datetime(line.created_at),
                f"#{line.movement_id}",
                line.reference or "—",
                excel_datetime(consumption.layer_received_at),
                float(consumption.quantity),
                float(consumption.unit_cost),
                float(consumption.total),
            ]
            for col, value in enumerate(values, start=1):
                cell = ws.cell(row=row, column=col)
                if isinstance(value, str):
                    _safe_text(cell, value)
                else:
                    cell.value = value
                _style_data_cell(cell, alternate=index % 2 == 1)
            ws.cell(row=row, column=1).number_format = "dd/mm/yyyy hh:mm"
            ws.cell(row=row, column=4).number_format = "dd/mm/yyyy hh:mm"
            ws.cell(row=row, column=1).alignment = CENTER
            ws.cell(row=row, column=4).alignment = CENTER
            ws.cell(row=row, column=5).number_format = qty_format
            ws.cell(row=row, column=5).alignment = RIGHT
            for col in (6, 7):
                ws.cell(row=row, column=col).number_format = money_format
                ws.cell(row=row, column=col).alignment = RIGHT
            row += 1

    _finish_sheet(ws)


# ---------------------------------------------------------------------------
# Utilidades de construcción
# ---------------------------------------------------------------------------
def _safe_text(cell, value: str) -> None:
    """Evita que un nombre capture una fórmula al abrir el archivo en Excel."""
    cell.value = str(value)
    if cell.data_type == "f":
        cell.data_type = "s"


def _write_title(
    ws: Worksheet,
    title: str,
    subtitle: str,
    last_column: int,
) -> None:
    last_letter = get_column_letter(last_column)
    ws.merge_cells(f"A1:{last_letter}1")
    title_cell = ws["A1"]
    _safe_text(title_cell, title)
    title_cell.fill = TITLE_FILL
    title_cell.font = TITLE_FONT
    title_cell.alignment = Alignment(horizontal="left", vertical="center", indent=1)
    ws.row_dimensions[1].height = 34

    ws.merge_cells(f"A2:{last_letter}2")
    subtitle_cell = ws["A2"]
    _safe_text(subtitle_cell, subtitle)
    subtitle_cell.fill = SUBTITLE_FILL
    subtitle_cell.font = SUBTITLE_FONT
    subtitle_cell.alignment = Alignment(horizontal="left", vertical="center", indent=1)
    ws.row_dimensions[2].height = 22
    ws.row_dimensions[3].height = 8


def _write_headers(
    ws: Worksheet,
    headers: Sequence[str],
    row: int = 4,
) -> None:
    for index, header in enumerate(headers, start=1):
        cell = ws.cell(row=row, column=index)
        _safe_text(cell, header)
        cell.fill = HEADER_FILL
        cell.font = HEADER_FONT
        cell.alignment = CENTER
        cell.border = CELL_BORDER
    ws.row_dimensions[row].height = 26


def _style_data_cell(cell, *, alternate: bool = False) -> None:
    cell.font = BODY_FONT
    cell.border = CELL_BORDER
    cell.alignment = LEFT
    if alternate:
        cell.fill = ALT_FILL


def _set_widths(ws: Worksheet, widths: Sequence[int]) -> None:
    for index, width in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(index)].width = width


def _status_fill(label: str) -> tuple[PatternFill, Font]:
    if label == "Agotado":
        return PatternFill("solid", fgColor=DANGER_BG), Font(
            name="Calibri", size=10, bold=True, color=DANGER_TEXT
        )
    if label == "Stock bajo":
        return PatternFill("solid", fgColor=WARNING_BG), Font(
            name="Calibri", size=10, bold=True, color=WARNING_TEXT
        )
    return PatternFill("solid", fgColor=SUCCESS_BG), Font(
        name="Calibri", size=10, bold=True, color=SUCCESS_TEXT
    )


def _finish_sheet(ws: Worksheet, *, landscape: bool = True) -> None:
    ws.sheet_view.showGridLines = False
    ws.sheet_view.zoomScale = 100
    ws.page_setup.orientation = "landscape" if landscape else "portrait"
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 0
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.print_options.horizontalCentered = True
    ws.sheet_view.selection[0].activeCell = "A1"
    ws.sheet_view.selection[0].sqref = "A1"


def _auto_filter(ws: Worksheet, last_column: int, last_data_row: int) -> None:
    if last_data_row >= 5:
        ref = f"A4:{get_column_letter(last_column)}{last_data_row}"
        ws.auto_filter.ref = ref


def _write_empty(
    ws: Worksheet,
    message: str,
    last_column: int,
    row: int = 5,
) -> None:
    last_letter = get_column_letter(last_column)
    ws.merge_cells(f"A{row}:{last_letter}{row + 1}")
    cell = ws.cell(row=row, column=1)
    _safe_text(cell, message)
    cell.font = Font(name="Calibri", size=10, italic=True, color=MUTED)
    cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    cell.fill = PatternFill("solid", fgColor="FAFCFD")
    for col in range(1, last_column + 1):
        ws.cell(row=row, column=col).border = CELL_BORDER
        ws.cell(row=row + 1, column=col).border = CELL_BORDER
    ws.row_dimensions[row].height = 24


# ---------------------------------------------------------------------------
# Hoja Resumen
# ---------------------------------------------------------------------------
def _build_summary(
    ws: Worksheet,
    *,
    settings: Settings,
    metrics: InventoryMetrics,
    movements: Iterable[Movement],
    date_from: date,
    date_to: date,
    money_format: str,
    qty_format: str,
) -> None:
    ws.title = "Resumen"
    ws.sheet_properties.tabColor = NAVY
    _write_title(
        ws,
        f"Inventario · {settings.business_name}",
        f"{settings.business_type} · Costeo {settings.cost_method.value} · "
        f"Reporte generado el {datetime.now().strftime('%d/%m/%Y a las %H:%M')}",
        2,
    )
    _set_widths(ws, [38, 28])

    ws["A4"] = "Indicadores del inventario"
    ws["A4"].font = SECTION_FONT
    ws["A4"].alignment = LEFT
    ws.row_dimensions[4].height = 24

    movement_list = list(movements)
    period_sales = sum(
        (movement.total for movement in movement_list if movement.kind is MovementKind.OUT),
        Decimal("0"),
    )
    period_cogs = sum(
        (
            movement.cost_total
            for movement in movement_list
            if movement.kind is MovementKind.OUT
        ),
        Decimal("0"),
    )
    period_gross_margin = period_sales - period_cogs
    rows: list[tuple[str, object, str | None, bool]] = [
        ("Productos activos", metrics.total_products, "integer", True),
        ("Productos archivados", metrics.archived_products, "integer", False),
        ("Unidades en stock", float(metrics.total_units), qty_format, False),
        ("Valor total al costo", float(metrics.inventory_value), money_format, True),
        ("Valor potencial de venta", float(metrics.retail_value), money_format, False),
        ("Margen potencial", float(metrics.potential_margin), money_format, True),
        ("Margen potencial sobre venta", float(metrics.margin_percent) / 100, "0.0%", False),
        (
            "Productos en o bajo el mínimo",
            metrics.low_stock_count,
            "integer",
            True,
        ),
        ("Productos agotados", metrics.out_of_stock_count, "integer", False),
        ("Movimientos del periodo", len(movement_list), "integer", False),
        (
            "Periodo de movimientos",
            f"{date_from.strftime('%d/%m/%Y')} al {date_to.strftime('%d/%m/%Y')}",
            "text",
            False,
        ),
        ("Método de costeo", settings.cost_method.label, "text", True),
        ("Ventas del periodo", float(period_sales), money_format, False),
        ("Costo de ventas del periodo", float(period_cogs), money_format, True),
        ("Utilidad bruta del periodo", float(period_gross_margin), money_format, True),
    ]

    current_row = 5
    for label, value, number_format, emphasize in rows:
        label_cell = ws.cell(row=current_row, column=1)
        _safe_text(label_cell, label)
        label_cell.font = BOLD_FONT if emphasize else BODY_FONT
        label_cell.fill = TOTAL_FILL if emphasize else PatternFill()
        label_cell.border = CELL_BORDER
        label_cell.alignment = LEFT

        value_cell = ws.cell(row=current_row, column=2)
        value_cell.value = value
        value_cell.font = TOTAL_FONT if emphasize else BODY_FONT
        value_cell.fill = TOTAL_FILL if emphasize else PatternFill()
        value_cell.border = CELL_BORDER
        value_cell.alignment = RIGHT
        if number_format == "integer":
            value_cell.number_format = "#,##0"
        elif number_format != "text":
            value_cell.number_format = number_format
        else:
            value_cell.alignment = LEFT
        current_row += 1

    current_row += 1
    note = ws.cell(row=current_row, column=1)
    _safe_text(
        note,
        "Nota: la valoración usa las capas de costo vigentes según el método "
        f"{settings.cost_method.value}. El costo de ventas del periodo se calculó "
        "con esas mismas capas. El reporte de movimientos respeta el rango de "
        "fechas seleccionado; el inventario refleja la fotografía actual.",
    )
    note.font = SMALL_MUTED_FONT
    note.alignment = WRAP_LEFT
    ws.merge_cells(start_row=current_row, start_column=1, end_row=current_row + 2, end_column=2)

    current_row += 4
    ws.cell(row=current_row, column=1, value="Costo del inventario").font = BOLD_FONT
    ws.cell(row=current_row, column=1).border = BOTTOM_BORDER
    ws.cell(row=current_row, column=2, value="Valor de venta").font = BOLD_FONT
    ws.cell(row=current_row, column=2).border = BOTTOM_BORDER

    bar_row = current_row + 1
    bar = ws.cell(row=bar_row, column=1)
    bar.value = float(metrics.inventory_value)
    bar.number_format = money_format
    bar.font = Font(name="Calibri", size=16, bold=True, color=TEAL)
    bar.alignment = LEFT

    sale = ws.cell(row=bar_row, column=2)
    sale.value = float(metrics.retail_value)
    sale.number_format = money_format
    sale.font = Font(name="Calibri", size=16, bold=True, color=NAVY)
    sale.alignment = LEFT
    ws.row_dimensions[bar_row].height = 28

    _finish_sheet(ws, landscape=False)


# ---------------------------------------------------------------------------
# Hoja Inventario
# ---------------------------------------------------------------------------
def _build_inventory_sheet(
    ws: Worksheet,
    *,
    products: Sequence[Product],
    settings: Settings,
    money_format: str,
    qty_format: str,
) -> None:
    headers = [
        "SKU",
        "Producto",
        settings.category_label,
        settings.variant_label,
        settings.unit_label,
        "Costo promedio",
        "Precio de venta",
        "Stock actual",
        "Stock mínimo",
        "Valor al costo por capas",
        "Valor de venta",
        "Margen unitario",
        "Estado",
        "Actualizado",
    ]
    _write_title(
        ws,
        "Inventario valorizado",
        f"{len(products)} productos activos · Costeo "
        f"{settings.cost_method.value} · Moneda: {settings.currency_symbol}",
        len(headers),
    )
    _write_headers(ws, headers)
    _set_widths(ws, [16, 32, 20, 20, 11, 15, 16, 13, 13, 17, 17, 16, 14, 19])
    ws.sheet_properties.tabColor = TEAL

    if not products:
        _write_empty(ws, "No hay productos activos registrados.", len(headers))
        _finish_sheet(ws)
        return

    first_data_row = 5
    for index, product in enumerate(products):
        row = first_data_row + index
        alternate = index % 2 == 1
        values = [
            product.sku,
            product.name,
            product.category or "—",
            product.variant or "—",
            product.unit,
            float(product.cost),
            float(product.price),
            float(product.stock),
            float(product.min_stock),
            float(product.inventory_value),
            float(product.retail_value),
            float(product.unit_margin),
            product.status_label,
            excel_datetime(product.updated_at),
        ]
        for col, value in enumerate(values, start=1):
            cell = ws.cell(row=row, column=col)
            if isinstance(value, str):
                _safe_text(cell, value)
            else:
                cell.value = value
            _style_data_cell(cell, alternate=alternate)

        for col in (6, 7, 10, 11, 12):
            ws.cell(row=row, column=col).number_format = money_format
            ws.cell(row=row, column=col).alignment = RIGHT
        for col in (8, 9):
            ws.cell(row=row, column=col).number_format = qty_format
            ws.cell(row=row, column=col).alignment = RIGHT
        ws.cell(row=row, column=14).number_format = "dd/mm/yyyy hh:mm"
        ws.cell(row=row, column=14).alignment = CENTER

        status_cell = ws.cell(row=row, column=13)
        fill, font = _status_fill(product.status_label)
        status_cell.fill = fill
        status_cell.font = font
        status_cell.alignment = CENTER

    last_data_row = first_data_row + len(products) - 1
    _auto_filter(ws, len(headers), last_data_row)
    ws.freeze_panes = "C5"

    total_row = last_data_row + 1
    ws.merge_cells(start_row=total_row, start_column=1, end_row=total_row, end_column=7)
    total_label = ws.cell(row=total_row, column=1)
    _safe_text(total_label, f"TOTAL · {len(products)} productos")
    total_label.font = TOTAL_FONT
    total_label.fill = TOTAL_FILL
    total_label.border = CELL_BORDER
    total_label.alignment = LEFT
    for col in range(2, 8):
        ws.cell(row=total_row, column=col).fill = TOTAL_FILL
        ws.cell(row=total_row, column=col).border = CELL_BORDER

    total_units = sum(float(p.stock) for p in products)
    total_cost = sum(float(p.inventory_value) for p in products)
    total_sale = sum(float(p.retail_value) for p in products)
    totals = {
        8: (total_units, qty_format),
        10: (total_cost, money_format),
        11: (total_sale, money_format),
        13: (f"{sum(1 for p in products if p.is_low_stock)} alertas", "text"),
    }
    for col, (value, fmt) in totals.items():
        cell = ws.cell(row=total_row, column=col)
        if isinstance(value, str):
            _safe_text(cell, value)
        else:
            cell.value = value
        cell.font = TOTAL_FONT
        cell.fill = TOTAL_FILL
        cell.border = CELL_BORDER
        cell.alignment = CENTER if col == 13 else RIGHT
        if fmt != "text":
            cell.number_format = fmt
    for col in (9, 12, 14):
        cell = ws.cell(row=total_row, column=col)
        cell.fill = TOTAL_FILL
        cell.border = CELL_BORDER
    ws.row_dimensions[total_row].height = 22

    _finish_sheet(ws)


# ---------------------------------------------------------------------------
# Hoja Alertas
# ---------------------------------------------------------------------------
def _build_alerts_sheet(
    ws: Worksheet,
    *,
    low_stock: Sequence[Product],
    settings: Settings,
    money_format: str,
    qty_format: str,
) -> None:
    headers = [
        "SKU",
        "Producto",
        settings.category_label,
        settings.variant_label,
        settings.unit_label,
        "Stock actual",
        "Stock mínimo",
        "Faltante para mínimo",
        "Costo unitario",
        "Costo estimado de reposición",
        "Estado",
    ]
    _write_title(
        ws,
        "Alertas de stock",
        "Productos activos con existencias iguales o por debajo de su mínimo.",
        len(headers),
    )
    _write_headers(ws, headers)
    _set_widths(ws, [16, 32, 20, 20, 11, 13, 13, 18, 15, 25, 14])
    ws.sheet_properties.tabColor = "C47F00"

    if not low_stock:
        _write_empty(
            ws,
            "Sin alertas: todos los productos están por encima de su stock mínimo.",
            len(headers),
        )
        _finish_sheet(ws)
        return

    first_data_row = 5
    for index, product in enumerate(low_stock):
        row = first_data_row + index
        alternate = index % 2 == 1
        missing = product.missing_for_minimum
        values = [
            product.sku,
            product.name,
            product.category or "—",
            product.variant or "—",
            product.unit,
            float(product.stock),
            float(product.min_stock),
            float(missing),
            float(product.cost),
            float(missing * product.cost),
            product.status_label,
        ]
        for col, value in enumerate(values, start=1):
            cell = ws.cell(row=row, column=col)
            if isinstance(value, str):
                _safe_text(cell, value)
            else:
                cell.value = value
            _style_data_cell(cell, alternate=alternate)

        for col in (6, 7, 8):
            ws.cell(row=row, column=col).number_format = qty_format
            ws.cell(row=row, column=col).alignment = RIGHT
        for col in (9, 10):
            ws.cell(row=row, column=col).number_format = money_format
            ws.cell(row=row, column=col).alignment = RIGHT

        status_cell = ws.cell(row=row, column=11)
        fill, font = _status_fill(product.status_label)
        status_cell.fill = fill
        status_cell.font = font
        status_cell.alignment = CENTER

    last_data_row = first_data_row + len(low_stock) - 1
    _auto_filter(ws, len(headers), last_data_row)
    ws.freeze_panes = "C5"

    total_row = last_data_row + 1
    ws.merge_cells(start_row=total_row, start_column=1, end_row=total_row, end_column=9)
    label = ws.cell(row=total_row, column=1)
    _safe_text(label, "Costo estimado total de reposición")
    label.font = TOTAL_FONT
    label.fill = TOTAL_FILL
    label.border = CELL_BORDER
    label.alignment = RIGHT
    for col in range(2, 10):
        ws.cell(row=total_row, column=col).fill = TOTAL_FILL
        ws.cell(row=total_row, column=col).border = CELL_BORDER

    replenishment = sum(
        float(product.missing_for_minimum * product.cost) for product in low_stock
    )
    total = ws.cell(row=total_row, column=10)
    total.value = replenishment
    total.number_format = money_format
    total.font = TOTAL_FONT
    total.fill = TOTAL_FILL
    total.border = CELL_BORDER
    total.alignment = RIGHT

    status_total = ws.cell(row=total_row, column=11)
    _safe_text(status_total, f"{len(low_stock)} alertas")
    status_total.font = TOTAL_FONT
    status_total.fill = TOTAL_FILL
    status_total.border = CELL_BORDER
    status_total.alignment = CENTER

    _finish_sheet(ws)


# ---------------------------------------------------------------------------
# Hoja Movimientos
# ---------------------------------------------------------------------------
def _build_movements_sheet(
    ws: Worksheet,
    *,
    movements: Sequence[Movement],
    settings: Settings,
    date_from: date,
    date_to: date,
    money_format: str,
    qty_format: str,
) -> None:
    headers = [
        "ID",
        "Fecha",
        "Tipo",
        "SKU",
        "Producto",
        "Cantidad",
        settings.unit_label,
        "Precio unitario",
        "Total transacción",
        "Costo unitario",
        "Costo total",
        "Margen",
        "Stock antes",
        "Stock después",
        "Referencia",
        "Nota",
    ]
    _write_title(
        ws,
        "Movimientos de inventario",
        f"Del {date_from.strftime('%d/%m/%Y')} al {date_to.strftime('%d/%m/%Y')} "
        f"· {len(movements)} registros · Costeo {settings.cost_method.value}",
        len(headers),
    )
    _write_headers(ws, headers)
    _set_widths(
        ws, [8, 18, 11, 16, 30, 12, 10, 16, 17, 16, 15, 15, 12, 13, 24, 38]
    )
    ws.sheet_properties.tabColor = "2563EB"

    if not movements:
        _write_empty(ws, "No hay movimientos registrados en el periodo.", len(headers))
        _finish_sheet(ws)
        return

    first_data_row = 5
    for index, movement in enumerate(movements):
        row = first_data_row + index
        alternate = index % 2 == 1
        values = [
            movement.id,
            excel_datetime(movement.created_at),
            movement.kind.label,
            movement.product_sku,
            movement.product_name,
            float(movement.quantity),
            "",
            float(movement.unit_price),
            float(movement.total),
            float(movement.cost_unit),
            float(movement.cost_total),
            float(movement.margin),
            float(movement.stock_before),
            float(movement.stock_after),
            movement.reference or "—",
            movement.note or "—",
        ]
        for col, value in enumerate(values, start=1):
            cell = ws.cell(row=row, column=col)
            if isinstance(value, str):
                _safe_text(cell, value)
            else:
                cell.value = value
            _style_data_cell(cell, alternate=alternate)

        ws.cell(row=row, column=1).alignment = CENTER
        date_cell = ws.cell(row=row, column=2)
        date_cell.number_format = "dd/mm/yyyy hh:mm"
        date_cell.alignment = CENTER

        type_cell = ws.cell(row=row, column=3)
        type_cell.alignment = CENTER
        if movement.kind is MovementKind.IN:
            type_cell.fill = PatternFill("solid", fgColor=SUCCESS_BG)
            type_cell.font = Font(
                name="Calibri", size=10, bold=True, color=SUCCESS_TEXT
            )
        else:
            type_cell.fill = PatternFill("solid", fgColor="E8EEF9")
            type_cell.font = Font(
                name="Calibri", size=10, bold=True, color="1E3A8A"
            )

        for col in (6, 13, 14):
            ws.cell(row=row, column=col).number_format = qty_format
            ws.cell(row=row, column=col).alignment = RIGHT
        for col in (8, 9, 10, 11, 12):
            ws.cell(row=row, column=col).number_format = money_format
            ws.cell(row=row, column=col).alignment = RIGHT
        ws.cell(row=row, column=7).alignment = CENTER
        ws.cell(row=row, column=16).alignment = WRAP_LEFT

    last_data_row = first_data_row + len(movements) - 1
    _auto_filter(ws, len(headers), last_data_row)
    ws.freeze_panes = "E5"

    purchases = sum(
        (movement.total for movement in movements if movement.kind is MovementKind.IN),
        Decimal("0"),
    )
    sales = sum(
        (movement.total for movement in movements if movement.kind is MovementKind.OUT),
        Decimal("0"),
    )
    cogs = sum(
        (
            movement.cost_total
            for movement in movements
            if movement.kind is MovementKind.OUT
        ),
        Decimal("0"),
    )
    margin = sales - cogs
    last_letter = get_column_letter(len(headers))
    total_row = last_data_row + 1
    ws.merge_cells(f"A{total_row}:{last_letter}{total_row}")
    label = ws.cell(row=total_row, column=1)
    _safe_text(
        label,
        f"{len(movements)} movimientos · Compras: "
        f"{format_money(purchases, settings.currency_symbol)} · Ventas: "
        f"{format_money(sales, settings.currency_symbol)} · Costo de ventas: "
        f"{format_money(cogs, settings.currency_symbol)} · Margen bruto: "
        f"{format_money(margin, settings.currency_symbol)}",
    )
    for col in range(1, len(headers) + 1):
        cell = ws.cell(row=total_row, column=col)
        cell.fill = TOTAL_FILL
        cell.font = TOTAL_FONT
        cell.border = CELL_BORDER
    label.alignment = LEFT

    _finish_sheet(ws)


# ---------------------------------------------------------------------------
# Hoja Por categoría
# ---------------------------------------------------------------------------
def _build_categories_sheet(
    ws: Worksheet,
    *,
    categories: Sequence[CategorySummary],
    settings: Settings,
    money_format: str,
    qty_format: str,
) -> None:
    headers = [
        settings.category_label,
        "Productos",
        "Unidades",
        "Valor al costo",
        "Valor de venta",
        "Margen potencial",
        "% margen s/ venta",
    ]
    _write_title(
        ws,
        "Valoración por categoría",
        "Distribución del inventario activo según la categoría del producto.",
        len(headers),
    )
    _write_headers(ws, headers)
    _set_widths(ws, [30, 12, 14, 18, 18, 18, 17])
    ws.sheet_properties.tabColor = "6D28D9"

    if not categories:
        _write_empty(ws, "No hay categorías con productos activos.", len(headers))
        _finish_sheet(ws)
        return

    first_data_row = 5
    for index, category in enumerate(categories):
        row = first_data_row + index
        alternate = index % 2 == 1
        margin_percent = (
            float(category.potential_margin / category.retail_value)
            if category.retail_value > 0
            else 0.0
        )
        values = [
            category.category,
            category.product_count,
            float(category.total_units),
            float(category.inventory_value),
            float(category.retail_value),
            float(category.potential_margin),
            margin_percent,
        ]
        for col, value in enumerate(values, start=1):
            cell = ws.cell(row=row, column=col)
            if isinstance(value, str):
                _safe_text(cell, value)
            else:
                cell.value = value
            _style_data_cell(cell, alternate=alternate)

        ws.cell(row=row, column=2).number_format = "#,##0"
        ws.cell(row=row, column=3).number_format = qty_format
        for col in (4, 5, 6):
            ws.cell(row=row, column=col).number_format = money_format
            ws.cell(row=row, column=col).alignment = RIGHT
        ws.cell(row=row, column=7).number_format = "0.0%"
        ws.cell(row=row, column=7).alignment = RIGHT

    last_data_row = first_data_row + len(categories) - 1
    _auto_filter(ws, len(headers), last_data_row)
    ws.freeze_panes = "A5"

    total_row = last_data_row + 1
    label = ws.cell(row=total_row, column=1)
    _safe_text(label, "TOTAL")
    label.font = TOTAL_FONT
    label.fill = TOTAL_FILL
    label.border = CELL_BORDER
    label.alignment = LEFT

    total_units = sum(float(c.total_units) for c in categories)
    total_cost = sum(float(c.inventory_value) for c in categories)
    total_retail = sum(float(c.retail_value) for c in categories)
    total_margin = total_retail - total_cost
    total_margin_pct = total_margin / total_retail if total_retail > 0 else 0.0
    total_values = {
        2: (sum(c.product_count for c in categories), "#,##0"),
        3: (total_units, qty_format),
        4: (total_cost, money_format),
        5: (total_retail, money_format),
        6: (total_margin, money_format),
        7: (total_margin_pct, "0.0%"),
    }
    for col in range(2, 8):
        cell = ws.cell(row=total_row, column=col)
        value, fmt = total_values[col]
        cell.value = value
        cell.number_format = fmt
        cell.font = TOTAL_FONT
        cell.fill = TOTAL_FILL
        cell.border = CELL_BORDER
        cell.alignment = RIGHT

    _finish_sheet(ws)
