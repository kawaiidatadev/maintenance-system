"""Migraciones ligeras: agrega columnas nuevas a tablas existentes (SQLite y MySQL).

``db.create_all()`` sólo crea tablas faltantes; las columnas añadidas después se agregan aquí con
``ALTER TABLE … ADD COLUMN`` si no existen. Idempotente.
"""
from sqlalchemy import inspect, text

from app import db

# (tabla, columna, tipo SQL portable)
NEW_COLUMNS = [
    # Costo histórico del consumo: moneda del precio unitario y su equivalente en moneda base
    ('consumption_records', 'currency_code', 'VARCHAR(3)'),
    ('consumption_records', 'unit_cost_base', 'NUMERIC(20,4)'),
    ('consumption_records', 'rate_to_base', 'NUMERIC(20,10)'),
]


def ensure_columns():
    inspector = inspect(db.engine)
    tables = set(inspector.get_table_names())
    added = []
    for table, column, sql_type in NEW_COLUMNS:
        if table not in tables:
            continue
        existing = {c['name'] for c in inspector.get_columns(table)}
        if column in existing:
            continue
        with db.engine.begin() as conn:
            conn.execute(text(f'ALTER TABLE {table} ADD COLUMN {column} {sql_type}'))
        added.append(f'{table}.{column}')
    return added
