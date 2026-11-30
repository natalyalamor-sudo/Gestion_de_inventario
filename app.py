"""Interfaz web de gestión de inventario con Streamlit.

Ejecutar con:
    streamlit run app.py
"""

from __future__ import annotations

import html
import logging
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Any, Callable

import pandas as pd
import streamlit as st

from database import Database
from formatting import (
    format_datetime,
    format_file_timestamp,
    format_money,
    format_quantity,
    format_quantity_milli,
    human_file_size,
    numeric,
    slugify,
)
from models import (
    BusinessError,
    CostMethod,
    MovementKind,
    Product,
    Settings,
    ValidationError,
)
from reports import build_inventory_workbook, build_kardex_workbook
from services import InventoryService

APP_VERSION = "2.0.0"
LOGGER = logging.getLogger("inventario")

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
)

# ---------------------------------------------------------------------------
# Arranque y utilidades generales
# ---------------------------------------------------------------------------
def _bootstrap() -> tuple[InventoryService, Settings]:
    service = InventoryService(Database())
    return service, service.get_settings()


try:
    service, settings = _bootstrap()
except Exception as exc:  # pragma: no cover - depende del entorno del usuario
    st.set_page_config(
        page_title="Error de inicio · Inventario",
        page_icon="📦",
        layout="centered",
    )
    st.error("No fue posible iniciar el sistema de inventario.")
    st.markdown(
        "Verifica que la carpeta `data/` tenga permisos de escritura y que "
        "la base de datos no esté bloqueada por otro proceso."
    )
    with st.expander("Detalle técnico"):
        st.code(f"{type(exc).__name__}: {exc}")
    st.stop()


st.set_page_config(
    page_title=f"Inventario · {settings.business_name}",
    page_icon="📦",
    layout="wide",
    initial_sidebar_state="expanded",
)


def _inject_styles() -> None:
    st.markdown(
        """
        <style>
        :root {
            --ink: #17324D;
            --teal: #0F766E;
            --teal-dark: #115E59;
            --muted: #64748B;
            --line: #DCE5EC;
            --surface: #FFFFFF;
            --canvas: #F5F7FA;
            --amber: #B45309;
        }

        html, body, [class*="css"] {
            font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto,
                         "Helvetica Neue", Arial, sans-serif;
        }

        .block-container {
            padding-top: 1.35rem;
            padding-bottom: 2.5rem;
            max-width: 1450px;
        }

        .hero {
            background: linear-gradient(115deg, #17324D 0%, #1B4A63 55%, #0F766E 100%);
            border-radius: 18px;
            padding: 1.5rem 1.8rem 1.35rem 1.8rem;
            color: #FFFFFF;
            margin-bottom: 1.1rem;
            box-shadow: 0 12px 30px rgba(23, 50, 77, 0.16);
            position: relative;
            overflow: hidden;
        }

        .hero::after {
            content: "";
            position: absolute;
            width: 240px;
            height: 240px;
            border-radius: 50%;
            right: -80px;
            top: -110px;
            background: rgba(255, 255, 255, 0.07);
        }

        .hero .eyebrow {
            font-size: 0.72rem;
            font-weight: 700;
            letter-spacing: 0.16em;
            text-transform: uppercase;
            color: #AEDCD8;
            margin-bottom: 0.35rem;
        }

        .hero h1 {
            font-size: 2rem;
            line-height: 1.15;
            margin: 0;
            color: #FFFFFF;
            letter-spacing: -0.02em;
            font-weight: 750;
        }

        .hero .meta {
            margin-top: 0.55rem;
            color: #D7E7EA;
            font-size: 0.9rem;
        }

        .brand-card {
            display: flex;
            align-items: center;
            gap: 0.75rem;
            padding: 0.8rem 0.9rem;
            border: 1px solid var(--line);
            border-radius: 14px;
            background: linear-gradient(135deg, #FFFFFF 0%, #F3F9F8 100%);
            margin-bottom: 0.9rem;
        }

        .brand-mark {
            width: 42px;
            height: 42px;
            border-radius: 11px;
            background: #0F766E;
            color: white;
            display: flex;
            align-items: center;
            justify-content: center;
            font-size: 1.2rem;
            flex: 0 0 42px;
        }

        .brand-card strong {
            display: block;
            color: var(--ink);
            font-size: 0.95rem;
            line-height: 1.25;
            word-break: break-word;
        }

        .brand-card span {
            display: block;
            color: var(--muted);
            font-size: 0.76rem;
            margin-top: 0.15rem;
        }

        .sidebar-count {
            display: flex;
            justify-content: space-between;
            align-items: center;
            border-radius: 10px;
            padding: 0.55rem 0.7rem;
            font-size: 0.82rem;
            font-weight: 600;
            margin: 0.35rem 0 0.5rem 0;
        }

        .sidebar-count.alert {
            background: #FFF4D6;
            color: #8A5A00;
            border: 1px solid #F3D790;
        }

        .sidebar-count.ok {
            background: #E8F5E9;
            color: #1B5E20;
            border: 1px solid #B9DDBB;
        }

        .sidebar-count strong {
            font-size: 1rem;
        }

        [data-testid="stMetric"] {
            background: #FFFFFF;
            border: 1px solid var(--line);
            border-radius: 14px;
            padding: 0.9rem 1rem;
            box-shadow: 0 2px 8px rgba(23, 50, 77, 0.04);
        }

        [data-testid="stMetricLabel"] {
            color: var(--muted);
        }

        [data-testid="stMetricValue"] {
            color: var(--ink);
            font-size: 1.55rem;
        }

        [data-testid="stSidebar"] {
            background: #F8FAFC;
            border-right: 1px solid var(--line);
        }

        [data-testid="stSidebar"] .block-container {
            padding-top: 1.2rem;
        }

        .stTabs [data-baseweb="tab-list"] {
            gap: 0.35rem;
            border-bottom: 1px solid var(--line);
            padding-bottom: 0;
        }

        .stTabs [data-baseweb="tab"] {
            height: 2.75rem;
            border-radius: 9px 9px 0 0;
            padding: 0 0.95rem;
            color: #475569;
            font-weight: 600;
            background: transparent;
        }

        .stTabs [aria-selected="true"] {
            background: #E6F4F1;
            color: #0F5F59;
        }

        .stTabs [data-baseweb="tab-highlight"] {
            background-color: var(--teal);
        }

        div[data-testid="stForm"] {
            border: 1px solid var(--line);
            border-radius: 14px;
            padding: 1rem 1.1rem 0.65rem 1.1rem;
            background: #FFFFFF;
        }

        div.stButton > button,
        div.stDownloadButton > button,
        div.stFormSubmitButton > button {
            border-radius: 9px;
            font-weight: 600;
        }

        div.stButton > button[kind="primary"],
        div.stDownloadButton > button[kind="primary"],
        div.stFormSubmitButton > button[kind="primary"] {
            background: #0F766E;
            border-color: #0F766E;
        }

        div.stButton > button[kind="primary"]:hover,
        div.stDownloadButton > button[kind="primary"]:hover,
        div.stFormSubmitButton > button[kind="primary"]:hover {
            background: #115E59;
            border-color: #115E59;
        }

        .small-muted {
            color: var(--muted);
            font-size: 0.82rem;
        }

        .footer {
            border-top: 1px solid var(--line);
            margin-top: 2rem;
            padding-top: 0.8rem;
            color: #8996A5;
            font-size: 0.75rem;
        }

        .callout {
            border-left: 3px solid #0F766E;
            background: #F0F9F7;
            padding: 0.65rem 0.85rem;
            border-radius: 0 8px 8px 0;
            color: #315E59;
            font-size: 0.85rem;
            margin: 0.4rem 0 0.8rem 0;
        }

        @media (max-width: 700px) {
            .hero h1 { font-size: 1.55rem; }
            .hero { padding: 1.1rem 1.2rem; }
        }
        </style>
        """,
        unsafe_allow_html=True,
    )


def _flash(kind: str, message: str) -> None:
    st.session_state["_flash_message"] = {"kind": kind, "message": message}


def _render_flash() -> None:
    payload = st.session_state.pop("_flash_message", None)
    if not payload:
        return
    renderer = getattr(st, payload.get("kind", "info"), st.info)
    renderer(payload.get("message", ""))


