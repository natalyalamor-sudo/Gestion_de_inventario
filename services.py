"""Lógica de negocio del inventario, costeo PEPS/UEPS y transacciones."""

from __future__ import annotations

import sqlite3
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any, Mapping

from costing import CostingEngine, milli_cents_to_cents
from database import COSTING_REBUILD_MARKER, Database
from models import (
    BusinessError,
    CategorySummary,
    CostMethod,
    InventoryLayer,
    InventoryMetrics,
    Kardex,
    KardexLine,
    LayerConsumption,
    MAX_QUANTITY,
    Movement,
    MovementKind,
    NotFoundError,
    NumberLike,
    Product,
    Settings,
    ValidationError,
    normalize_sku,
    normalize_text,
    parse_money,
    parse_quantity,
)
from repositories import MovementRepository, ProductRepository, SettingsRepository

SETTINGS_KEYS = {
    "business_name",
    "business_type",
    "currency_symbol",
    "category_label",
    "variant_label",
    "unit_label",
    "quantity_decimals",
    "cost_method",
}


def _now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _plain_quantity(milli: int) -> str:
    text = f"{Decimal(milli) / 1000:,.3f}"
    return text.rstrip("0").rstrip(".")


class InventoryService:
    """Fachada única que usa la interfaz para todas las operaciones."""

    def __init__(self, database: Database | None = None) -> None:
        self.db = database or Database()
        self.db.initialize()
        self._finish_pending_costing_rebuild()

    def _finish_pending_costing_rebuild(self) -> None:
        """Completa la migración de capas de una base creada con la versión 1."""
        with self.db.transaction() as conn:
            marker = conn.execute(
                "SELECT value FROM settings WHERE key = ?",
                (COSTING_REBUILD_MARKER,),
            ).fetchone()
            if marker is None:
                return
            settings = Settings.from_mapping(SettingsRepository(conn).all())
            CostingEngine(conn).rebuild(settings.cost_method)
            conn.execute(
                "DELETE FROM settings WHERE key = ?", (COSTING_REBUILD_MARKER,)
            )

    # ------------------------------------------------------------------
    # Configuración
    # ------------------------------------------------------------------
    def get_settings(self) -> Settings:
        with self.db.connection() as conn:
            values = SettingsRepository(conn).all()
        return Settings.from_mapping(values)

    def update_settings(self, values: Mapping[str, Any]) -> Settings:
        with self.db.transaction() as conn:
            current = Settings.from_mapping(SettingsRepository(conn).all())
            payload = current.to_storage()
            for key in SETTINGS_KEYS:
                if key in values:
                    payload[key] = str(values[key])
            candidate = Settings.from_mapping(payload)

            SettingsRepository(conn).upsert_many(candidate.to_storage())
            if candidate.cost_method is not current.cost_method:
                CostingEngine(conn).rebuild(candidate.cost_method)
            return candidate

    # ------------------------------------------------------------------
    # Consultas de productos
    # ------------------------------------------------------------------
    def list_products(
        self,
        *,
        search: str = "",
        category: str = "",
        status: str = "active",
    ) -> list[Product]:
        if status not in {"active", "archived", "all"}:
            raise ValidationError("Estado de producto no válido.")
        with self.db.connection() as conn:
            return ProductRepository(conn).list(
                search=search,
                category=category,
                status=status,
            )

    def get_product(self, product_id: int) -> Product:
        with self.db.connection() as conn:
            product = ProductRepository(conn).get(product_id)
        if product is None:
            raise NotFoundError("El producto solicitado no existe.")
        return product

    def categories(self) -> list[str]:
        with self.db.connection() as conn:
            return ProductRepository(conn).categories()

    def low_stock_products(self) -> list[Product]:
        with self.db.connection() as conn:
            return ProductRepository(conn).list_low_stock()

    # ------------------------------------------------------------------
    # CRUD de productos
    # ------------------------------------------------------------------
    def create_product(
        self,
        *,
        sku: str,
        name: str,
        category: str = "",
        variant: str = "",
        unit: str = "pza",
        cost: NumberLike,
        price: NumberLike,
        initial_stock: NumberLike = 0,
        min_stock: NumberLike = 0,
    ) -> Product:
        clean_sku = normalize_sku(sku)
        clean_name = normalize_text(
            name, "Nombre del producto", max_length=120, required=True
        )
        clean_category = normalize_text(category, "Categoría", max_length=60)
        clean_variant = normalize_text(
            variant, "Variante / presentación", max_length=60
        )
        clean_unit = normalize_text(
            unit or "pza", "Unidad", max_length=20, required=True
        )
        cost_cents = parse_money(cost, "Costo")
        price_cents = parse_money(price, "Precio de venta")
        stock_milli = parse_quantity(
            initial_stock, "Stock inicial", allow_zero=True
        )
        min_stock_milli = parse_quantity(
            min_stock, "Stock mínimo", allow_zero=True
        )
        now = _now()

        try:
            with self.db.transaction() as conn:
                products = ProductRepository(conn)
                engine = CostingEngine(conn)
                movements = MovementRepository(conn)

                existing = products.get_by_sku(clean_sku)
                if existing:
                    state = "activo" if existing.is_active else "archivado"
                    raise BusinessError(
                        f"Ya existe un producto {state} con el SKU {clean_sku}. "
                        "Use otro SKU o restaure el producto archivado."
                    )

                product_id = products.create(
                    sku=clean_sku,
                    name=clean_name,
                    category=clean_category,
                    variant=clean_variant,
                    unit=clean_unit,
                    cost_cents=cost_cents,
                    price_cents=price_cents,
                    stock_milli=stock_milli,
                    min_stock_milli=min_stock_milli,
                    now=now,
                )

                if stock_milli > 0:
                    movement_id = movements.create(
                        product_id=product_id,
                        kind=MovementKind.IN,
                        quantity_milli=stock_milli,
                        unit_price_cents=cost_cents,
                        stock_before_milli=0,
                        stock_after_milli=stock_milli,
                        reference="INICIAL",
                        note="Carga inicial de inventario.",
                        now=now,
                    )
                    total_milli = stock_milli * cost_cents
                    movements.update_costs(
                        movement_id,
                        cost_unit_cents=cost_cents,
                        cost_total_cents=milli_cents_to_cents(total_milli),
                        cost_total_milli_cents=total_milli,
                    )
                    engine.add_layer(
                        product_id=product_id,
                        movement_id=movement_id,
                        quantity_milli=stock_milli,
                        unit_cost_cents=cost_cents,
                        received_at=now,
                    )
                    engine.refresh_product_cost(product_id)

                product = products.get(product_id)
                if product is None:  # pragma: no cover - protección defensiva
                    raise BusinessError("No fue posible recuperar el producto creado.")
                return product
        except sqlite3.IntegrityError as exc:
            raise BusinessError(
                f"No se pudo guardar el producto con SKU {clean_sku}. "
                "Verifique que el SKU no esté repetido."
            ) from exc

    def update_product(
        self,
        product_id: int,
        *,
        sku: str,
        name: str,
        category: str = "",
        variant: str = "",
        unit: str = "pza",
        cost: NumberLike | None = None,
        price: NumberLike,
        min_stock: NumberLike = 0,
    ) -> Product:
        clean_sku = normalize_sku(sku)
        clean_name = normalize_text(
            name, "Nombre del producto", max_length=120, required=True
        )
        clean_category = normalize_text(category, "Categoría", max_length=60)
        clean_variant = normalize_text(
            variant, "Variante / presentación", max_length=60
        )
        clean_unit = normalize_text(
            unit or "pza", "Unidad", max_length=20, required=True
        )
        parsed_cost = parse_money(cost, "Costo") if cost is not None else None
        price_cents = parse_money(price, "Precio de venta")
        min_stock_milli = parse_quantity(min_stock, "Stock mínimo", allow_zero=True)
        now = _now()

        try:
            with self.db.transaction() as conn:
                products = ProductRepository(conn)
                current = products.get(product_id)
                if current is None:
                    raise NotFoundError("El producto solicitado no existe.")
                if not current.is_active:
                    raise BusinessError(
                        "No se puede editar un producto archivado. Restáurelo primero."
                    )
                duplicate = products.get_by_sku(clean_sku, exclude_id=product_id)
                if duplicate:
                    raise BusinessError(
                        f"El SKU {clean_sku} ya está asignado a otro producto."
                    )

                if current.stock_milli > 0:
                    if parsed_cost is not None and parsed_cost != current.cost_cents:
                        raise BusinessError(
                            "El costo de un producto con existencias se calcula "
                            "automáticamente con las capas PEPS/UEPS. Para "
                            "cambiarlo, registra una entrada o deja el stock en cero."
                        )
                    final_cost = current.cost_cents
                else:
                    final_cost = (
                        parsed_cost if parsed_cost is not None else current.cost_cents
                    )

                products.update(
                    product_id,
                    sku=clean_sku,
                    name=clean_name,
                    category=clean_category,
                    variant=clean_variant,
                    unit=clean_unit,
                    cost_cents=final_cost,
                    price_cents=price_cents,
                    min_stock_milli=min_stock_milli,
                    now=now,
                )
                product = products.get(product_id)
                if product is None:  # pragma: no cover - protección defensiva
                    raise BusinessError("No fue posible recuperar el producto editado.")
                return product
        except sqlite3.IntegrityError as exc:
            raise BusinessError(
                f"No se pudo actualizar el producto. El SKU {clean_sku} ya existe."
            ) from exc

    def delete_product(self, product_id: int) -> str:
        """Elimina el producto si no tiene historial; si lo tiene, lo archiva."""
        now = _now()
        with self.db.transaction() as conn:
            products = ProductRepository(conn)
            product = products.get(product_id)
            if product is None:
                raise NotFoundError("El producto solicitado no existe.")

            movements = MovementRepository(conn).count_for_product(product_id)
            if movements > 0:
                products.set_active(product_id, False, now)
                return "archived"

            products.delete(product_id)
            return "deleted"

    def restore_product(self, product_id: int) -> Product:
        now = _now()
        with self.db.transaction() as conn:
            products = ProductRepository(conn)
            product = products.get(product_id)
            if product is None:
                raise NotFoundError("El producto solicitado no existe.")
            if product.is_active:
                return product
            products.set_active(product_id, True, now)
            restored = products.get(product_id)
            if restored is None:  # pragma: no cover - protección defensiva
                raise BusinessError("No fue posible restaurar el producto.")
            return restored

    # ------------------------------------------------------------------
    # Movimientos y costeo
    # ------------------------------------------------------------------
    def register_movement(
        self,
        *,
        product_id: int,
        kind: MovementKind | str,
        quantity: NumberLike,
        unit_price: NumberLike,
        reference: str = "",
        note: str = "",
    ) -> tuple[Movement, Product]:
        movement_kind = MovementKind.parse(kind)
        quantity_milli = parse_quantity(quantity, "Cantidad", allow_zero=False)
        price_cents = parse_money(unit_price, "Precio unitario")
        clean_reference = normalize_text(reference, "Referencia", max_length=80)
        clean_note = normalize_text(note, "Nota", max_length=500, multiline=True)
        now = _now()

        with self.db.transaction() as conn:
            products = ProductRepository(conn)
            movements = MovementRepository(conn)
            engine = CostingEngine(conn)
            settings = Settings.from_mapping(SettingsRepository(conn).all())

            product = products.get(product_id)
            if product is None:
                raise NotFoundError("El producto seleccionado no existe.")
            if not product.is_active:
                raise BusinessError(
                    "No se pueden registrar movimientos de un producto archivado."
                )

            stock_before = product.stock_milli
            if movement_kind is MovementKind.IN:
                stock_after = stock_before + quantity_milli
                if Decimal(stock_after) / 1000 > MAX_QUANTITY:
                    raise BusinessError(
                        "La operación supera la cantidad máxima permitida "
                        f"({MAX_QUANTITY:,.3f} unidades)."
                    )
            else:
                stock_after = stock_before - quantity_milli
                if stock_after < 0:
                    raise BusinessError(
                        "Stock insuficiente para la salida. "
                        f"Disponible: {_plain_quantity(stock_before)} {product.unit}; "
                        f"solicitado: {_plain_quantity(quantity_milli)} {product.unit}. "
                        "No se registró ningún movimiento."
                    )

            movement_id = movements.create(
                product_id=product_id,
                kind=movement_kind,
                quantity_milli=quantity_milli,
                unit_price_cents=price_cents,
                stock_before_milli=stock_before,
                stock_after_milli=stock_after,
                reference=clean_reference,
                note=clean_note,
                now=now,
            )

            if movement_kind is MovementKind.IN:
                total_milli_cents = quantity_milli * price_cents
                cost_unit_cents = price_cents
                engine.add_layer(
                    product_id=product_id,
                    movement_id=movement_id,
                    quantity_milli=quantity_milli,
                    unit_cost_cents=price_cents,
                    received_at=now,
                )
            else:
                total_milli_cents, cost_unit_cents = engine.consume_layers(
                    product_id=product_id,
                    movement_id=movement_id,
                    quantity_milli=quantity_milli,
                    method=settings.cost_method,
                )

            movements.update_costs(
                movement_id,
                cost_unit_cents=cost_unit_cents,
                cost_total_cents=milli_cents_to_cents(total_milli_cents),
                cost_total_milli_cents=total_milli_cents,
            )
            products.update_stock(product_id, stock_milli=stock_after, now=now)
            engine.refresh_product_cost(product_id)

            updated_product = products.get(product_id)
            movement = movements.get(movement_id)
            if updated_product is None or movement is None:  # pragma: no cover
                raise BusinessError("No fue posible recuperar el movimiento registrado.")
            return movement, updated_product

    def list_movements(
        self,
        *,
        date_from: date | None = None,
        date_to: date | None = None,
        kind: MovementKind | str | None = None,
        search: str = "",
        product_id: int | None = None,
        limit: int | None = None,
    ) -> list[Movement]:
        if date_from and date_to and date_from > date_to:
            raise ValidationError(
                "El rango de fechas no es válido: la fecha inicial debe ser "
                "anterior o igual a la final."
            )
        movement_kind: MovementKind | None = None
        if kind is not None:
            raw_kind = str(kind).strip().lower()
            if raw_kind not in ("", "all", "todos"):
                movement_kind = MovementKind.parse(kind)

        with self.db.connection() as conn:
            return MovementRepository(conn).list(
                date_from=date_from,
                date_to=date_to,
                kind=movement_kind,
                search=search,
                product_id=product_id,
                limit=limit,
            )

    def recent_movements(self, limit: int = 8) -> list[Movement]:
        return self.list_movements(limit=limit)

    def movements_for_product(
        self, product_id: int, limit: int = 5
    ) -> list[Movement]:
        return self.list_movements(product_id=product_id, limit=limit)

    # ------------------------------------------------------------------
    # Tarjetas de almacén (kardex) y capas
    # ------------------------------------------------------------------
    def get_kardex(
        self,
        product_id: int,
        date_from: date,
        date_to: date,
    ) -> Kardex:
        if date_from > date_to:
            raise ValidationError(
                "El rango de fechas no es válido: la fecha inicial debe ser "
                "anterior o igual a la final."
            )
        product = self.get_product(product_id)
        settings = self.get_settings()

        with self.db.connection() as conn:
            movements = MovementRepository(conn).list(
                product_id=product_id,
                date_to=date_to,
            )
        movements.sort(key=lambda item: (item.created_at, item.id))

        running_quantity = 0
        running_value = 0
        opening_quantity = 0
        opening_value = 0
        entry_quantity = 0
        entry_value = 0
        exit_quantity = 0
        exit_cost = 0
        exit_sale = 0
        lines: list[KardexLine] = []
        start_iso = date_from.isoformat()

        for movement in movements:
            entry_fields = {
                "entry_quantity_milli": 0,
                "entry_unit_cost_cents": 0,
                "entry_total_milli_cents": 0,
            }
            exit_fields = {
                "exit_quantity_milli": 0,
                "exit_unit_cost_cents": 0,
                "exit_total_milli_cents": 0,
                "sale_total_milli_cents": 0,
            }

            if movement.kind is MovementKind.IN:
                total_milli = (
                    movement.cost_total_milli_cents
                    or movement.quantity_milli * movement.unit_price_cents
                )
                unit_cost = movement.cost_unit_cents or movement.unit_price_cents
                running_quantity += movement.quantity_milli
                running_value += total_milli
                entry_fields = {
                    "entry_quantity_milli": movement.quantity_milli,
                    "entry_unit_cost_cents": unit_cost,
                    "entry_total_milli_cents": total_milli,
                }
            else:
                total_milli = (
                    movement.cost_total_milli_cents
                    or movement.quantity_milli * movement.cost_unit_cents
                )
                sale_milli = movement.quantity_milli * movement.unit_price_cents
                running_quantity -= movement.quantity_milli
                running_value -= total_milli
                exit_fields = {
                    "exit_quantity_milli": movement.quantity_milli,
                    "exit_unit_cost_cents": movement.cost_unit_cents,
                    "exit_total_milli_cents": total_milli,
                    "sale_total_milli_cents": sale_milli,
                }

            if movement.created_at[:10] < start_iso:
                opening_quantity = running_quantity
                opening_value = running_value
                continue

            if movement.kind is MovementKind.IN:
                entry_quantity += movement.quantity_milli
                entry_value += entry_fields["entry_total_milli_cents"]
            else:
                exit_quantity += movement.quantity_milli
                exit_cost += exit_fields["exit_total_milli_cents"]
                exit_sale += exit_fields["sale_total_milli_cents"]

            lines.append(
                KardexLine(
                    movement_id=movement.id,
                    created_at=movement.created_at,
                    kind=movement.kind,
                    reference=movement.reference,
                    balance_quantity_milli=running_quantity,
                    balance_value_milli_cents=running_value,
                    **entry_fields,
                    **exit_fields,
                )
            )

        return Kardex(
            product=product,
            method=settings.cost_method,
            date_from=date_from,
            date_to=date_to,
            opening_quantity_milli=opening_quantity,
            opening_value_milli_cents=opening_value,
            lines=tuple(lines),
            entries_quantity_milli=entry_quantity,
            entries_total_milli_cents=entry_value,
            exits_quantity_milli=exit_quantity,
            exits_cost_milli_cents=exit_cost,
            exits_sale_milli_cents=exit_sale,
            closing_quantity_milli=running_quantity,
            closing_value_milli_cents=running_value,
        )

    def active_layers(self, product_id: int) -> list[InventoryLayer]:
        with self.db.connection() as conn:
            return CostingEngine(conn).active_layers(product_id)

    def layer_consumptions(self, movement_id: int) -> list[LayerConsumption]:
        with self.db.connection() as conn:
            return CostingEngine(conn).consumptions_for_movement(movement_id)

    # ------------------------------------------------------------------
    # Resúmenes y reportes
    # ------------------------------------------------------------------
    def metrics(self) -> InventoryMetrics:
        with self.db.connection() as conn:
            products_repo = ProductRepository(conn)
            products = products_repo.list(status="active")
            active_count, archived_count = products_repo.count_all()

        total_units = sum((product.stock for product in products), Decimal("0"))
        inventory_value = sum(
            (product.inventory_value for product in products), Decimal("0")
        )
        retail_value = sum(
            (product.retail_value for product in products), Decimal("0")
        )
        low_stock_count = sum(1 for product in products if product.is_low_stock)
        out_of_stock_count = sum(
            1 for product in products if product.is_out_of_stock
        )

        return InventoryMetrics(
            total_products=active_count,
            archived_products=archived_count,
            total_units=total_units,
            inventory_value=inventory_value,
            retail_value=retail_value,
            low_stock_count=low_stock_count,
            out_of_stock_count=out_of_stock_count,
        )

    def category_summary(self) -> list[CategorySummary]:
        with self.db.connection() as conn:
            products = ProductRepository(conn).list(status="active")

        grouped: dict[str, list[Product]] = {}
        for product in products:
            label = product.category.strip() or "Sin categoría"
            grouped.setdefault(label, []).append(product)

        result: list[CategorySummary] = []
        for label in sorted(grouped, key=str.casefold):
            items = grouped[label]
            result.append(
                CategorySummary(
                    category=label,
                    product_count=len(items),
                    total_units=sum((p.stock for p in items), Decimal("0")),
                    inventory_value=sum(
                        (p.inventory_value for p in items), Decimal("0")
                    ),
                    retail_value=sum(
                        (p.retail_value for p in items), Decimal("0")
                    ),
                )
            )
        return result

    def movement_count_for_product(self, product_id: int) -> int:
        with self.db.connection() as conn:
            return MovementRepository(conn).count_for_product(product_id)

    def movement_count(self) -> int:
        with self.db.connection() as conn:
            return MovementRepository(conn).count_all()

    # ------------------------------------------------------------------
    # Respaldo
    # ------------------------------------------------------------------
    @property
    def database_path(self) -> Path:
        return self.db.path

    @property
    def database_size(self) -> int:
        return self.db.file_size_bytes()

    def backup_database(self) -> bytes:
        return self.db.backup_bytes()
