"""Conexión, esquema, migraciones y transacciones SQLite del inventario."""

from __future__ import annotations

import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from models import DEFAULT_SETTINGS_VALUES

APP_DIR = Path(__file__).resolve().parent
DEFAULT_DB_PATH = APP_DIR / "data" / "inventario.db"
SCHEMA_VERSION = 2
COSTING_REBUILD_MARKER = "_costing_rebuild_pending"

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS settings (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS products (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    sku             TEXT NOT NULL COLLATE NOCASE UNIQUE,
    name            TEXT NOT NULL,
    category        TEXT NOT NULL DEFAULT '',
    variant         TEXT NOT NULL DEFAULT '',
    unit            TEXT NOT NULL DEFAULT 'pza',
    cost_cents      INTEGER NOT NULL CHECK (cost_cents > 0),
    price_cents     INTEGER NOT NULL CHECK (price_cents > 0),
    stock_milli     INTEGER NOT NULL DEFAULT 0 CHECK (stock_milli >= 0),
    min_stock_milli INTEGER NOT NULL DEFAULT 0 CHECK (min_stock_milli >= 0),
    is_active       INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1)),
    created_at      TEXT NOT NULL,
    updated_at      TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS movements (
    id                       INTEGER PRIMARY KEY AUTOINCREMENT,
    product_id               INTEGER NOT NULL,
    kind                     TEXT NOT NULL CHECK (kind IN ('IN', 'OUT')),
    quantity_milli           INTEGER NOT NULL CHECK (quantity_milli > 0),
    unit_price_cents         INTEGER NOT NULL CHECK (unit_price_cents > 0),
    stock_before_milli       INTEGER NOT NULL CHECK (stock_before_milli >= 0),
    stock_after_milli        INTEGER NOT NULL CHECK (stock_after_milli >= 0),
    reference                TEXT NOT NULL DEFAULT '',
    note                     TEXT NOT NULL DEFAULT '',
    created_at               TEXT NOT NULL,
    cost_unit_cents          INTEGER NOT NULL DEFAULT 0 CHECK (cost_unit_cents >= 0),
    cost_total_cents         INTEGER NOT NULL DEFAULT 0 CHECK (cost_total_cents >= 0),
    cost_total_milli_cents   INTEGER NOT NULL DEFAULT 0 CHECK (cost_total_milli_cents >= 0),
    FOREIGN KEY (product_id) REFERENCES products(id) ON DELETE RESTRICT
);

CREATE TABLE IF NOT EXISTS inventory_layers (
    id                        INTEGER PRIMARY KEY AUTOINCREMENT,
    product_id                INTEGER NOT NULL,
    movement_id               INTEGER NOT NULL UNIQUE,
    quantity_received_milli   INTEGER NOT NULL CHECK (quantity_received_milli > 0),
    quantity_remaining_milli  INTEGER NOT NULL CHECK (quantity_remaining_milli >= 0),
    unit_cost_cents           INTEGER NOT NULL CHECK (unit_cost_cents > 0),
    received_at               TEXT NOT NULL,
    FOREIGN KEY (product_id) REFERENCES products(id) ON DELETE RESTRICT,
    FOREIGN KEY (movement_id) REFERENCES movements(id) ON DELETE RESTRICT
);

CREATE TABLE IF NOT EXISTS layer_consumptions (
    id                INTEGER PRIMARY KEY AUTOINCREMENT,
    movement_id       INTEGER NOT NULL,
    layer_id          INTEGER NOT NULL,
    quantity_milli    INTEGER NOT NULL CHECK (quantity_milli > 0),
    unit_cost_cents   INTEGER NOT NULL CHECK (unit_cost_cents > 0),
    FOREIGN KEY (movement_id) REFERENCES movements(id) ON DELETE RESTRICT,
    FOREIGN KEY (layer_id) REFERENCES inventory_layers(id) ON DELETE RESTRICT
);

CREATE INDEX IF NOT EXISTS idx_products_active
    ON products (is_active, name COLLATE NOCASE);