def _handle_action(
    action: Callable[[], Any],
    success_message: str | Callable[[Any], str],
) -> None:
    """Ejecuta una acción, informa el resultado y refresca la página."""
    try:
        result = action()
    except (ValidationError, BusinessError) as exc:
        _flash("error", str(exc))
    except Exception:
        LOGGER.exception("Error inesperado durante una acción de inventario")
        _flash(
            "error",
            "Ocurrió un error inesperado. La operación no se completó. "
            "Si persiste, revisa la consola donde corre Streamlit.",
        )
    else:
        message = (
            success_message(result)
            if callable(success_message)
            else success_message
        )
        _flash("success", message)
    st.rerun()


def _safe_render(renderer: Callable[..., None], *args: Any, **kwargs: Any) -> None:
    try:
        renderer(*args, **kwargs)
    except (ValidationError, BusinessError) as exc:
        st.error(str(exc))
    except Exception:
        LOGGER.exception("Error al cargar una sección de la interfaz")
        st.error(
            "No se pudo cargar esta sección. Revisa la base de datos o "
            "recarga la página."
        )


def _money(value: Decimal | int | float, settings: Settings) -> str:
    return format_money(value, settings.currency_symbol)


def _qty(value: Decimal | int | float, settings: Settings) -> str:
    return format_quantity(value, decimals=settings.quantity_decimals)


def _qty_milli(milli: int, settings: Settings) -> str:
    return format_quantity_milli(milli, decimals=settings.quantity_decimals)


def _qty_step(settings: Settings) -> float:
    return float(10 ** (-settings.quantity_decimals))


def _qty_format(settings: Settings) -> str:
    return f"%.{settings.quantity_decimals}f"


def _milli_money(value_milli_cents: int | Decimal, settings: Settings) -> str:
    amount = Decimal(value_milli_cents) / Decimal(100_000)
    return format_money(amount, settings.currency_symbol)


def _milli_money_number(value_milli_cents: int | Decimal) -> float:
    return numeric(Decimal(value_milli_cents) / Decimal(100_000))


def _esc(value: Any) -> str:
    return html.escape(str(value), quote=True)


# ---------------------------------------------------------------------------
# Barra lateral y encabezado
# ---------------------------------------------------------------------------
def render_sidebar(service: InventoryService, settings: Settings) -> None:
    with st.sidebar:
        st.markdown(
            f"""
            <div class="brand-card">
                <div class="brand-mark">📦</div>
                <div>
                    <strong>{_esc(settings.business_name)}</strong>
                    <span>{_esc(settings.business_type)}</span>
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )

        try:
            low_stock = service.low_stock_products()
            low_count = len(low_stock)
        except Exception:
            LOGGER.exception("No se pudieron cargar las alertas laterales")
            low_stock = []
            low_count = 0

        if low_count:
            st.markdown(
                f'<div class="sidebar-count alert">'
                f"<span>⚠️ Alertas de stock</span><strong>{low_count}</strong></div>",
                unsafe_allow_html=True,
            )
            for product in low_stock[:4]:
                st.caption(
                    f"**{product.sku}** · quedan {_qty_milli(product.stock_milli, settings)} "
                    f"{product.unit} (mín. {_qty_milli(product.min_stock_milli, settings)})"
                )
            if low_count > 4:
                st.caption(f"+ {low_count - 4} productos más con stock bajo.")
        else:
            st.markdown(
                '<div class="sidebar-count ok">'
                "<span>✓ Stock bajo control</span><strong>0</strong></div>",
                unsafe_allow_html=True,
            )
            st.caption("Ningún producto está en o por debajo de su mínimo.")

        st.divider()
        st.caption("**Cómo funciona**")
        st.caption(
            "El stock solo cambia con movimientos de entrada o salida. "
            "Cada compra crea una capa de costo y cada venta la consume según "
            "el método elegido."
        )
        st.markdown(
            f"**Costeo:** `{settings.cost_method.value}` · "
            f"{'FIFO' if settings.cost_method is CostMethod.PEPS else 'LIFO'}"
        )
        st.divider()
        st.caption(f"InventarioPro v{APP_VERSION} · SQLite local")
        try:
            st.caption(f"Base de datos: {human_file_size(service.database_size)}")
        except Exception:
            pass


def render_header(settings: Settings) -> None:
    today = datetime.now().strftime("%d/%m/%Y")
    st.markdown(
        f"""
        <div class="hero">
            <div class="eyebrow">Control de inventario · Costeo {_esc(settings.cost_method.value)}</div>
            <h1>{_esc(settings.business_name)}</h1>
            <div class="meta">{_esc(settings.business_type)} &nbsp;·&nbsp; {today} &nbsp;·&nbsp; {_esc(settings.cost_method.label)}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )


# ---------------------------------------------------------------------------
# Tablas reutilizables
# ---------------------------------------------------------------------------
def _products_dataframe(
    products: list[Product], settings: Settings
) -> tuple[pd.DataFrame, dict[str, Any]]:
    rows = [
        {
            "SKU": product.sku,
            "Producto": product.name,
            settings.category_label: product.category or "—",
            settings.variant_label: product.variant or "—",
            settings.unit_label: product.unit,
            "Stock": numeric(product.stock),
            "Mínimo": numeric(product.min_stock),
            f"Costo prom. ({settings.currency_symbol})": numeric(product.cost),
            f"Precio ({settings.currency_symbol})": numeric(product.price),
            f"Valor por capas ({settings.currency_symbol})": numeric(
                product.inventory_value
            ),
            "Estado": product.status_label,
        }
        for product in products
    ]
    df = pd.DataFrame(rows)
    config = {
        "Stock": st.column_config.NumberColumn(
            "Stock", format=_qty_format(settings)
        ),
        "Mínimo": st.column_config.NumberColumn(
            "Mínimo", format=_qty_format(settings)
        ),
        f"Costo prom. ({settings.currency_symbol})": st.column_config.NumberColumn(
            f"Costo prom. ({settings.currency_symbol})",
            format="%.2f",
            help=f"Costo promedio de las capas vigentes ({settings.cost_method.value}).",
        ),
        f"Precio ({settings.currency_symbol})": st.column_config.NumberColumn(
            f"Precio ({settings.currency_symbol})", format="%.2f"
        ),
        f"Valor por capas ({settings.currency_symbol})": st.column_config.NumberColumn(
            f"Valor por capas ({settings.currency_symbol})", format="%.2f"
        ),
    }
    return df, config


def _movements_dataframe(
    movements,
    settings: Settings,
) -> tuple[pd.DataFrame, dict[str, Any]]:
    rows = []
    for movement in movements:
        rows.append(
            {
                "Fecha": format_datetime(movement.created_at),
                "Tipo": movement.kind.label,
                "SKU": movement.product_sku,
                "Producto": movement.product_name,
                "Cantidad": numeric(movement.quantity),
                f"Precio ({settings.currency_symbol})": numeric(movement.unit_price),
                f"Total ({settings.currency_symbol})": numeric(movement.total),
                f"Costo ({settings.currency_symbol})": numeric(movement.cost_total),
                f"Margen ({settings.currency_symbol})": (
                    numeric(movement.margin)
                    if movement.kind is MovementKind.OUT
                    else None
                ),
                "Stock final": numeric(movement.stock_after),
                "Referencia": movement.reference or "—",
            }
        )
    df = pd.DataFrame(rows)
    config = {
        "Cantidad": st.column_config.NumberColumn(
            "Cantidad", format=_qty_format(settings)
        ),
        f"Precio ({settings.currency_symbol})": st.column_config.NumberColumn(
            f"Precio ({settings.currency_symbol})", format="%.2f"
        ),
        f"Total ({settings.currency_symbol})": st.column_config.NumberColumn(
            f"Total ({settings.currency_symbol})", format="%.2f"
        ),
        f"Costo ({settings.currency_symbol})": st.column_config.NumberColumn(
            f"Costo ({settings.currency_symbol})",
            format="%.2f",
            help=(
                "Costo de compra en entradas y costo de ventas calculado "
                f"con {settings.cost_method.value} en salidas."
            ),
        ),
        f"Margen ({settings.currency_symbol})": st.column_config.NumberColumn(
            f"Margen ({settings.currency_symbol})", format="%.2f"
        ),
        "Stock final": st.column_config.NumberColumn(
            "Stock final", format=_qty_format(settings)
        ),
    }
    return df, config


def _dataframe_height(rows: int, *, minimum: int = 170, maximum: int = 520) -> int:
    return min(maximum, max(minimum, 38 + rows * 35))


