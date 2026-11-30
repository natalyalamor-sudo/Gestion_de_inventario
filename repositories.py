"""Repositorios: todo el acceso a SQL vive en esta capa.

Los métodos de escritura no hacen commit; la transacción es coordinada por
``InventoryService`` para que producto y movimiento se guarden juntos o no se
guarde ninguno.
"""

from __future__ import annotations

import sqlite3
from datetime import date, timedelta

from models import Movement, MovementKind, Product


_PRODUCT_SELECT = """
    SELECT p.*,
           COALESCE((
               SELECT CAST(
                   ROUND(
                       SUM(l.quantity_remaining_milli * l.unit_cost_cents) / 1000.0
                   ) AS INTEGER
               )
                 FROM inventory_layers l
                WHERE l.product_id = p.id
           ), 0) AS stock_value_cents
      FROM products p
"""


def _like_pattern(term: str) -> str:
    escaped = term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


def _product_from_row(row: sqlite3.Row) -> Product:
    return Product(
        id=row["id"],
        sku=row["sku"],
        name=row["name"],
        category=row["category"],
        variant=row["variant"],
        unit=row["unit"],
        cost_cents=row["cost_cents"],
        price_cents=row["price_cents"],
        stock_milli=row["stock_milli"],
        min_stock_milli=row["min_stock_milli"],
        is_active=bool(row["is_active"]),
        created_at=row["created_at"],
        updated_at=row["updated_at"],
        stock_value_cents=(
            int(row["stock_value_cents"])
            if "stock_value_cents" in row.keys()
            else None
        ),
    )


def _movement_from_row(row: sqlite3.Row) -> Movement:
    return Movement(
        id=row["id"],
        product_id=row["product_id"],
        kind=MovementKind(row["kind"]),
        quantity_milli=row["quantity_milli"],
        unit_price_cents=row["unit_price_cents"],
        stock_before_milli=row["stock_before_milli"],
        stock_after_milli=row["stock_after_milli"],
        reference=row["reference"],
        note=row["note"],
        created_at=row["created_at"],
        cost_unit_cents=row["cost_unit_cents"],
        cost_total_cents=row["cost_total_cents"],
        cost_total_milli_cents=row["cost_total_milli_cents"],
        product_sku=row["product_sku"] if "product_sku" in row.keys() else "",
        product_name=row["product_name"] if "product_name" in row.keys() else "",
    )


class SettingsRepository:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn

    def all(self) -> dict[str, str]:
        rows = self.conn.execute("SELECT key, value FROM settings").fetchall()
        return {row["key"]: row["value"] for row in rows}

    def upsert_many(self, values: dict[str, str]) -> None:
        self.conn.executemany(
            """
            INSERT INTO settings (key, value) VALUES (?, ?)
            ON CONFLICT(key) DO UPDATE SET value = excluded.value
            """,
            list(values.items()),
        )