CREATE INDEX IF NOT EXISTS idx_products_category
    ON products (category COLLATE NOCASE);
CREATE INDEX IF NOT EXISTS idx_movements_product
    ON movements (product_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_movements_created
    ON movements (created_at DESC);
CREATE INDEX IF NOT EXISTS idx_movements_kind
    ON movements (kind, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_layers_product
    ON inventory_layers (product_id, id);
CREATE INDEX IF NOT EXISTS idx_layers_remaining
    ON inventory_layers (product_id, quantity_remaining_milli);
CREATE INDEX IF NOT EXISTS idx_consumptions_movement
    ON layer_consumptions (movement_id);
CREATE INDEX IF NOT EXISTS idx_consumptions_layer
    ON layer_consumptions (layer_id);
"""

# Columnas agregadas en la versión 2 para bases creadas con la versión 1.
MOVEMENT_COST_COLUMNS: dict[str, str] = {
    "cost_unit_cents": "INTEGER NOT NULL DEFAULT 0",
    "cost_total_cents": "INTEGER NOT NULL DEFAULT 0",
    "cost_total_milli_cents": "INTEGER NOT NULL DEFAULT 0",
}


class Database:
    """Administra la ruta de la base y entrega conexiones seguras.

    Cada operación abre y cierra su propia conexión. Las escrituras usan
    ``BEGIN IMMEDIATE`` para evitar condiciones de carrera al descontar stock.
    """

    def __init__(self, path: str | Path | None = None) -> None:
        configured = path or os.getenv("INVENTORY_DB_PATH") or DEFAULT_DB_PATH
        self.path = Path(configured).expanduser().resolve()

    @contextmanager
    def connection(self) -> Iterator[sqlite3.Connection]:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(
            str(self.path),
            timeout=10,
            isolation_level=None,  # Controlamos las transacciones explícitamente.
        )
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute("PRAGMA busy_timeout = 5000")
        try:
            yield conn
        finally:
            conn.close()

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        """Transacción de escritura atómica."""
        with self.connection() as conn:
            conn.execute("BEGIN IMMEDIATE")
            try:
                yield conn
            except Exception:
                conn.rollback()
                raise
            else:
                conn.commit()

    def initialize(self) -> None:
        """Crea o actualiza el esquema y los valores iniciales de configuración."""
        with self.connection() as conn:
            conn.execute("PRAGMA journal_mode = WAL")
            previous_version = conn.execute("PRAGMA user_version").fetchone()[0]
            conn.executescript(SCHEMA_SQL)
            self._add_missing_movement_columns(conn)

            for key, value in DEFAULT_SETTINGS_VALUES.items():
                conn.execute(
                    "INSERT OR IGNORE INTO settings (key, value) VALUES (?, ?)",
                    (key, value),
                )

            if previous_version < 2:
                # La capa de datos avisa que hay que reconstruir capas y costos.
                conn.execute(
                    """
                    INSERT INTO settings (key, value) VALUES (?, '1')
                    ON CONFLICT(key) DO UPDATE SET value = '1'
                    """,
                    (COSTING_REBUILD_MARKER,),
                )

            if previous_version < SCHEMA_VERSION:
                conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")

    @staticmethod
    def _add_missing_movement_columns(conn: sqlite3.Connection) -> None:
        existing = {
            row["name"]
            for row in conn.execute("PRAGMA table_info(movements)").fetchall()
        }
        for name, definition in MOVEMENT_COST_COLUMNS.items():
            if name not in existing:
                conn.execute(
                    f"ALTER TABLE movements ADD COLUMN {name} {definition}"
                )

    def backup_bytes(self) -> bytes:
        """Genera una copia consistente de la base sin detener la aplicación."""
        if not self.path.exists():
            raise FileNotFoundError("Todavía no existe un archivo de base de datos.")
        with self.connection() as source:
            target = sqlite3.connect(":memory:")
            try:
                source.backup(target)
                return target.serialize()
            finally:
                target.close()

    def file_size_bytes(self) -> int:
        return self.path.stat().st_size if self.path.exists() else 0
