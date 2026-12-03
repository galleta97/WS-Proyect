"""
Ajustes de esquema que db.create_all() no hace por sí solo.

create_all() crea las tablas que faltan, pero no agrega columnas nuevas a
tablas que ya existen. Aquí se agregan, sin borrar datos, las columnas que
el código espera. Se ejecuta al arrancar la aplicación.
"""

from sqlalchemy import inspect, text

from extensions import db

# (tabla, columna, definición SQL)
COLUMNS = [
    ("price_entries", "is_demo", "BOOLEAN NOT NULL DEFAULT 0"),
    ("price_alerts", "is_demo", "BOOLEAN NOT NULL DEFAULT 0"),
    ("importers", "is_demo", "BOOLEAN NOT NULL DEFAULT 0"),
    ("import_records", "is_demo", "BOOLEAN NOT NULL DEFAULT 0"),
    ("web_homes", "is_demo", "BOOLEAN NOT NULL DEFAULT 0"),
    ("web_home_prices", "is_demo", "BOOLEAN NOT NULL DEFAULT 0"),
]


def ensure_schema():
    db.create_all()  # solo crea las tablas que faltan
    insp = inspect(db.engine)
    tables = set(insp.get_table_names())
    with db.engine.begin() as con:
        for table, column, ddl in COLUMNS:
            if table in tables and column not in {c["name"] for c in insp.get_columns(table)}:
                con.execute(text(f"ALTER TABLE {table} ADD COLUMN {column} {ddl}"))