class ProductRepository:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn

    def create(
        self,
        *,
        sku: str,
        name: str,
        category: str,
        variant: str,
        unit: str,
        cost_cents: int,
        price_cents: int,
        stock_milli: int,
        min_stock_milli: int,
        now: str,
    ) -> int:
        cursor = self.conn.execute(
            """
            INSERT INTO products (
                sku, name, category, variant, unit,
                cost_cents, price_cents, stock_milli, min_stock_milli,
                is_active, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?, ?)
            """,
            (
                sku, name, category, variant, unit,
                cost_cents, price_cents, stock_milli, min_stock_milli,
                now, now,
            ),
        )
        return int(cursor.lastrowid)

    def update(
        self,
        product_id: int,
        *,
        sku: str,
        name: str,
        category: str,
        variant: str,
        unit: str,
        cost_cents: int,
        price_cents: int,
        min_stock_milli: int,
        now: str,
    ) -> None:
        self.conn.execute(
            """
            UPDATE products
               SET sku = ?, name = ?, category = ?, variant = ?, unit = ?,
                   cost_cents = ?, price_cents = ?, min_stock_milli = ?,
                   updated_at = ?
             WHERE id = ?
            """,
            (
                sku, name, category, variant, unit,
                cost_cents, price_cents, min_stock_milli, now, product_id,
            ),
        )

    def update_stock(
        self,
        product_id: int,
        *,
        stock_milli: int,
        now: str,
    ) -> None:
        self.conn.execute(
            """
            UPDATE products
               SET stock_milli = ?, updated_at = ?
             WHERE id = ?
            """,
            (stock_milli, now, product_id),
        )

    def get(self, product_id: int) -> Product | None:
        row = self.conn.execute(
            f"{_PRODUCT_SELECT} WHERE p.id = ?", (product_id,)
        ).fetchone()
        return _product_from_row(row) if row else None

    def get_by_sku(
        self, sku: str, *, exclude_id: int | None = None
    ) -> Product | None:
        if exclude_id is None:
            row = self.conn.execute(
                f"{_PRODUCT_SELECT} WHERE p.sku = ?", (sku,)
            ).fetchone()
        else:
            row = self.conn.execute(
                f"{_PRODUCT_SELECT} WHERE p.sku = ? AND p.id <> ?",
                (sku, exclude_id),
            ).fetchone()
        return _product_from_row(row) if row else None

    def list(
        self,
        *,
        search: str = "",
        category: str = "",
        status: str = "active",
    ) -> list[Product]:
        clauses: list[str] = []
        params: list[object] = []

        if status == "active":
            clauses.append("is_active = 1")
        elif status == "archived":
            clauses.append("is_active = 0")

        if category:
            clauses.append("category = ? COLLATE NOCASE")
            params.append(category)

        term = search.strip()
        if term:
            pattern = _like_pattern(term)
            clauses.append(
                """
                (
                    sku LIKE ? ESCAPE '\\'
                    OR name LIKE ? ESCAPE '\\'
                    OR category LIKE ? ESCAPE '\\'
                    OR variant LIKE ? ESCAPE '\\'
                    OR unit LIKE ? ESCAPE '\\'
                )
                """
            )
            params.extend([pattern] * 5)

        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        rows = self.conn.execute(
            f"""
            {_PRODUCT_SELECT}
            {where}
            ORDER BY p.is_active DESC, p.name COLLATE NOCASE, p.sku COLLATE NOCASE
            """,
            params,
        ).fetchall()
        return [_product_from_row(row) for row in rows]

    def list_low_stock(self) -> list[Product]:
        rows = self.conn.execute(
            f"""
            {_PRODUCT_SELECT}
             WHERE p.is_active = 1
               AND p.stock_milli <= p.min_stock_milli
             ORDER BY (p.min_stock_milli - p.stock_milli) DESC,
                      p.name COLLATE NOCASE
            """
        ).fetchall()
        return [_product_from_row(row) for row in rows]

    def categories(self) -> list[str]:
        rows = self.conn.execute(
            """
            SELECT DISTINCT category
              FROM products
             WHERE TRIM(category) <> ''
             ORDER BY category COLLATE NOCASE
            """
        ).fetchall()
        return [row["category"] for row in rows]

    def set_active(self, product_id: int, active: bool, now: str) -> None:
        self.conn.execute(
            "UPDATE products SET is_active = ?, updated_at = ? WHERE id = ?",
            (1 if active else 0, now, product_id),
        )

    def delete(self, product_id: int) -> None:
        self.conn.execute("DELETE FROM products WHERE id = ?", (product_id,))

    def count_all(self) -> tuple[int, int]:
        row = self.conn.execute(
            """
            SELECT
                SUM(CASE WHEN is_active = 1 THEN 1 ELSE 0 END) AS active_count,
                SUM(CASE WHEN is_active = 0 THEN 1 ELSE 0 END) AS archived_count
              FROM products
            """
        ).fetchone()
        return int(row["active_count"] or 0), int(row["archived_count"] or 0)