# ---------------------------------------------------------------------------
# Panel
# ---------------------------------------------------------------------------
def render_dashboard(service: InventoryService, settings: Settings) -> None:
    metrics = service.metrics()
    low_stock = service.low_stock_products()
    recent = service.recent_movements(8)

    st.markdown("#### Resumen del inventario")
    st.caption(
        "Una vista rápida del valor disponible, las alertas y la actividad reciente."
    )

    col1, col2, col3, col4 = st.columns(4, gap="medium")
    col1.metric(
        "Valor al costo por capas",
        _money(metrics.inventory_value, settings),
        help=(
            "Stock actual valorado con las capas de costo "
            f"{settings.cost_method.value}."
        ),
    )
    col2.metric(
        "Valor potencial de venta",
        _money(metrics.retail_value, settings),
        help="Stock actual multiplicado por el precio de venta.",
    )
    col3.metric(
        "Productos activos",
        f"{metrics.total_products:,}",
        help=f"{metrics.archived_products} productos archivados.",
    )
    col4.metric(
        "Alertas de stock",
        f"{metrics.low_stock_count:,}",
        help=f"{metrics.out_of_stock_count} productos agotados.",
    )

    st.caption(
        f"Margen potencial: **{_money(metrics.potential_margin, settings)}** "
        f"({format_quantity(metrics.margin_percent, decimals=1)}% sobre venta) · "
        f"{_qty(metrics.total_units, settings)} unidades en existencia · "
        f"{metrics.out_of_stock_count} agotados · Costeo "
        f"**{settings.cost_method.value}**."
    )

    st.write("")
    left, right = st.columns([1.45, 1.0], gap="large")

    with left:
        st.markdown("#### Alertas de stock")
        st.caption("Productos con existencias iguales o por debajo de su mínimo.")
        if low_stock:
            rows = [
                {
                    "SKU": product.sku,
                    "Producto": product.name,
                    "Stock": numeric(product.stock),
                    "Mínimo": numeric(product.min_stock),
                    "Faltante": numeric(product.missing_for_minimum),
                    f"Reposición ({settings.currency_symbol})": numeric(
                        product.missing_for_minimum * product.cost
                    ),
                }
                for product in low_stock
            ]
            df = pd.DataFrame(rows)
            st.dataframe(
                df,
                width="stretch",
                hide_index=True,
                height=_dataframe_height(len(rows), maximum=420),
                column_config={
                    "Stock": st.column_config.NumberColumn(
                        "Stock", format=_qty_format(settings)
                    ),
                    "Mínimo": st.column_config.NumberColumn(
                        "Mínimo", format=_qty_format(settings)
                    ),
                    "Faltante": st.column_config.NumberColumn(
                        "Faltante", format=_qty_format(settings)
                    ),
                    f"Reposición ({settings.currency_symbol})": st.column_config.NumberColumn(
                        f"Reposición ({settings.currency_symbol})", format="%.2f"
                    ),
                },
            )
            st.caption(
                "Registra una entrada desde **Movimientos** para reponer el stock."
            )
        elif metrics.total_products == 0:
            st.info("Aún no hay productos. Agrega el primero en la pestaña Productos.")
        else:
            st.success("Todo en orden: no hay productos por debajo de su mínimo.")

    with right:
        st.markdown("#### Últimos movimientos")
        st.caption("Actividad más reciente del inventario.")
        if recent:
            rows = [
                {
                    "Fecha": format_datetime(movement.created_at),
                    "Tipo": movement.kind.label,
                    "Producto": movement.product_name,
                    "Cant.": numeric(movement.quantity),
                    f"Total ({settings.currency_symbol})": numeric(movement.total),
                }
                for movement in recent
            ]
            df = pd.DataFrame(rows)
            st.dataframe(
                df,
                width="stretch",
                hide_index=True,
                height=_dataframe_height(len(rows), maximum=420),
                column_config={
                    "Cant.": st.column_config.NumberColumn(
                        "Cant.", format=_qty_format(settings)
                    ),
                    f"Total ({settings.currency_symbol})": st.column_config.NumberColumn(
                        f"Total ({settings.currency_symbol})", format="%.2f"
                    ),
                },
            )
        else:
            st.info("Todavía no se han registrado entradas ni salidas.")

    if metrics.low_stock_count:
        st.warning(
            f"Hay {metrics.low_stock_count} producto(s) que requieren atención. "
            "Revisa el panel de alertas antes de registrar nuevas ventas."
        )


# ---------------------------------------------------------------------------
# Productos
# ---------------------------------------------------------------------------
def _create_product_section(service: InventoryService, settings: Settings) -> None:
    active_products = service.list_products(status="active")
    version = int(st.session_state.get("_create_form_version", 0))

    with st.expander("➕ Agregar producto", expanded=not active_products):
        st.caption(
            "El stock inicial genera automáticamente una entrada y la primera "
            f"capa de costo. El método actual es {settings.cost_method.value}."
        )
        with st.form(f"create_product_form_{version}"):
            row1 = st.columns(2, gap="medium")
            sku = row1[0].text_input(
                "SKU *",
                placeholder="Ej. CAL-001",
                max_chars=40,
                key=f"new_sku_{version}",
            )
            name = row1[1].text_input(
                "Nombre del producto *",
                placeholder="Ej. Zapato casual de piel",
                max_chars=120,
                key=f"new_name_{version}",
            )

            row2 = st.columns(2, gap="medium")
            category = row2[0].text_input(
                settings.category_label,
                placeholder="Ej. Calzado",
                max_chars=60,
                key=f"new_category_{version}",
            )
            variant = row2[1].text_input(
                settings.variant_label,
                placeholder="Ej. Talla 27 / Negro",
                max_chars=60,
                key=f"new_variant_{version}",
            )

            row3 = st.columns(3, gap="medium")
            unit = row3[0].text_input(
                settings.unit_label,
                value="pza",
                max_chars=20,
                help="Ej. pza, par, caja, kg, metro, litro.",
                key=f"new_unit_{version}",
            )
            cost = row3[1].number_input(
                f"Costo unitario inicial ({settings.currency_symbol}) *",
                min_value=0.0,
                value=0.0,
                step=0.01,
                format="%.2f",
                help="Costo del lote inicial. Debe ser mayor que cero.",
                key=f"new_cost_{version}",
            )
            price = row3[2].number_input(
                f"Precio de venta ({settings.currency_symbol}) *",
                min_value=0.0,
                value=0.0,
                step=0.01,
                format="%.2f",
                help="Debe ser mayor que cero.",
                key=f"new_price_{version}",
            )

            row4 = st.columns(2, gap="medium")
            initial_stock = row4[0].number_input(
                "Stock inicial",
                min_value=0.0,
                value=0.0,
                step=_qty_step(settings),
                format=_qty_format(settings),
                key=f"new_stock_{version}",
            )
            min_stock = row4[1].number_input(
                "Stock mínimo",
                min_value=0.0,
                value=0.0,
                step=_qty_step(settings),
                format=_qty_format(settings),
                help="Se mostrará una alerta cuando el stock llegue a este valor.",
                key=f"new_min_stock_{version}",
            )

            submitted = st.form_submit_button(
                "Guardar producto",
                type="primary",
                width="stretch",
            )

        if submitted:
            try:
                product = service.create_product(
                    sku=sku,
                    name=name,
                    category=category,
                    variant=variant,
                    unit=unit,
                    cost=cost,
                    price=price,
                    initial_stock=initial_stock,
                    min_stock=min_stock,
                )
            except (ValidationError, BusinessError) as exc:
                st.error(str(exc))
            except Exception:
                LOGGER.exception("Error al crear producto")
                st.error(
                    "No se pudo crear el producto por un error inesperado. "
                    "Revisa la consola e inténtalo de nuevo."
                )
            else:
                st.session_state["_create_form_version"] = version + 1
                _flash(
                    "success",
                    f"Producto {product.sku} creado con su primera capa de costo. "
                    f"Stock inicial: {_qty(product.stock, settings)} {product.unit}.",
                )
                st.rerun()


