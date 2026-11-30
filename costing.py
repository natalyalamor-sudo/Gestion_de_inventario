"""Motor de costeo por capas PEPS (FIFO) y UEPS (LIFO).

Cada entrada crea una capa con su cantidad y costo unitario. Cada salida
consume capas completas o parciales y guarda el detalle de lo consumido. El
método se puede cambiar; en ese caso se reconstruyen todas las capas y los
costos históricos para que el kardex y la valoración sigan siendo consistentes.
"""

from __future__ import annotations

import sqlite3
from decimal import Decimal, ROUND_HALF_UP

from models import (
    BusinessError,
    CostMethod,
    InventoryLayer,
    LayerConsumption,
    MovementKind,
)


def milli_cents_to_cents(value_milli_cents: int) -> int:
    """Redondea un importe expresado en milésimas de centavo a centavos."""
    return int(
        (Decimal(value_milli_cents) / Decimal(1000)).to_integral_value(
            rounding=ROUND_HALF_UP
        )
    )


def unit_cost_from_total_milli(
    total_milli_cents: int, quantity_milli: int
) -> int:
    """Costo unitario promedio en centavos a partir de un total exacto."""
    if quantity_milli <= 0:
        return 0
    return int(
        (Decimal(total_milli_cents) / Decimal(quantity_milli)).to_integral_value(
            rounding=ROUND_HALF_UP
        )
    )


def _layer_from_row(row: sqlite3.Row) -> InventoryLayer:
    return InventoryLayer(
        id=row["id"],
        product_id=row["product_id"],
        movement_id=row["movement_id"],
        quantity_received_milli=row["quantity_received_milli"],
        quantity_remaining_milli=row["quantity_remaining_milli"],
        unit_cost_cents=row["unit_cost_cents"],
        received_at=row["received_at"],
    )


def _consumption_from_row(row: sqlite3.Row) -> LayerConsumption:
    return LayerConsumption(
        id=row["id"],
        movement_id=row["movement_id"],
        layer_id=row["layer_id"],
        quantity_milli=row["quantity_milli"],
        unit_cost_cents=row["unit_cost_cents"],
        layer_received_at=row["layer_received_at"],
    )