class MovementRepository:
    _SELECT = """
        SELECT m.*, p.sku AS product_sku, p.name AS product_name
          FROM movements m
          JOIN products p ON p.id = m.product_id
    """

    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn

    def create(
        self,
        *,
        product_id: int,
        kind: MovementKind,
        quantity_milli: int,
        unit_price_cents: int,
        stock_before_milli: int,
        stock_after_milli: int,
        reference: str,
        note: str,
        now: str,
    ) -> int:
        cursor = self.conn.execute(
            """
            INSERT INTO movements (
                product_id, kind, quantity_milli, unit_price_cents,
                stock_before_milli, stock_after_milli,
                reference, note, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                product_id, kind.value, quantity_milli, unit_price_cents,
                stock_before_milli, stock_after_milli,
                reference, note, now,
            ),
        )
        return int(cursor.lastrowid)

    def update_costs(
        self,
        movement_id: int,
        *,
        cost_unit_cents: int,
        cost_total_cents: int,
        cost_total_milli_cents: int,
    ) -> None:
        self.conn.execute(
            """
            UPDATE movements
               SET cost_unit_cents = ?,
                   cost_total_cents = ?,
                   cost_total_milli_cents = ?
             WHERE id = ?
            """,
            (
                cost_unit_cents,
                cost_total_cents,
                cost_total_milli_cents,
                movement_id,
            ),
        )

    def get(self, movement_id: int) -> Movement | None:
        row = self.conn.execute(
            f"{self._SELECT} WHERE m.id = ?", (movement_id,)
        ).fetchone()
        return _movement_from_row(row) if row else None

    def list(
        self,
        *,
        date_from: date | None = None,
        date_to: date | None = None,
        kind: MovementKind | None = None,
        search: str = "",
        product_id: int | None = None,
        limit: int | None = None,
    ) -> list[Movement]:
        clauses: list[str] = []
        params: list[object] = []

        if date_from:
            clauses.append("m.created_at >= ?")
            params.append(f"{date_from.isoformat()} 00:00:00")
        if date_to:
            exclusive = date_to + timedelta(days=1)
            clauses.append("m.created_at < ?")
            params.append(f"{exclusive.isoformat()} 00:00:00")
        if kind:
            clauses.append("m.kind = ?")
            params.append(kind.value)
        if product_id is not None:
            clauses.append("m.product_id = ?")
            params.append(product_id)

        term = search.strip()
        if term:
            pattern = _like_pattern(term)
            clauses.append(
                """
                (
                    p.sku LIKE ? ESCAPE '\\'
                    OR p.name LIKE ? ESCAPE '\\'
                    OR m.reference LIKE ? ESCAPE '\\'
                    OR m.note LIKE ? ESCAPE '\\'
                )
                """
            )
            params.extend([pattern] * 4)

        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        sql = f"{self._SELECT} {where} ORDER BY m.created_at DESC, m.id DESC"
        if limit is not None:
            sql += " LIMIT ?"
            params.append(int(limit))

        rows = self.conn.execute(sql, params).fetchall()
        return [_movement_from_row(row) for row in rows]

    def count_for_product(self, product_id: int) -> int:
        row = self.conn.execute(
            "SELECT COUNT(*) AS total FROM movements WHERE product_id = ?",
            (product_id,),
        ).fetchone()
        return int(row["total"])

    def count_since(self, since_iso: str) -> int:
        row = self.conn.execute(
            "SELECT COUNT(*) AS total FROM movements WHERE created_at >= ?",
            (since_iso,),
        ).fetchone()
        return int(row["total"])

    def count_all(self) -> int:
        row = self.conn.execute("SELECT COUNT(*) AS total FROM movements").fetchone()
        return int(row["total"])