def _edit_product_section(service: InventoryService, settings: Settings) -> None:
    active_products = service.list_products(status="active")
    if not active_products:
        return

    with st.expander("✏️ Editar o eliminar un producto"):
        labels = {
            product.id: (
                f"{product.sku} · {product.name} · "
                f"stock {_qty(product.stock, settings)} {product.unit}"
            )
            for product in active_products
        }
        selected_id = st.selectbox(
            "Selecciona un producto",
            options=[product.id for product in active_products],
            format_func=lambda product_id: labels[product_id],
            key="manage_product_id",
        )
        try:
            product = service.get_product(int(selected_id))
        except (ValidationError, BusinessError) as exc:
            st.error(str(exc))
            return

        st.caption(
            f"Stock actual: **{_qty(product.stock, settings)} {product.unit}**. "
            f"Costo promedio por capas: **{_money(product.cost, settings)}**. "
            "El stock y su costo se calculan con movimientos; no se editan aquí."
        )

        edit_col, danger_col = st.columns([1.6, 1.0], gap="large")

        with edit_col:
            st.markdown("**Datos del producto**")
            with st.form(f"edit_product_form_{product.id}"):
                row1 = st.columns(2, gap="medium")
                sku = row1[0].text_input(
                    "SKU *",
                    value=product.sku,
                    max_chars=40,
                    key=f"edit_sku_{product.id}",
                )
                name = row1[1].text_input(
                    "Nombre del producto *",
                    value=product.name,
                    max_chars=120,
                    key=f"edit_name_{product.id}",
                )

                row2 = st.columns(2, gap="medium")
                category = row2[0].text_input(
                    settings.category_label,
                    value=product.category,
                    max_chars=60,
                    key=f"edit_category_{product.id}",
                )
                variant = row2[1].text_input(
                    settings.variant_label,
                    value=product.variant,
                    max_chars=60,
                    key=f"edit_variant_{product.id}",
                )

                row3 = st.columns(3, gap="medium")
                unit = row3[0].text_input(
                    settings.unit_label,
                    value=product.unit,
                    max_chars=20,
                    key=f"edit_unit_{product.id}",
                )
                cost = row3[1].number_input(
                    f"Costo promedio ({settings.currency_symbol})",
                    min_value=0.0,
                    value=float(product.cost),
                    step=0.01,
                    format="%.2f",
                    disabled=product.stock_milli > 0,
                    help=(
                        f"Calculado automáticamente con las capas "
                        f"{settings.cost_method.value}."
                        if product.stock_milli > 0
                        else "Editable porque el producto no tiene existencias."
                    ),
                    key=f"edit_cost_{product.id}",
                )
                price = row3[2].number_input(
                    f"Precio ({settings.currency_symbol}) *",
                    min_value=0.0,
                    value=float(product.price),
                    step=0.01,
                    format="%.2f",
                    key=f"edit_price_{product.id}",
                )

                min_stock = st.number_input(
                    "Stock mínimo",
                    min_value=0.0,
                    value=float(product.min_stock),
                    step=_qty_step(settings),
                    format=_qty_format(settings),
                    key=f"edit_min_stock_{product.id}",
                )

                saved = st.form_submit_button(
                    "Guardar cambios",
                    type="primary",
                    width="stretch",
                )

            if saved:
                try:
                    updated = service.update_product(
                        product.id,
                        sku=sku,
                        name=name,
                        category=category,
                        variant=variant,
                        unit=unit,
                        cost=cost if product.stock_milli == 0 else None,
                        price=price,
                        min_stock=min_stock,
                    )
                except (ValidationError, BusinessError) as exc:
                    st.error(str(exc))
                except Exception:
                    LOGGER.exception("Error al editar producto %s", product.id)
                    st.error(
                        "No se pudo guardar el producto por un error inesperado. "
                        "Inténtalo de nuevo."
                    )
                else:
                    _flash("success", f"Producto {updated.sku} actualizado.")
                    st.rerun()

        with danger_col:
            st.markdown("**Eliminar producto**")
            movement_count = service.movement_count_for_product(product.id)
            if movement_count:
                st.caption(
                    f"Este producto tiene {movement_count:,} movimiento(s). "
                    "Se archivará para conservar el historial y podrás restaurarlo."
                )
            else:
                st.caption(
                    "Este producto no tiene movimientos. Se eliminará "
                    "definitivamente de la base de datos."
                )
            confirmed = st.checkbox(
                "Confirmo que deseo eliminar este producto",
                key=f"delete_confirm_{product.id}",
            )
            if st.button(
                "Eliminar producto",
                disabled=not confirmed,
                width="stretch",
                key=f"delete_product_{product.id}",
            ):
                _handle_action(
                    lambda: service.delete_product(product.id),
                    lambda result: (
                        "Producto eliminado definitivamente."
                        if result == "deleted"
                        else "Producto archivado. El historial de movimientos se conservó."
                    ),
                )

    archived = service.list_products(status="archived")
    if archived:
        with st.expander(f"🗂️ Productos archivados ({len(archived)})"):
            st.caption(
                "Los productos archivados no aparecen en el catálogo activo, "
                "pero conservan su historial. Puedes restaurarlos cuando quieras."
            )
            archived_labels = {
                product.id: f"{product.sku} · {product.name}" for product in archived
            }
            archived_id = st.selectbox(
                "Producto archivado",
                options=[product.id for product in archived],
                format_func=lambda product_id: archived_labels[product_id],
                key="archived_product_id",
            )
            if st.button(
                "Restaurar producto",
                width="stretch",
                key="restore_product_button",
            ):
                _handle_action(
                    lambda: service.restore_product(int(archived_id)),
                    lambda product: f"Producto {product.sku} restaurado.",
                )


def render_products(service: InventoryService, settings: Settings) -> None:
    st.markdown("#### Catálogo de productos")
    st.caption(
        "Administra tus productos, sus precios, su stock mínimo y la variante "
        "que distingue a cada artículo."
    )

    filter1, filter2, filter3 = st.columns([2.2, 1.2, 1.2], gap="medium")
    search = filter1.text_input(
        "Buscar",
        placeholder="SKU, nombre, categoría, variante...",
        key="product_search",
    )
    categories = service.categories()
    category = filter2.selectbox(
        settings.category_label,
        options=["Todas"] + categories,
        key="product_category_filter",
    )
    status_label = filter3.selectbox(
        "Estado",
        options=["Activos", "Archivados", "Todos"],
        key="product_status_filter",
    )
    status_map = {"Activos": "active", "Archivados": "archived", "Todos": "all"}
    products = service.list_products(
        search=search,
        category="" if category == "Todas" else category,
        status=status_map[status_label],
    )

    _create_product_section(service, settings)

    st.write("")
    title_col, count_col = st.columns([3, 1])
    title_col.markdown("#### Productos")
    count_col.markdown(
        f"<div style='text-align:right;color:#64748B;font-size:.85rem;"
        f"padding-top:.35rem'>{len(products):,} resultado(s)</div>",
        unsafe_allow_html=True,
    )

    if not products:
        st.info(
            "No hay productos que coincidan con los filtros. "
            "Cambia la búsqueda o agrega un producto."
        )
    else:
        df, config = _products_dataframe(products, settings)
        st.dataframe(
            df,
            width="stretch",
            hide_index=True,
            height=_dataframe_height(len(products), maximum=560),
            column_config=config,
        )
        total_value = sum(
            (product.inventory_value for product in products), Decimal("0")
        )
        st.caption(
            f"Valor de los resultados por capas {settings.cost_method.value}: "
            f"**{_money(total_value, settings)}**."
        )

    if status_map[status_label] != "archived":
        _edit_product_section(service, settings)


