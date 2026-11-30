"""Modelos de dominio, valores por defecto y validaciones del negocio.

El dinero se almacena en centavos y las cantidades en milésimas de unidad.
Así se evitan los errores de redondeo típicos de los números flotantes.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from enum import StrEnum
from typing import Any, Mapping

MAX_MONEY = Decimal("999999999.99")
MAX_QUANTITY = Decimal("999999999.999")
MONEY_QUANT = Decimal("0.01")
QUANTITY_QUANT = Decimal("0.001")


# ---------------------------------------------------------------------------
# Errores de negocio
# ---------------------------------------------------------------------------
class ValidationError(ValueError):
    """Dato capturado por el usuario que no cumple una regla de validación."""


class BusinessError(RuntimeError):
    """Operación válida a nivel de datos, pero no permitida por el negocio."""


class NotFoundError(BusinessError):
    """El registro solicitado no existe."""


# ---------------------------------------------------------------------------
# Utilidades numéricas
# ---------------------------------------------------------------------------
NumberLike = str | int | float | Decimal


def _to_decimal(value: Any, field_name: str) -> Decimal:
    if value is None or isinstance(value, bool):
        raise ValidationError(f"{field_name}: capture un número válido.")

    text = str(value).strip().replace("\u00a0", "").replace(" ", "")
    if not text:
        raise ValidationError(f"{field_name}: capture un número válido.")

    # Acepta coma decimal cuando no hay punto: 1250,50 -> 1250.50
    if "," in text and "." not in text:
        text = text.replace(",", ".")
    elif "," in text and "." in text:
        # Formato 1,250.50: la coma se interpreta como separador de miles.
        text = text.replace(",", "")

    try:
        number = Decimal(text)
    except (InvalidOperation, ValueError) as exc:
        raise ValidationError(f"{field_name}: capture un número válido.") from exc

    if not number.is_finite():
        raise ValidationError(f"{field_name}: capture un número válido.")
    return number


def parse_money(
    value: Any,
    field_name: str = "Importe",
    *,
    allow_zero: bool = False,
) -> int:
    """Convierte un importe capturado a centavos enteros."""
    number = _to_decimal(value, field_name)
    if number < 0 or (number == 0 and not allow_zero):
        comparison = "mayor o igual a cero" if allow_zero else "mayor que cero"
        raise ValidationError(f"{field_name}: debe ser un importe {comparison}.")
    if number > MAX_MONEY:
        raise ValidationError(f"{field_name}: el importe máximo permitido es {MAX_MONEY:,.2f}.")
    if number.as_tuple().exponent < -2:
        raise ValidationError(f"{field_name}: admite como máximo 2 decimales.")
    return int((number * 100).to_integral_value(rounding=ROUND_HALF_UP))


def parse_quantity(
    value: Any,
    field_name: str = "Cantidad",
    *,
    allow_zero: bool = True,
) -> int:
    """Convierte una cantidad a milésimas de unidad."""
    number = _to_decimal(value, field_name)
    if number < 0:
        raise ValidationError(f"{field_name}: debe ser una cantidad positiva.")
    if number == 0 and not allow_zero:
        raise ValidationError(f"{field_name}: debe ser mayor que cero.")
    if number > MAX_QUANTITY:
        raise ValidationError(
            f"{field_name}: la cantidad máxima permitida es {MAX_QUANTITY:,.3f}."
        )
    if number.as_tuple().exponent < -3:
        raise ValidationError(f"{field_name}: admite como máximo 3 decimales.")
    return int((number * 1000).to_integral_value(rounding=ROUND_HALF_UP))


def normalize_text(
    value: Any,
    field_name: str,
    *,
    max_length: int,
    required: bool = False,
    multiline: bool = False,
) -> str:
    """Limpia espacios y valida longitud sin alterar mayúsculas del nombre."""
    text = "" if value is None else str(value)
    text = text.replace("\x00", "").strip()
    if not multiline:
        text = " ".join(text.split())
    else:
        lines = [line.strip() for line in text.replace("\r\n", "\n").split("\n")]
        text = "\n".join(line for line in lines if line)

    if required and not text:
        raise ValidationError(f"{field_name}: este campo es obligatorio.")
    if len(text) > max_length:
        raise ValidationError(
            f"{field_name}: no puede superar {max_length} caracteres."
        )
    return text


def normalize_sku(value: Any) -> str:
    sku = normalize_text(
        value, "SKU", max_length=40, required=True, multiline=False
    ).upper()
    if not sku:
        raise ValidationError("SKU: este campo es obligatorio.")
    return sku


# ---------------------------------------------------------------------------
# Configuración editable del negocio
# ---------------------------------------------------------------------------
class CostMethod(StrEnum):
    """Método de valuación de inventario y costo de ventas."""

    PEPS = "PEPS"
    UEPS = "UEPS"

    @property
    def label(self) -> str:
        return "PEPS · Primeras entradas, primeras salidas" if self is CostMethod.PEPS else "UEPS · Últimas entradas, primeras salidas"

    @property
    def short_label(self) -> str:
        return self.value

    @property
    def description(self) -> str:
        if self is CostMethod.PEPS:
            return (
                "Las ventas consumen primero los lotes más antiguos. "
                "Es el método FIFO."
            )
        return (
            "Las ventas consumen primero los lotes más recientes. "
            "Es el método LIFO."
        )

    @classmethod
    def parse(cls, value: Any) -> "CostMethod":
        if isinstance(value, cls):
            return value
        raw = str(value or "").strip().upper()
        aliases = {
            "PEPS": cls.PEPS,
            "FIFO": cls.PEPS,
            "UEPS": cls.UEPS,
            "LIFO": cls.UEPS,
        }
        if raw not in aliases:
            raise ValidationError(
                "Método de costeo: seleccione PEPS (FIFO) o UEPS (LIFO)."
            )
        return aliases[raw]


DEFAULT_SETTINGS_VALUES: dict[str, str] = {
    "business_name": "Mi negocio",
    "business_type": "Comercio general",
    "currency_symbol": "$",
    "category_label": "Categoría",
    "variant_label": "Variante / presentación",
    "unit_label": "Unidad",
    "quantity_decimals": "2",
    "cost_method": "PEPS",
}


@dataclass(frozen=True)
class Settings:
    business_name: str
    business_type: str
    currency_symbol: str
    category_label: str
    variant_label: str
    unit_label: str
    quantity_decimals: int
    cost_method: CostMethod

    @classmethod
    def from_mapping(cls, values: Mapping[str, Any]) -> "Settings":
        merged = {**DEFAULT_SETTINGS_VALUES, **dict(values)}

        try:
            decimals = int(str(merged["quantity_decimals"]).strip())
        except (TypeError, ValueError) as exc:
            raise ValidationError(
                "Decimales de cantidad: seleccione un valor entre 0 y 3."
            ) from exc
        if decimals not in (0, 1, 2, 3):
            raise ValidationError(
                "Decimales de cantidad: seleccione un valor entre 0 y 3."
            )

        return cls(
            business_name=normalize_text(
                merged["business_name"], "Nombre del negocio",
                max_length=80, required=True,
            ),
            business_type=normalize_text(
                merged["business_type"], "Tipo de negocio",
                max_length=80, required=True,
            ),
            currency_symbol=normalize_text(
                merged["currency_symbol"], "Símbolo de moneda",
                max_length=8, required=True,
            ),
            category_label=normalize_text(
                merged["category_label"], "Etiqueta de categoría",
                max_length=30, required=True,
            ),
            variant_label=normalize_text(
                merged["variant_label"], "Etiqueta de variante",
                max_length=30, required=True,
            ),
            unit_label=normalize_text(
                merged["unit_label"], "Etiqueta de unidad",
                max_length=30, required=True,
            ),
            quantity_decimals=decimals,
            cost_method=CostMethod.parse(merged["cost_method"]),
        )

    def to_storage(self) -> dict[str, str]:
        return {
            "business_name": self.business_name,
            "business_type": self.business_type,
            "currency_symbol": self.currency_symbol,
            "category_label": self.category_label,
            "variant_label": self.variant_label,
            "unit_label": self.unit_label,
            "quantity_decimals": str(self.quantity_decimals),
            "cost_method": self.cost_method.value,
        }


def default_settings() -> Settings:
    return Settings.from_mapping({})


# ---------------------------------------------------------------------------
# Productos
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class Product:
    id: int
    sku: str
    name: str
    category: str
    variant: str
    unit: str
    cost_cents: int
    price_cents: int
    stock_milli: int
    min_stock_milli: int
    is_active: bool
    created_at: str
    updated_at: str
    stock_value_cents: int | None = None

    @property
    def cost(self) -> Decimal:
        return Decimal(self.cost_cents) / 100

    @property
    def price(self) -> Decimal:
        return Decimal(self.price_cents) / 100

    @property
    def stock(self) -> Decimal:
        return Decimal(self.stock_milli) / 1000

    @property
    def min_stock(self) -> Decimal:
        return Decimal(self.min_stock_milli) / 1000

    @property
    def inventory_value(self) -> Decimal:
        """Valor exacto del stock según las capas de costo vigentes."""
        if self.stock_value_cents is not None:
            return Decimal(self.stock_value_cents) / 100
        return self.cost * self.stock

    @property
    def average_stock_unit_cost(self) -> Decimal:
        """Costo promedio de las capas que quedan; solo para referencia."""
        if self.stock_milli <= 0:
            return self.cost
        return self.inventory_value / self.stock

    @property
    def retail_value(self) -> Decimal:
        """Valor potencial del stock a precio de venta."""
        return self.price * self.stock

    @property
    def unit_margin(self) -> Decimal:
        return self.price - self.average_stock_unit_cost

    @property
    def is_low_stock(self) -> bool:
        return self.is_active and self.stock_milli <= self.min_stock_milli

    @property
    def is_out_of_stock(self) -> bool:
        return self.is_active and self.stock_milli == 0

    @property
    def missing_for_minimum(self) -> Decimal:
        difference = self.min_stock - self.stock
        return max(difference, Decimal("0"))

    @property
    def status_label(self) -> str:
        if not self.is_active:
            return "Archivado"
        if self.is_out_of_stock:
            return "Agotado"
        if self.is_low_stock:
            return "Stock bajo"
        return "Disponible"


# ---------------------------------------------------------------------------
# Movimientos
# ---------------------------------------------------------------------------
class MovementKind(StrEnum):
    IN = "IN"
    OUT = "OUT"

    @property
    def label(self) -> str:
        return "Entrada" if self is MovementKind.IN else "Salida"

    @classmethod
    def parse(cls, value: Any) -> "MovementKind":
        if isinstance(value, cls):
            return value
        raw = str(value or "").strip().upper()
        aliases = {
            "IN": cls.IN,
            "ENTRADA": cls.IN,
            "COMPRA": cls.IN,
            "OUT": cls.OUT,
            "SALIDA": cls.OUT,
            "VENTA": cls.OUT,
        }
        if raw not in aliases:
            raise ValidationError("Tipo de movimiento: seleccione entrada o salida.")
        return aliases[raw]


@dataclass(frozen=True)
class Movement:
    id: int
    product_id: int
    kind: MovementKind
    quantity_milli: int
    unit_price_cents: int
    stock_before_milli: int
    stock_after_milli: int
    reference: str
    note: str
    created_at: str
    cost_unit_cents: int = 0
    cost_total_cents: int = 0
    cost_total_milli_cents: int = 0
    product_sku: str = ""
    product_name: str = ""

    @property
    def quantity(self) -> Decimal:
        return Decimal(self.quantity_milli) / 1000

    @property
    def unit_price(self) -> Decimal:
        return Decimal(self.unit_price_cents) / 100

    @property
    def total(self) -> Decimal:
        """Valor de la transacción: compra en entradas, venta en salidas."""
        return self.unit_price * self.quantity

    @property
    def stock_before(self) -> Decimal:
        return Decimal(self.stock_before_milli) / 1000

    @property
    def stock_after(self) -> Decimal:
        return Decimal(self.stock_after_milli) / 1000

    @property
    def cost_unit(self) -> Decimal:
        return Decimal(self.cost_unit_cents) / 100

    @property
    def cost_total(self) -> Decimal:
        return Decimal(self.cost_total_cents) / 100

    @property
    def cost_total_milli(self) -> Decimal:
        return Decimal(self.cost_total_milli_cents) / 100_000

    @property
    def margin(self) -> Decimal:
        if self.kind is MovementKind.IN:
            return Decimal("0")
        return self.total - self.cost_total

    @property
    def margin_milli_cents(self) -> int:
        if self.kind is MovementKind.IN:
            return 0
        return self.quantity_milli * self.unit_price_cents - self.cost_total_milli_cents


# ---------------------------------------------------------------------------
# Capas de costo y tarjeta de almacén (kardex)
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class InventoryLayer:
    id: int
    product_id: int
    movement_id: int
    quantity_received_milli: int
    quantity_remaining_milli: int
    unit_cost_cents: int
    received_at: str

    @property
    def quantity_received(self) -> Decimal:
        return Decimal(self.quantity_received_milli) / 1000

    @property
    def quantity_remaining(self) -> Decimal:
        return Decimal(self.quantity_remaining_milli) / 1000

    @property
    def unit_cost(self) -> Decimal:
        return Decimal(self.unit_cost_cents) / 100

    @property
    def remaining_value_milli_cents(self) -> int:
        return self.quantity_remaining_milli * self.unit_cost_cents

    @property
    def remaining_value(self) -> Decimal:
        return Decimal(self.remaining_value_milli_cents) / 100_000

    @property
    def initial_value_milli_cents(self) -> int:
        return self.quantity_received_milli * self.unit_cost_cents

    @property
    def initial_value(self) -> Decimal:
        return Decimal(self.initial_value_milli_cents) / 100_000


@dataclass(frozen=True)
class LayerConsumption:
    id: int
    movement_id: int
    layer_id: int
    quantity_milli: int
    unit_cost_cents: int
    layer_received_at: str = ""

    @property
    def quantity(self) -> Decimal:
        return Decimal(self.quantity_milli) / 1000

    @property
    def unit_cost(self) -> Decimal:
        return Decimal(self.unit_cost_cents) / 100

    @property
    def total_milli_cents(self) -> int:
        return self.quantity_milli * self.unit_cost_cents

    @property
    def total(self) -> Decimal:
        return Decimal(self.total_milli_cents) / 100_000


@dataclass(frozen=True)
class KardexLine:
    movement_id: int
    created_at: str
    kind: MovementKind
    reference: str
    entry_quantity_milli: int = 0
    entry_unit_cost_cents: int = 0
    entry_total_milli_cents: int = 0
    exit_quantity_milli: int = 0
    exit_unit_cost_cents: int = 0
    exit_total_milli_cents: int = 0
    sale_total_milli_cents: int = 0
    balance_quantity_milli: int = 0
    balance_value_milli_cents: int = 0

    @property
    def balance_unit_cost(self) -> Decimal:
        if self.balance_quantity_milli <= 0:
            return Decimal("0")
        return (
            Decimal(self.balance_value_milli_cents)
            / Decimal(self.balance_quantity_milli)
            / 100
        )

    @property
    def margin(self) -> Decimal:
        return (
            Decimal(self.sale_total_milli_cents - self.exit_total_milli_cents)
            / 100_000
        )


@dataclass(frozen=True)
class Kardex:
    product: Product
    method: CostMethod
    date_from: date
    date_to: date
    opening_quantity_milli: int
    opening_value_milli_cents: int
    lines: tuple[KardexLine, ...]
    entries_quantity_milli: int
    entries_total_milli_cents: int
    exits_quantity_milli: int
    exits_cost_milli_cents: int
    exits_sale_milli_cents: int
    closing_quantity_milli: int
    closing_value_milli_cents: int

    @property
    def opening_quantity(self) -> Decimal:
        return Decimal(self.opening_quantity_milli) / 1000

    @property
    def opening_value(self) -> Decimal:
        return Decimal(self.opening_value_milli_cents) / 100_000

    @property
    def entries_quantity(self) -> Decimal:
        return Decimal(self.entries_quantity_milli) / 1000

    @property
    def entries_total(self) -> Decimal:
        return Decimal(self.entries_total_milli_cents) / 100_000

    @property
    def exits_quantity(self) -> Decimal:
        return Decimal(self.exits_quantity_milli) / 1000

    @property
    def exits_cost(self) -> Decimal:
        return Decimal(self.exits_cost_milli_cents) / 100_000

    @property
    def exits_sale(self) -> Decimal:
        return Decimal(self.exits_sale_milli_cents) / 100_000

    @property
    def closing_quantity(self) -> Decimal:
        return Decimal(self.closing_quantity_milli) / 1000

    @property
    def closing_value(self) -> Decimal:
        return Decimal(self.closing_value_milli_cents) / 100_000

    @property
    def gross_margin(self) -> Decimal:
        return self.exits_sale - self.exits_cost


# ---------------------------------------------------------------------------
# Resúmenes para panel y reportes
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class InventoryMetrics:
    total_products: int
    archived_products: int
    total_units: Decimal
    inventory_value: Decimal
    retail_value: Decimal
    low_stock_count: int
    out_of_stock_count: int

    @property
    def potential_margin(self) -> Decimal:
        return self.retail_value - self.inventory_value

    @property
    def margin_percent(self) -> Decimal:
        if self.retail_value <= 0:
            return Decimal("0")
        return (self.potential_margin / self.retail_value) * 100


@dataclass(frozen=True)
class CategorySummary:
    category: str
    product_count: int
    total_units: Decimal
    inventory_value: Decimal
    retail_value: Decimal

    @property
    def potential_margin(self) -> Decimal:
        return self.retail_value - self.inventory_value
