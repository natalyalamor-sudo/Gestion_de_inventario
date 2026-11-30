"""Utilidades de presentación compartidas por la interfaz y los reportes."""

from __future__ import annotations

import re
import unicodedata
from datetime import datetime
from decimal import Decimal, ROUND_HALF_UP


def _rounded(value: Decimal, decimals: int) -> Decimal:
    quantum = Decimal(1).scaleb(-decimals)
    return value.quantize(quantum, rounding=ROUND_HALF_UP)


def currency_prefix(symbol: str) -> str:
    symbol = symbol.strip()
    return f"{symbol} " if len(symbol) > 1 else symbol


def format_money(
    value: Decimal | int | float | str,
    symbol: str = "$",
    *,
    decimals: int = 2,
    with_symbol: bool = True,
) -> str:
    amount = _rounded(Decimal(str(value)), decimals)
    prefix = currency_prefix(symbol) if with_symbol else ""
    return f"{prefix}{amount:,.{decimals}f}"


def format_money_cents(
    cents: int | Decimal,
    symbol: str = "$",
    *,
    with_symbol: bool = True,
) -> str:
    amount = Decimal(cents) / 100
    return format_money(amount, symbol, with_symbol=with_symbol)


def format_quantity(
    value: Decimal | int | float | str,
    *,
    decimals: int = 2,
    with_commas: bool = True,
) -> str:
    amount = _rounded(Decimal(str(value)), decimals)
    if with_commas:
        return f"{amount:,.{decimals}f}"
    return f"{amount:.{decimals}f}"


def format_quantity_milli(milli: int | Decimal, *, decimals: int = 2) -> str:
    return format_quantity(Decimal(milli) / 1000, decimals=decimals)


def format_percent(value: Decimal | int | float | str, *, decimals: int = 1) -> str:
    return f"{format_quantity(value, decimals=decimals)}%"


def excel_money_format(symbol: str) -> str:
    """Formato numérico de Excel con el símbolo configurado."""
    safe_symbol = symbol.replace('"', '""')
    prefix = currency_prefix(safe_symbol)
    return f'"{prefix}"#,##0.00;[Red]-"{prefix}"#,##0.00'


def excel_quantity_format(decimals: int) -> str:
    decimals = max(0, min(3, decimals))
    return "#,##0" if decimals == 0 else "#,##0." + ("0" * decimals)


def format_datetime(value: str, *, include_seconds: bool = False) -> str:
    """Convierte el timestamp ISO almacenado a un formato legible."""
    if not value:
        return "—"
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return value
    return parsed.strftime("%d/%m/%Y %H:%M:%S" if include_seconds else "%d/%m/%Y %H:%M")


def excel_datetime(value: str) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value)
    except ValueError:
        return None


def format_file_timestamp(moment: datetime | None = None) -> str:
    return (moment or datetime.now()).strftime("%Y%m%d_%H%M")


def slugify(value: str, fallback: str = "negocio") -> str:
    normalized = unicodedata.normalize("NFKD", value)
    ascii_text = normalized.encode("ascii", "ignore").decode("ascii")
    slug = re.sub(r"[^a-zA-Z0-9]+", "-", ascii_text).strip("-").lower()
    return slug[:40] or fallback


def human_file_size(size_bytes: int) -> str:
    if size_bytes < 1024:
        return f"{size_bytes} B"
    if size_bytes < 1024 * 1024:
        return f"{size_bytes / 1024:.1f} KB"
    return f"{size_bytes / (1024 * 1024):.2f} MB"


def numeric(value: Decimal | int | float) -> float:
    """Convierte a float solo en el borde de presentación (DataFrames/Excel)."""
    return float(Decimal(str(value)))