# ---------------------------------------------------------------------------
# Movimientos
# ---------------------------------------------------------------------------
def render_movements(service: InventoryService, settings: Settings) -> None:
    st.markdown("#### Registrar movimiento")
    st.caption(
        "Cada entrada suma stock y cada salida lo descuenta de forma automática. "
        "No es posible vender más de lo disponible."
    )

    active_products = service.list_products(status="active")
    if not active_products:
        st.info(
            "Primero agrega un producto en la pestaña **Productos** para poder "
            "registrar movimientos."
        )
        return

    labels = {
        product.id: (
            f"{product.sku} · {product.name} · "
            f"stock {_qty(product.stock, settings)} {product.unit}"
        )
        for product in active_products
    }
    with st.container(border=True):
        selector_col, kind_col = st.columns([2.2, 1.0], gap="large")
        with selector_col:
            selected_id = st.selectbox(
                "Producto",
                options=[product.id for product in active_products],
                format_func=lambda product_id: labels[product_id],
                key="movement_product_id",
            )
        with kind_col:
            kind_label = st.radio(
                "Tipo de movimiento",
                options=["Entrada", "Salida"],
                horizontal=True,
                key="movement_kind_label",
            )
        product = service.get_product(int(selected_id))
        kind = MovementKind.IN if kind_label == "Entrada" else MovementKind.OUT

        left, right = st.columns([1.5, 1.0], gap="large")

        with left:
            if kind is MovementKind.OUT and product.stock_milli <= 0:
                st.warning(
                    "Este producto no tiene existencias. Registra una entrada "
                    "antes de intentar una salida."
                )
            else:
                is_entry = kind is MovementKind.IN
                default_price = product.cost if is_entry else product.price
                max_quantity = (
                    float(product.stock) if not is_entry else None
                )
                step = _qty_step(settings)
                if max_quantity is not None and max_quantity < step:
                    st.warning(
                        "El stock disponible es menor que la precisión configurada "
                        "para cantidades. Aumenta los decimales en Configuración "
                        "para registrar esta salida."
                    )
                else:
                    st.caption(
                        f"Costeo **{settings.cost_method.value}**: "
                        f"{settings.cost_method.description} "
                        "Las compras crean capas y las ventas las consumen."
                    )
                    default_quantity = 1.0
                    if max_quantity is not None and max_quantity < default_quantity:
                        default_quantity = max_quantity

                    with st.form(f"movement_form_{kind.value}_{product.id}"):
                        qty_col, price_col = st.columns(2, gap="medium")
                        quantity = qty_col.number_input(
                            f"Cantidad ({product.unit}) *",
                            min_value=step,
                            max_value=max_quantity,
                            value=default_quantity,
                            step=step,
                            format=_qty_format(settings),
                            key=f"movement_qty_{kind.value}_{product.id}",
                        )
                        unit_price = price_col.number_input(
                            (
                                f"Costo unitario ({settings.currency_symbol}) *"
                                if is_entry
                                else f"Precio de venta ({settings.currency_symbol}) *"
                            ),
                            min_value=0.01,
                            value=float(default_price),
                            step=0.01,
                            format="%.2f",
                            help=(
                                "Se registrará como una nueva capa de costo."
                                if is_entry
                                else "El costo de venta se calculará con las capas "
                                f"existentes usando {settings.cost_method.value}."
                            ),
                            key=f"movement_price_{kind.value}_{product.id}",
                        )
                        reference = st.text_input(
                            "Referencia / documento",
                            placeholder=(
                                "Factura de compra, proveedor..."
                                if is_entry
                                else "Ticket, factura, cliente..."
                            ),
                            max_chars=80,
                            key=f"movement_reference_{kind.value}_{product.id}",
                        )
                        note = st.text_area(
                            "Nota (opcional)",
                            placeholder="Detalle adicional del movimiento.",
                            max_chars=500,
                            height=90,
                            key=f"movement_note_{kind.value}_{product.id}",
                        )
                        submitted = st.form_submit_button(
                            f"Registrar {kind.label.lower()}",
                            type="primary",
                            width="stretch",
                        )

                    if submitted:
                        try:
                            movement, updated = service.register_movement(
                                product_id=product.id,
                                kind=kind,
                                quantity=quantity,
                                unit_price=unit_price,
                                reference=reference,
                                note=note,
                            )
                        except (ValidationError, BusinessError) as exc:
                            st.error(str(exc))
                        except Exception:
                            LOGGER.exception(
                                "Error al registrar movimiento del producto %s",
                                product.id,
                            )
                            st.error(
                                "No se pudo registrar el movimiento por un error "
                                "inesperado. No se modificó el stock."
                            )
                        else:
                            extra = ""
                            if movement.kind is MovementKind.OUT:
                                extra = (
                                    f" Costo de venta ({settings.cost_method.value}): "
                                    f"{_money(movement.cost_total, settings)}; "
                                    f"margen: {_money(movement.margin, settings)}."
                                )
                            _flash(
                                "success",
                                f"{movement.kind.label} registrada para "
                                f"{updated.sku}: {_qty_milli(movement.quantity_milli, settings)} "
                                f"{updated.unit}. Stock actual: "
                                f"{_qty_milli(updated.stock_milli, settings)} {updated.unit}."
                                f"{extra}",
                            )
                            st.rerun()

        with right:
            with st.container(border=True):
                st.markdown("**Producto seleccionado**")
                st.write(f"{product.sku} · {product.name}")
                st.metric(
                    "Stock actual",
                    f"{_qty_milli(product.stock_milli, settings)} {product.unit}",
                )
                st.caption(
                    f"Mínimo: {_qty_milli(product.min_stock_milli, settings)} "
                    f"{product.unit} · Costo: {_money(product.cost, settings)} · "
                    f"Precio: {_money(product.price, settings)}"
                )
                if product.is_low_stock:
                    st.warning("Este producto está en o por debajo de su mínimo.")
                else:
                    st.success("Existencias por encima del mínimo.")

            recent = service.movements_for_product(product.id, limit=4)
            if recent:
                st.caption("Últimos movimientos del producto")
                for movement in recent:
                    sign = "+" if movement.kind is MovementKind.IN else "−"
                    st.caption(
                        f"{format_datetime(movement.created_at)} · "
                        f"{movement.kind.label} {sign}"
                        f"{_qty_milli(movement.quantity_milli, settings)} "
                        f"{product.unit} · stock final "
                        f"{_qty_milli(movement.stock_after_milli, settings)}"
                    )

    st.divider()
    _render_movement_history(service, settings)


def _render_movement_history(
    service: InventoryService, settings: Settings
) -> None:
    st.markdown("#### Historial de movimientos")
    st.caption("Consulta entradas y salidas por periodo, tipo o producto.")

    filter1, filter2, filter3, filter4 = st.columns(
        [1.0, 1.0, 1.1, 1.8], gap="medium"
    )
    date_from = filter1.date_input(
        "Desde",
        value=date.today() - timedelta(days=30),
        key="history_date_from",
    )
    date_to = filter2.date_input(
        "Hasta",
        value=date.today(),
        key="history_date_to",
    )
    kind_filter = filter3.selectbox(
        "Tipo",
        options=["Todos", "Entradas", "Salidas"],
        key="history_kind",
    )
    search = filter4.text_input(
        "Buscar en movimientos",
        placeholder="SKU, producto, referencia...",
        key="history_search",
    )

    if date_from > date_to:
        st.error("La fecha inicial no puede ser posterior a la fecha final.")
        return

    kind = None
    if kind_filter == "Entradas":
        kind = MovementKind.IN
    elif kind_filter == "Salidas":
        kind = MovementKind.OUT

    movements = service.list_movements(
        date_from=date_from,
        date_to=date_to,
        kind=kind,
        search=search,
        limit=1000,
    )

    st.caption(
        f"{len(movements):,} movimiento(s) encontrados. "
        "Se muestran hasta 1,000; el reporte Excel incluye el periodo completo."
    )
    if not movements:
        st.info("No hay movimientos que coincidan con los filtros.")
        return

    df, config = _movements_dataframe(movements, settings)
    st.dataframe(
        df,
        width="stretch",
        hide_index=True,
        height=_dataframe_height(len(movements), maximum=480),
        column_config=config,
    )