class CostingEngine:
    """Opera las capas de costo dentro de la transacción del servicio."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn

    # ------------------------------------------------------------------
    # Capas
    # ------------------------------------------------------------------
    def add_layer(
        self,
        *,
        product_id: int,
        movement_id: int,
        quantity_milli: int,
        unit_cost_cents: int,
        received_at: str,
    ) -> int:
        if quantity_milli <= 0 or unit_cost_cents <= 0:
            raise BusinessError(
                "La capa de costo requiere una cantidad y un costo positivos."
            )
        cursor = self.conn.execute(
            """
            INSERT INTO inventory_layers (
                product_id, movement_id, quantity_received_milli,
                quantity_remaining_milli, unit_cost_cents, received_at
            ) VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                product_id,
                movement_id,
                quantity_milli,
                quantity_milli,
                unit_cost_cents,
                received_at,
            ),
        )
        return int(cursor.lastrowid)

    def active_layers(self, product_id: int) -> list[InventoryLayer]:
        rows = self.conn.execute(
            """
            SELECT * FROM inventory_layers
             WHERE product_id = ? AND quantity_remaining_milli > 0
             ORDER BY id ASC
            """,
            (product_id,),
        ).fetchall()
        return [_layer_from_row(row) for row in rows]

    def available_quantity_milli(self, product_id: int) -> int:
        row = self.conn.execute(
            """
            SELECT COALESCE(SUM(quantity_remaining_milli), 0) AS total
              FROM inventory_layers
             WHERE product_id = ?
            """,
            (product_id,),
        ).fetchone()
        return int(row["total"] or 0)

    def layer_value_milli_cents(self, product_id: int) -> int:
        row = self.conn.execute(
            """
            SELECT COALESCE(
                       SUM(quantity_remaining_milli * unit_cost_cents), 0
                   ) AS total
              FROM inventory_layers
             WHERE product_id = ?
            """,
            (product_id,),
        ).fetchone()
        return int(row["total"] or 0)

    # ------------------------------------------------------------------
    # Consumo para una salida
    # ------------------------------------------------------------------
    def consume_layers(
        self,
        *,
        product_id: int,
        movement_id: int,
        quantity_milli: int,
        method: CostMethod,
    ) -> tuple[int, int]:
        """Consume capas y devuelve ``(costo_total_milli_cents, costo_unit_cents)``.

        El costo total se conserva en milésimas de centavo para que la tarjeta
        de almacén no acumule diferencias de redondeo.
        """
        if quantity_milli <= 0:
            raise BusinessError("La cantidad a consumir debe ser mayor que cero.")

        method = CostMethod.parse(method)
        order = "ASC" if method is CostMethod.PEPS else "DESC"
        rows = self.conn.execute(
            f"""
            SELECT * FROM inventory_layers
             WHERE product_id = ? AND quantity_remaining_milli > 0
             ORDER BY id {order}
            """,
            (product_id,),
        ).fetchall()

        available = sum(row["quantity_remaining_milli"] for row in rows)
        if available < quantity_milli:
            raise BusinessError(
                "No hay capas de costo suficientes para registrar la salida. "
                "Esto puede indicar un inventario desfasado; revisa la base "
                "o reconstruye el costeo desde Configuración."
            )

        pending = quantity_milli
        total_milli_cents = 0
        for row in rows:
            if pending <= 0:
                break
            layer = _layer_from_row(row)
            take = min(pending, layer.quantity_remaining_milli)
            if take <= 0:
                continue

            cost_milli = take * layer.unit_cost_cents
            total_milli_cents += cost_milli
            self.conn.execute(
                """
                UPDATE inventory_layers
                   SET quantity_remaining_milli = quantity_remaining_milli - ?
                 WHERE id = ?
                """,
                (take, layer.id),
            )
            self.conn.execute(
                """
                INSERT INTO layer_consumptions (
                    movement_id, layer_id, quantity_milli, unit_cost_cents
                ) VALUES (?, ?, ?, ?)
                """,
                (movement_id, layer.id, take, layer.unit_cost_cents),
            )
            pending -= take

        if pending != 0:  # pragma: no cover - protección defensiva
            raise BusinessError("No fue posible consumir todas las capas requeridas.")

        unit_cost = unit_cost_from_total_milli(total_milli_cents, quantity_milli)
        return total_milli_cents, unit_cost

    def consumptions_for_movement(self, movement_id: int) -> list[LayerConsumption]:
        rows = self.conn.execute(
            """
            SELECT c.*, l.received_at AS layer_received_at
              FROM layer_consumptions c
              JOIN inventory_layers l ON l.id = c.layer_id
             WHERE c.movement_id = ?
             ORDER BY c.id ASC
            """,
            (movement_id,),
        ).fetchall()
        return [_consumption_from_row(row) for row in rows]

    # ------------------------------------------------------------------
    # Costo promedio de referencia y reconstrucción
    # ------------------------------------------------------------------
    def refresh_product_cost(self, product_id: int) -> int:
        row = self.conn.execute(
            "SELECT stock_milli, cost_cents FROM products WHERE id = ?",
            (product_id,),
        ).fetchone()
        if row is None:
            raise BusinessError("El producto no existe al actualizar su costo.")
        stock_milli = int(row["stock_milli"] or 0)
        current_cost = int(row["cost_cents"] or 0)
        if stock_milli <= 0:
            return current_cost

        value_milli_cents = self.layer_value_milli_cents(product_id)
        if value_milli_cents <= 0:
            return current_cost
        average_cost = unit_cost_from_total_milli(value_milli_cents, stock_milli)
        if average_cost <= 0:
            return current_cost

        self.conn.execute(
            "UPDATE products SET cost_cents = ? WHERE id = ?",
            (average_cost, product_id),
        )
        return average_cost

    def rebuild(self, method: CostMethod) -> int:
        """Reconstruye capas, consumos y costos históricos con el método dado."""
        method = CostMethod.parse(method)
        movements = self.conn.execute(
            """
            SELECT id, product_id, kind, quantity_milli, unit_price_cents, created_at
              FROM movements
             ORDER BY created_at ASC, id ASC
            """
        ).fetchall()

        self.conn.execute("DELETE FROM layer_consumptions")
        self.conn.execute("DELETE FROM inventory_layers")
        self.conn.execute(
            """
            UPDATE movements
               SET cost_unit_cents = 0,
                   cost_total_cents = 0,
                   cost_total_milli_cents = 0
            """
        )

        processed = 0
        for row in movements:
            movement_id = int(row["id"])
            product_id = int(row["product_id"])
            quantity_milli = int(row["quantity_milli"])
            unit_price_cents = int(row["unit_price_cents"])
            kind = MovementKind.parse(row["kind"])

            if kind is MovementKind.IN:
                total_milli_cents = quantity_milli * unit_price_cents
                unit_cost_cents = unit_price_cents
                self.add_layer(
                    product_id=product_id,
                    movement_id=movement_id,
                    quantity_milli=quantity_milli,
                    unit_cost_cents=unit_cost_cents,
                    received_at=row["created_at"],
                )
            else:
                try:
                    total_milli_cents, unit_cost_cents = self.consume_layers(
                        product_id=product_id,
                        movement_id=movement_id,
                        quantity_milli=quantity_milli,
                        method=method,
                    )
                except BusinessError as exc:
                    raise BusinessError(
                        f"No se pudo reconstruir el costo del movimiento "
                        f"#{movement_id} del producto #{product_id}: {exc}"
                    ) from exc

            self.conn.execute(
                """
                UPDATE movements
                   SET cost_unit_cents = ?,
                       cost_total_cents = ?,
                       cost_total_milli_cents = ?
                 WHERE id = ?
                """,
                (
                    unit_cost_cents,
                    milli_cents_to_cents(total_milli_cents),
                    total_milli_cents,
                    movement_id,
                ),
            )
            processed += 1

        products = self.conn.execute(
            "SELECT id, stock_milli FROM products"
        ).fetchall()
        for product in products:
            if int(product["stock_milli"] or 0) > 0:
                self.refresh_product_cost(int(product["id"]))

        return processed
