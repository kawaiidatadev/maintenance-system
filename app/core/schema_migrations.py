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
    # Método de gestión integral (v2.6)
    ('work_orders', 'priority_level', 'VARCHAR(4)'),
    ('work_orders', 'priority_estimated', 'VARCHAR(20)'),
    ('work_orders', 'priority_due_at', 'DATETIME'),
    ('work_orders', 'pending_reason', 'VARCHAR(20)'),
    ('work_orders', 'completion_state', 'VARCHAR(20)'),
    ('work_orders', 'cause_category', 'VARCHAR(30)'),
    ('work_orders', 'failure_mechanism', 'VARCHAR(30)'),
    ('work_orders', 'detected_at', 'DATETIME'),
    ('work_orders', 'back_in_service_at', 'DATETIME'),
    ('work_orders', 'maintenance_window_id', 'INTEGER'),
    ('incidents', 'priority_level', 'VARCHAR(4)'),
    ('incidents', 'priority_due_at', 'DATETIME'),
    ('spare_parts', 'stock_class', 'VARCHAR(1)'),
    ('spare_parts', 'part_role', 'VARCHAR(20)'),
    ('spare_parts', 'supply_type', 'VARCHAR(20)'),
    # Acceso sólo por LDAP (v2.9): campos que controla el directorio
    ('users', 'ldap_fields', 'VARCHAR(200)'),
    ('users', 'ldap_synced_at', 'DATETIME'),
    ('users', 'deleted_at', 'DATETIME'),
    # Jerarquía de activos (v2.11)
    ('equipment', 'location_id', 'INTEGER'),
    ('equipment', 'parent_id', 'INTEGER'),
    ('equipment', 'asset_level', 'VARCHAR(20)'),
    ('equipment', 'warranty_until', 'DATE'),
    ('equipment', 'warranty_notes', 'VARCHAR(200)'),
    ('equipment', 'strategies', 'VARCHAR(200)'),
    ('frequency_groups', 'plan_status', 'VARCHAR(20)'),
    # Origen de cada tasa de cambio (v2.12): manual o fuente automática
    ('exchange_rates', 'source', 'VARCHAR(20)'),
    # Unidades de medida estandarizadas (v2.13): qué mide la actividad, rango esperado y foto obligatoria
    ('preventive_activities', 'measure_unit_id', 'INTEGER'),
    ('preventive_activities', 'measure_min', 'FLOAT'),
    ('preventive_activities', 'measure_max', 'FLOAT'),
    ('preventive_activities', 'photo_required', 'BOOLEAN'),
    ('standard_activities', 'measure_unit_id', 'INTEGER'),
    ('frequency_groups', 'specialty', 'VARCHAR(30)'),
    # Horas hombre reales de la OT (v2.14): con el costo por hora de la nómina dan la mano de obra
    ('work_orders', 'labor_hours', 'FLOAT'),
    # Ficha maestra del equipo (v2.15)
    ('equipment', 'responsible_id', 'INTEGER'),
    ('equipment', 'specs', 'JSON'),
    ('equipment', 'external_code', 'VARCHAR(60)'),
    ('equipment', 'fixed_asset_code', 'VARCHAR(60)'),
    ('equipment', 'cost_center', 'VARCHAR(40)'),
    ('equipment', 'useful_life_years', 'FLOAT'),
    ('equipment', 'end_of_support_date', 'DATE'),
    # Trazabilidad, maestros, capacidad e integración (v2.15)
    ('work_orders', 'estimated_hours', 'FLOAT'),
    ('work_orders', 'cost_center', 'VARCHAR(40)'),
    ('work_orders', 'failure_mode_id', 'INTEGER'),
    ('spare_parts', 'supplier_id', 'INTEGER'),
    ('spare_parts', 'external_code', 'VARCHAR(60)'),
    ('spare_parts', 'is_discontinued', 'BOOLEAN'),
    ('spare_parts', 'replacement_part_id', 'INTEGER'),
    ('external_services', 'supplier_id', 'INTEGER'),
    ('attachments', 'is_deleted', 'BOOLEAN'),
    ('attachments', 'deleted_at', 'DATETIME'),
    ('attachments', 'deleted_by_id', 'INTEGER'),
    ('spare_part_movements', 'reversal_of_id', 'INTEGER'),
    ('users', 'shift', 'VARCHAR(30)'),
    ('users', 'skills', 'VARCHAR(300)'),
    ('users', 'weekly_hours', 'FLOAT'),
    ('areas', 'location_id', 'INTEGER'),
    ('standard_activities', 'task_source', 'VARCHAR(20)'),
    ('frequency_groups', 'estimated_minutes', 'INTEGER'),
    ('frequency_groups', 'counter_interval_hours', 'FLOAT'),
    ('work_orders', 'downtime_started_at', 'DATETIME'),
    ('users', 'last_seen_at', 'DATETIME'),
    ('spare_parts', 'emergency_condition', 'VARCHAR(20)'),
    ('purchase_orders', 'ordered_by_id', 'INTEGER'),
    ('spare_parts', 'emergency_notes', 'VARCHAR(255)'),
    ('spare_parts', 'emergency_since', 'DATETIME'),
    ('spare_parts', 'emergency_condition', 'VARCHAR(20)'),
    ('spare_parts', 'emergency_notes', 'VARCHAR(255)'),
    ('spare_parts', 'emergency_since', 'DATETIME'),
    ('users', 'last_seen_ip', 'VARCHAR(45)'),
    ('users', 'last_seen_device', 'VARCHAR(20)'),
    ('work_orders', 'downtime_ended_at', 'DATETIME'),
    # Costos, calibración y desgaste de herramientas (v2.16)
    ('tools', 'purchase_cost', 'NUMERIC(14,2)'),
    ('tools', 'currency_code', 'VARCHAR(3)'),
    ('tools', 'purchase_date', 'DATE'),
    ('tools', 'useful_life_months', 'INTEGER'),
    ('tools', 'calibration_interval_months', 'INTEGER'),
    ('tools', 'wear_pct', 'FLOAT'),
    ('tools', 'replace_at_wear_pct', 'FLOAT'),
    # Folios y relaciones entre documentos (v2.20): todo documento con código y ligado a su origen
    ('work_orders', 'origin_work_order_id', 'INTEGER'),
    ('line_stops', 'number', 'VARCHAR(20)'),
    ('line_stops', 'work_order_id', 'INTEGER'),
    ('safety_lockouts', 'number', 'VARCHAR(20)'),
    ('material_reservations', 'number', 'VARCHAR(20)'),
    ('spare_part_movements', 'number', 'VARCHAR(20)'),
    ('spare_part_movements', 'purchase_order_id', 'INTEGER'),
    ('failure_analyses', 'number', 'VARCHAR(20)'),
    # Paros de línea (v2.21): causa, detonante y aviso a mantenimiento; puestos configurables
    ('line_stops', 'cause_key', 'VARCHAR(40)'),
    ('line_stops', 'is_maintenance', 'BOOLEAN'),
    ('line_stops', 'trigger_type', 'VARCHAR(20)'),
    ('line_stops', 'trigger_id', 'INTEGER'),
    ('line_stops', 'trigger_label', 'VARCHAR(200)'),
    ('line_stops', 'machine_state', 'VARCHAR(20)'),
    ('line_stops', 'incident_id', 'INTEGER'),
    ('line_stop_members', 'position_id', 'INTEGER'),
    ('area_responsibles', 'position_id', 'INTEGER'),
    # Notificaciones (v2.21): catálogo, canales que permite la empresa, resumen diario
    ('notification_rules', 'module', 'VARCHAR(30)'),
    ('notification_rules', 'allow_in_app', 'BOOLEAN'),
    ('notification_rules', 'allow_email', 'BOOLEAN'),
    ('notification_rules', 'email_default', 'BOOLEAN'),
    ('notification_rules', 'email_mode', 'VARCHAR(10)'),
    ('notification_rules', 'mandatory', 'BOOLEAN'),
    ('user_notification_preferences', 'email_mode', 'VARCHAR(10)'),
    ('notifications', 'in_app', 'BOOLEAN'),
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