# ---------------------------------------------------------------------------
# Kardex / tarjetas de almacén
# ---------------------------------------------------------------------------
def render_kardex(service: InventoryService, settings: Settings) -> None:
    st.markdown("#### Tarjetas de almacén · Kardex")
    st.caption(
        "Entradas, salidas, saldo y costo de cada producto, con el detalle de "
        "las capas consumidas por el método de costeo elegido."
    )

    all_products = service.list_products(status="all")
    if not all_products:
        st.info("Agrega productos y registra movimientos para generar su kardex.")
        return

    product_labels = {
        product.id: (
            f"{product.sku} · {product.name} · "
            f"stock {_qty(product.stock, settings)} {product.unit}"
            + (" · archivado" if not product.is_active else "")
        )
        for product in all_products
    }
    selector_col, date_col1, date_col2 = st.columns([2.2, 1.0, 1.0], gap="medium")
    with selector_col:
        selected_id = st.selectbox(
            "Producto",
            options=[product.id for product in all_products],
            format_func=lambda product_id: product_labels[product_id],
            key="kardex_product_id",
        )
    date_from = date_col1.date_input(
        "Desde",
        value=date.today().replace(day=1),
        key="kardex_date_from",
    )
    date_to = date_col2.date_input(
        "Hasta",
        value=date.today(),
        key="kardex_date_to",
    )
    if date_from > date_to:
        st.error("La fecha inicial no puede ser posterior a la fecha final.")
        return

    product = service.get_product(int(selected_id))
    kardex = service.get_kardex(product.id, date_from, date_to)
    layers = service.active_layers(product.id)

    st.markdown(
        f'<div class="callout"><strong>Método {settings.cost_method.value}</strong> · '
        f"{_esc(settings.cost_method.description)}</div>",
        unsafe_allow_html=True,
    )

    summary1, summary2, summary3, summary4 = st.columns(4, gap="medium")
    summary1.metric(
        "Saldo inicial",
        _milli_money(kardex.opening_value_milli_cents, settings),
        help=(
            f"{_qty_milli(kardex.opening_quantity_milli, settings)} "
            f"{product.unit} al inicio del periodo."
        ),
    )
    summary2.metric(
        "Entradas del periodo",
        _milli_money(kardex.entries_total_milli_cents, settings),
        help=(
            f"{_qty_milli(kardex.entries_quantity_milli, settings)} "
            f"{product.unit} compradas o ingresadas."
        ),
    )
    summary3.metric(
        "Costo de ventas",
        _milli_money(kardex.exits_cost_milli_cents, settings),
        help=(
            f"{_qty_milli(kardex.exits_quantity_milli, settings)} "
            f"{product.unit} vendidas o retiradas."
        ),
    )
    summary4.metric(
        "Saldo final",
        _milli_money(kardex.closing_value_milli_cents, settings),
        help=(
            f"{_qty_milli(kardex.closing_quantity_milli, settings)} "
            f"{product.unit} al cierre del periodo."
        ),
    )
    st.caption(
        f"Ventas del periodo: **{_money(kardex.exits_sale, settings)}** · "
        f"Margen bruto: **{_money(kardex.gross_margin, settings)}** · "
        f"Saldo final: {_qty_milli(kardex.closing_quantity_milli, settings)} "
        f"{product.unit}."
    )

    st.markdown("##### Movimientos y saldos")
    currency = settings.currency_symbol
    unit_label = product.unit
    columns = {
        "entry_qty": f"Entrada ({unit_label})",
        "entry_unit": f"Costo unit. entrada ({currency})",
        "entry_total": f"Entrada total ({currency})",
        "exit_qty": f"Salida ({unit_label})",
        "exit_unit": f"Costo unit. salida ({currency})",
        "exit_total": f"Salida total ({currency})",
        "balance_qty": f"Saldo ({unit_label})",
        "balance_unit": f"Costo unit. saldo ({currency})",
        "balance_total": f"Saldo total ({currency})",
    }
    opening_unit = (
        kardex.opening_value / kardex.opening_quantity
        if kardex.opening_quantity > 0
        else Decimal("0")
    )
    rows: list[dict[str, Any]] = [
        {
            "Fecha": "—",
            "Tipo": "Saldo inicial",
            "Referencia": "—",
            columns["entry_qty"]: None,
            columns["entry_unit"]: None,
            columns["entry_total"]: None,
            columns["exit_qty"]: None,
            columns["exit_unit"]: None,
            columns["exit_total"]: None,
            columns["balance_qty"]: numeric(kardex.opening_quantity),
            columns["balance_unit"]: numeric(opening_unit),
            columns["balance_total"]: _milli_money_number(
                kardex.opening_value_milli_cents
            ),
        }
    ]
    for line in kardex.lines:
        rows.append(
            {
                "Fecha": format_datetime(line.created_at),
                "Tipo": line.kind.label,
                "Referencia": line.reference or "—",
                columns["entry_qty"]: (
                    numeric(Decimal(line.entry_quantity_milli) / 1000)
                    if line.entry_quantity_milli
                    else None
                ),
                columns["entry_unit"]: (
                    numeric(Decimal(line.entry_unit_cost_cents) / 100)
                    if line.entry_quantity_milli
                    else None
                ),
                columns["entry_total"]: (
                    _milli_money_number(line.entry_total_milli_cents)
                    if line.entry_quantity_milli
                    else None
                ),
                columns["exit_qty"]: (
                    numeric(Decimal(line.exit_quantity_milli) / 1000)
                    if line.exit_quantity_milli
                    else None
                ),
                columns["exit_unit"]: (
                    numeric(Decimal(line.exit_unit_cost_cents) / 100)
                    if line.exit_quantity_milli
                    else None
                ),
                columns["exit_total"]: (
                    _milli_money_number(line.exit_total_milli_cents)
                    if line.exit_quantity_milli
                    else None
                ),
                columns["balance_qty"]: numeric(
                    Decimal(line.balance_quantity_milli) / 1000
                ),
                columns["balance_unit"]: numeric(line.balance_unit_cost),
                columns["balance_total"]: _milli_money_number(
                    line.balance_value_milli_cents
                ),
            }
        )

    card_df = pd.DataFrame(rows)
    st.dataframe(
        card_df,
        width="stretch",
        hide_index=True,
        height=_dataframe_height(len(rows), minimum=220, maximum=560),
        column_config={
            columns["entry_qty"]: st.column_config.NumberColumn(
                columns["entry_qty"], format=_qty_format(settings)
            ),
            columns["exit_qty"]: st.column_config.NumberColumn(
                columns["exit_qty"], format=_qty_format(settings)
            ),
            columns["balance_qty"]: st.column_config.NumberColumn(
                columns["balance_qty"], format=_qty_format(settings)
            ),
            columns["entry_unit"]: st.column_config.NumberColumn(
                columns["entry_unit"], format="%.2f"
            ),
            columns["exit_unit"]: st.column_config.NumberColumn(
                columns["exit_unit"], format="%.2f"
            ),
            columns["balance_unit"]: st.column_config.NumberColumn(
                columns["balance_unit"], format="%.2f"
            ),
            columns["entry_total"]: st.column_config.NumberColumn(
                columns["entry_total"], format="%.2f"
            ),
            columns["exit_total"]: st.column_config.NumberColumn(
                columns["exit_total"], format="%.2f"
            ),
            columns["balance_total"]: st.column_config.NumberColumn(
                columns["balance_total"], format="%.2f"
            ),
        },
    )

    layers_col, consumptions_col = st.columns([1.0, 1.0], gap="large")

    with layers_col:
        st.markdown("##### Capas de costo vigentes")
        st.caption("Lotes que forman el saldo actual del producto.")
        if not layers:
            st.info("No hay capas vigentes para este producto.")
        else:
            layer_rows = [
                {
                    "Entrada": format_datetime(layer.received_at),
                    "Mov.": f"#{layer.movement_id}",
                    "Recibido": numeric(layer.quantity_received),
                    "Disponible": numeric(layer.quantity_remaining),
                    f"Costo unit. ({currency})": numeric(layer.unit_cost),
                    f"Valor ({currency})": numeric(layer.remaining_value),
                }
                for layer in layers
            ]
            layer_df = pd.DataFrame(layer_rows)
            st.dataframe(
                layer_df,
                width="stretch",
                hide_index=True,
                height=_dataframe_height(len(layer_rows), maximum=330),
                column_config={
                    "Recibido": st.column_config.NumberColumn(
                        "Recibido", format=_qty_format(settings)
                    ),
                    "Disponible": st.column_config.NumberColumn(
                        "Disponible", format=_qty_format(settings)
                    ),
                    f"Costo unit. ({currency})": st.column_config.NumberColumn(
                        f"Costo unit. ({currency})", format="%.2f"
                    ),
                    f"Valor ({currency})": st.column_config.NumberColumn(
                        f"Valor ({currency})", format="%.2f"
                    ),
                },
            )

    with consumptions_col:
        st.markdown("##### Detalle de capas consumidas")
        exit_lines = [
            line for line in kardex.lines if line.kind is MovementKind.OUT
        ]
        if not exit_lines:
            st.info("No hay salidas en el periodo para mostrar consumos.")
        else:
            exit_map = {line.movement_id: line for line in exit_lines}
            selected_exit = st.selectbox(
                "Salida a inspeccionar",
                options=[line.movement_id for line in exit_lines],
                format_func=lambda movement_id: (
                    f"#{movement_id} · "
                    f"{format_datetime(exit_map[movement_id].created_at)} · "
                    f"{_qty_milli(exit_map[movement_id].exit_quantity_milli, settings)} "
                    f"{product.unit}"
                ),
                key=f"kardex_exit_id_{product.id}_{date_from.isoformat()}_{date_to.isoformat()}",
            )
            consumptions = service.layer_consumptions(int(selected_exit))
            consumption_rows = [
                {
                    "Lote / entrada": format_datetime(item.layer_received_at),
                    f"Cantidad ({unit_label})": numeric(item.quantity),
                    f"Costo unit. ({currency})": numeric(item.unit_cost),
                    f"Costo total ({currency})": numeric(item.total),
                }
                for item in consumptions
            ]
            st.dataframe(
                pd.DataFrame(consumption_rows),
                width="stretch",
                hide_index=True,
                height=_dataframe_height(len(consumption_rows), maximum=300),
                column_config={
                    f"Cantidad ({unit_label})": st.column_config.NumberColumn(
                        f"Cantidad ({unit_label})", format=_qty_format(settings)
                    ),
                    f"Costo unit. ({currency})": st.column_config.NumberColumn(
                        f"Costo unit. ({currency})", format="%.2f"
                    ),
                    f"Costo total ({currency})": st.column_config.NumberColumn(
                        f"Costo total ({currency})", format="%.2f"
                    ),
                },
            )
            st.caption(
                "PEPS consume primero las capas más antiguas; UEPS consume "
                "primero las más recientes."
            )

    st.divider()
    export_col, note_col = st.columns([1.0, 2.0], gap="large")
    generate = export_col.button(
        "Generar tarjeta Excel",
        type="primary",
        width="stretch",
        key="kardex_generate_excel",
    )
    note_col.caption(
        "El archivo incluye la tarjeta del periodo, las capas vigentes y el "
        "detalle de consumos de cada salida."
    )
    if generate:
        with st.spinner("Preparando la tarjeta de almacén..."):
            try:
                content, filename = build_kardex_workbook(
                    service, product.id, date_from, date_to
                )
            except (ValidationError, BusinessError) as exc:
                st.error(str(exc))
            except Exception:
                LOGGER.exception("Error al generar la tarjeta de almacén")
                st.error(
                    "No se pudo generar el archivo. Revisa la consola e "
                    "inténtalo de nuevo."
                )
            else:
                st.session_state["_kardex_file"] = {
                    "content": content,
                    "filename": filename,
                    "sku": product.sku,
                    "date_from": date_from.isoformat(),
                    "date_to": date_to.isoformat(),
                    "method": settings.cost_method.value,
                }

    kardex_file = st.session_state.get("_kardex_file")
    if kardex_file:
        st.success(
            f"Tarjeta lista para {kardex_file['sku']} · "
            f"periodo {kardex_file['date_from']} al {kardex_file['date_to']} · "
            f"costeo {kardex_file['method']}."
        )
        st.download_button(
            "⬇️ Descargar tarjeta de almacén (.xlsx)",
            data=kardex_file["content"],
            file_name=kardex_file["filename"],
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            type="primary",
            width="stretch",
            key="kardex_download_excel",
        )


# ---------------------------------------------------------------------------
# Reportes
# ---------------------------------------------------------------------------
def render_reports(service: InventoryService, settings: Settings) -> None:
    metrics = service.metrics()
    low_stock = service.low_stock_products()
    categories = service.category_summary()

    st.markdown("#### Valoración y exportación")
    st.caption(
        "Valoración por capas de costo PEPS/UEPS, reporte general y tarjetas "
        "de almacén individuales."
    )

    col1, col2, col3 = st.columns(3, gap="medium")
    col1.metric(
        "Valor al costo por capas",
        _money(metrics.inventory_value, settings),
        help=f"Método {settings.cost_method.value}.",
    )
    col2.metric("Valor de venta potencial", _money(metrics.retail_value, settings))
    col3.metric("Productos con alerta", f"{metrics.low_stock_count:,}")

    if categories:
        st.write("")
        st.markdown("##### Distribución por categoría")
        rows = [
            {
                settings.category_label: category.category,
                "Productos": category.product_count,
                "Unidades": numeric(category.total_units),
                f"Valor costo ({settings.currency_symbol})": numeric(
                    category.inventory_value
                ),
                f"Valor venta ({settings.currency_symbol})": numeric(
                    category.retail_value
                ),
                f"Margen ({settings.currency_symbol})": numeric(
                    category.potential_margin
                ),
            }
            for category in categories
        ]
        df = pd.DataFrame(rows)
        st.dataframe(
            df,
            width="stretch",
            hide_index=True,
            height=_dataframe_height(len(rows), maximum=300),
            column_config={
                "Unidades": st.column_config.NumberColumn(
                    "Unidades", format=_qty_format(settings)
                ),
                f"Valor costo ({settings.currency_symbol})": st.column_config.NumberColumn(
                    f"Valor costo ({settings.currency_symbol})", format="%.2f"
                ),
                f"Valor venta ({settings.currency_symbol})": st.column_config.NumberColumn(
                    f"Valor venta ({settings.currency_symbol})", format="%.2f"
                ),
                f"Margen ({settings.currency_symbol})": st.column_config.NumberColumn(
                    f"Margen ({settings.currency_symbol})", format="%.2f"
                ),
            },
        )

    if low_stock:
        st.warning(
            f"El reporte incluirá {len(low_stock)} producto(s) en la hoja de alertas."
        )

    st.divider()
    st.markdown("##### Generar reporte Excel")
    st.markdown(
        '<div class="callout">El archivo incluye la valoración con capas '
        f'<strong>{_esc(settings.cost_method.value)}</strong>, costo de ventas, '
        "margen bruto y 5 hojas: <strong>Resumen</strong>, "
        "<strong>Inventario</strong>, <strong>Alertas</strong>, "
        "<strong>Movimientos</strong> y <strong>Por categoría</strong>. "
        "Para una tarjeta individual usa la pestaña <strong>Kardex</strong>.</div>",
        unsafe_allow_html=True,
    )

    date1, date2, action_col = st.columns([1.0, 1.0, 1.4], gap="medium")
    date_from = date1.date_input(
        "Movimientos desde",
        value=date.today().replace(day=1),
        key="report_date_from",
    )
    date_to = date2.date_input(
        "Movimientos hasta",
        value=date.today(),
        key="report_date_to",
    )
    generate = action_col.button(
        "Generar archivo Excel",
        type="primary",
        width="stretch",
        key="generate_report_button",
    )

    if date_from > date_to:
        st.error("La fecha inicial no puede ser posterior a la fecha final.")
        return

    if generate:
        with st.spinner("Preparando el reporte..."):
            try:
                content, filename = build_inventory_workbook(
                    service, date_from, date_to
                )
            except (ValidationError, BusinessError) as exc:
                st.error(str(exc))
            except Exception:
                LOGGER.exception("Error al generar el reporte Excel")
                st.error(
                    "No se pudo generar el archivo Excel. Inténtalo de nuevo; "
                    "si persiste, revisa la consola de Streamlit."
                )
            else:
                st.session_state["_report_file"] = {
                    "content": content,
                    "filename": filename,
                    "date_from": date_from.isoformat(),
                    "date_to": date_to.isoformat(),
                    "generated_at": datetime.now().strftime("%d/%m/%Y %H:%M"),
                }

    report = st.session_state.get("_report_file")
    if report:
        st.success(
            f"Reporte listo · periodo {report['date_from']} al {report['date_to']} · "
            f"generado el {report['generated_at']}."
        )
        st.download_button(
            "⬇️ Descargar reporte Excel (.xlsx)",
            data=report["content"],
            file_name=report["filename"],
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            type="primary",
            width="stretch",
            key="download_report_button",
        )
        st.caption(
            "Si registraste movimientos nuevos, vuelve a generar el archivo para "
            "incluirlos. La valoración del inventario siempre es una foto del "
            "momento de generación."
        )

    st.divider()
    st.markdown("##### Alertas incluidas en el reporte")
    if low_stock:
        rows = [
            {
                "SKU": product.sku,
                "Producto": product.name,
                "Stock": numeric(product.stock),
                "Mínimo": numeric(product.min_stock),
                "Faltante": numeric(product.missing_for_minimum),
                "Estado": product.status_label,
            }
            for product in low_stock
        ]
        st.dataframe(
            pd.DataFrame(rows),
            width="stretch",
            hide_index=True,
            height=_dataframe_height(len(rows), maximum=320),
            column_config={
                "Stock": st.column_config.NumberColumn(
                    "Stock", format=_qty_format(settings)
                ),
                "Mínimo": st.column_config.NumberColumn(
                    "Mínimo", format=_qty_format(settings)
                ),
                "Faltante": st.column_config.NumberColumn(
                    "Faltante", format=_qty_format(settings)
                ),
            },
        )
    else:
        st.success("No hay alertas de stock para incluir.")


# ---------------------------------------------------------------------------
# Configuración
# ---------------------------------------------------------------------------
def render_settings(service: InventoryService, settings: Settings) -> None:
    st.markdown("#### Configuración del negocio")
    st.caption(
        "Adapta el sistema a tu giro. Los nombres y etiquetas son libres: "
        "ferretería, papelería, refaccionaria, aluminio, calzado o cualquier otro."
    )

    with st.form("settings_form"):
        st.markdown("**Identidad**")
        row1 = st.columns(2, gap="medium")
        business_name = row1[0].text_input(
            "Nombre del negocio *",
            value=settings.business_name,
            max_chars=80,
            key="settings_business_name",
        )
        business_type = row1[1].text_input(
            "Tipo de negocio *",
            value=settings.business_type,
            max_chars=80,
            help="Ej. Ferretería, Papelería, Refaccionaria, Aluminio, Calzado...",
            key="settings_business_type",
        )
        currency_symbol = st.text_input(
            "Símbolo de moneda *",
            value=settings.currency_symbol,
            max_chars=8,
            help="Ej. $, €, Q, S/, Bs., USD.",
            key="settings_currency_symbol",
        )

        st.markdown("**Etiquetas de los campos**")
        st.caption(
            "Personaliza cómo se llaman los campos en el catálogo. "
            "No se modifican los datos ya guardados."
        )
        row2 = st.columns(3, gap="medium")
        category_label = row2[0].text_input(
            settings.category_label,
            value=settings.category_label,
            max_chars=30,
            key="settings_category_label",
        )
        variant_label = row2[1].text_input(
            settings.variant_label,
            value=settings.variant_label,
            max_chars=30,
            help="Ej. Talla, Medida, Calibre, Presentación.",
            key="settings_variant_label",
        )
        unit_label = row2[2].text_input(
            settings.unit_label,
            value=settings.unit_label,
            max_chars=30,
            key="settings_unit_label",
        )

        st.markdown("**Costeo del inventario**")
        cost_method_value = st.selectbox(
            "Método de costeo",
            options=[CostMethod.PEPS.value, CostMethod.UEPS.value],
            index=[CostMethod.PEPS.value, CostMethod.UEPS.value].index(
                settings.cost_method.value
            ),
            format_func=lambda value: CostMethod.parse(value).label,
            help=(
                "PEPS/FIFO consume primero los lotes antiguos. "
                "UEPS/LIFO consume primero los más recientes."
            ),
            key="settings_cost_method",
        )
        selected_method = CostMethod.parse(cost_method_value)
        st.caption(selected_method.description)
        if selected_method is not settings.cost_method:
            st.warning(
                "Al guardar se reconstruirán las capas y se recalcularán los "
                "costos históricos, el kardex y la valoración con el nuevo método. "
                "Las cantidades y el stock no cambian."
            )

        st.markdown("**Cantidades**")
        quantity_decimals = st.selectbox(
            "Decimales para cantidades",
            options=[0, 1, 2, 3],
            index=[0, 1, 2, 3].index(settings.quantity_decimals),
            help=(
                "Usa 0 para piezas completas; 2 o 3 para metros, kilos "
                "o litros fraccionados."
            ),
            key="settings_quantity_decimals",
        )

        saved = st.form_submit_button(
            "Guardar configuración",
            type="primary",
            width="stretch",
        )

    if saved:
        method_changed = selected_method is not settings.cost_method
        try:
            updated = service.update_settings(
                {
                    "business_name": business_name,
                    "business_type": business_type,
                    "currency_symbol": currency_symbol,
                    "category_label": category_label,
                    "variant_label": variant_label,
                    "unit_label": unit_label,
                    "quantity_decimals": quantity_decimals,
                    "cost_method": selected_method.value,
                }
            )
        except (ValidationError, BusinessError) as exc:
            st.error(str(exc))
        except Exception:
            LOGGER.exception("Error al guardar la configuración")
            st.error(
                "No se pudo guardar la configuración. Inténtalo de nuevo."
            )
        else:
            st.session_state.pop("_report_file", None)
            st.session_state.pop("_kardex_file", None)
            message = f"Configuración actualizada para {updated.business_name}."
            if method_changed:
                message += (
                    f" Costeo cambiado a {updated.cost_method.value}; "
                    "se reconstruyeron las capas y los costos históricos."
                )
            _flash("success", message)
            st.rerun()

    st.divider()
    st.markdown("#### Datos y respaldo")
    metrics = service.metrics()
    col1, col2, col3 = st.columns(3, gap="medium")
    col1.metric("Productos activos", f"{metrics.total_products:,}")
    col2.metric("Archivados", f"{metrics.archived_products:,}")
    col3.metric("Tamaño de la base", human_file_size(service.database_size))

    st.caption("Ubicación de la base de datos local:")
    st.code(str(service.database_path), language=None)

    st.markdown(
        '<div class="callout">La copia de seguridad incluye productos, '
        "movimientos, alertas y configuración. Guárdala en un lugar seguro "
        "antes de mover el proyecto a otro equipo.</div>",
        unsafe_allow_html=True,
    )

    backup_key = "_backup_file"
    if st.button(
        "Preparar copia de seguridad",
        width="content",
        key="prepare_backup_button",
    ):
        try:
            content = service.backup_database()
        except Exception:
            LOGGER.exception("Error al generar respaldo")
            st.error("No se pudo generar la copia de seguridad.")
        else:
            st.session_state[backup_key] = {
                "content": content,
                "filename": (
                    f"respaldo_{slugify(settings.business_name, 'inventario')}_"
                    f"{format_file_timestamp()}.db"
                ),
                "size": len(content),
            }

    backup = st.session_state.get(backup_key)
    if backup:
        st.download_button(
            "⬇️ Descargar copia de la base de datos",
            data=backup["content"],
            file_name=backup["filename"],
            mime="application/x-sqlite3",
            width="content",
            key="download_backup_button",
        )
        st.caption(f"Copia generada: {human_file_size(backup['size'])}.")

    st.divider()
    st.markdown("#### Reglas del sistema")
    rules = [
        "Los precios y cantidades deben ser números positivos; los importes "
        "admiten hasta 2 decimales y las cantidades hasta 3.",
        "No se permite una salida mayor al stock disponible.",
        "El stock solo se modifica mediante movimientos, nunca editando el producto.",
        "Un producto con historial no se borra físicamente: se archiva para "
        "conservar la trazabilidad.",
        "Cada entrada crea una capa de costo con su precio de compra.",
        "Cada salida consume capas PEPS o UEPS y guarda su costo de ventas.",
        "Cambiar el método reconstruye capas y costos históricos; no altera cantidades.",
        "Cada movimiento guarda stock anterior, stock resultante, fecha y referencia.",
    ]
    for rule in rules:
        st.markdown(f"- {rule}")


# ---------------------------------------------------------------------------
# Composición de la página
# ---------------------------------------------------------------------------
_inject_styles()
render_sidebar(service, settings)
render_header(settings)
_render_flash()

tabs = st.tabs(
    [
        "📊 Panel",
        "📦 Productos",
        "🔄 Movimientos",
        "🧾 Kardex",
        "📈 Reportes",
        "⚙️ Configuración",
    ]
)

with tabs[0]:
    _safe_render(render_dashboard, service, settings)
with tabs[1]:
    _safe_render(render_products, service, settings)
with tabs[2]:
    _safe_render(render_movements, service, settings)
with tabs[3]:
    _safe_render(render_kardex, service, settings)
with tabs[4]:
    _safe_render(render_reports, service, settings)
with tabs[5]:
    _safe_render(render_settings, service, settings)

st.markdown(
    '<div class="footer">InventarioPro · costeo PEPS/UEPS, tarjetas de almacén · '
    "Python + Streamlit + SQLite</div>",
    unsafe_allow_html=True,
)
