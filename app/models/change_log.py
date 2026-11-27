"""Registro de cambios campo por campo (como el «Change Log» de SAP Business One): quién cambió qué, cuándo y desde
dónde, para órdenes de trabajo, refacciones, gamas, herramientas, servicios externos, proveedores y presupuestos.

Los cambios del equipo siguen en ``asset_changes`` (historial del activo). Este registro cubre el resto con el mismo
mecanismo: antes de guardar, se comparan los campos vigilados de cada registro modificado.
"""
from datetime import datetime

from app import db

# entidad -> (ruta de la clase, {campo: etiqueta})
TRACKED = {
    'work_order': ('app.models.work_order:WorkOrder', {
        'problem_description': 'Descripción', 'equipment_id': 'Equipo', 'assigned_to_id': 'Técnico', 'priority_level': 'Prioridad',
        'priority_due_at': 'Fecha objetivo', 'work_type': 'Tipo', 'failure_type': 'Modo de falla', 'cause_category': 'Causa',
        'failure_mechanism': 'Mecanismo', 'root_cause': 'Causa raíz', 'downtime_hours': 'Horas de paro', 'labor_hours': 'Horas hombre',
        'estimated_hours': 'Horas estimadas', 'start_date': 'Inicio', 'completion_date': 'Término', 'work_performed': 'Trabajo realizado',
        'resolution_summary': 'Resumen de cierre', 'cost_center': 'Centro de costo', 'failure_mode_id': 'Modo de falla (catálogo)'}),
    'spare_part': ('app.blueprints.spare_parts.models:SparePart', {
        'code': 'Código', 'name': 'Nombre', 'unit': 'Unidad', 'unit_price': 'Precio', 'currency_code': 'Moneda', 'supplier': 'Proveedor (texto)',
        'supplier_id': 'Proveedor', 'stock_class': 'Clase de stock', 'is_active': 'Activa', 'external_code': 'Código ERP',
        'is_discontinued': 'Descontinuada', 'replacement_part_id': 'Reemplazo'}),
    'frequency_group': ('app.models.frequency_group:FrequencyGroup', {
        'name': 'Nombre', 'freq_type': 'Tipo de frecuencia', 'freq_value': 'Frecuencia', 'tolerance_days': 'Tolerancia',
        'specialty': 'Especialidad', 'assigned_to_id': 'Responsable', 'is_active': 'Activa'}),
    'tool': ('app.blueprints.tools.models:Tool', {
        'name': 'Nombre', 'status': 'Estado', 'calibration_due': 'Calibración', 'is_active': 'Activa', 'location': 'Ubicación'}),
    'external_service': ('app.blueprints.external_services.models:ExternalService', {
        'title': 'Título', 'cost': 'Costo', 'currency_code': 'Moneda', 'status': 'Estado', 'provider_name': 'Proveedor (texto)',
        'supplier_id': 'Proveedor', 'work_order_id': 'OT', 'equipment_id': 'Equipo', 'is_deleted': 'Eliminado'}),
}


class ChangeLog(db.Model):
    __tablename__ = 'change_log'

    id = db.Column(db.Integer, primary_key=True)
    entity = db.Column(db.String(40), nullable=False, index=True)
    record_id = db.Column(db.Integer, nullable=False, index=True)
    field = db.Column(db.String(40), nullable=False)
    old_value = db.Column(db.Text)
    new_value = db.Column(db.Text)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'))
    username = db.Column(db.String(80))
    source = db.Column(db.String(80))
    created_at = db.Column(db.DateTime, default=datetime.utcnow, index=True)

    @property
    def label(self):
        return TRACKED.get(self.entity, ('', {}))[1].get(self.field, self.field)


def history(entity, record_id, limit=200):
    return (ChangeLog.query.filter_by(entity=entity, record_id=record_id)
            .order_by(ChangeLog.created_at.desc(), ChangeLog.id.desc()).limit(limit).all())


_CLASSES = None


def _classes():
    global _CLASSES
    if _CLASSES is None:
        import importlib
        out = {}
        for entity, (path, fields) in TRACKED.items():
            module, cls = path.split(':')
            try:
                out[getattr(importlib.import_module(module), cls)] = (entity, fields)
            except Exception:   # noqa: BLE001
                continue
        _CLASSES = out
    return _CLASSES


def _track(session, flush_context, instances):
    from sqlalchemy import inspect as sa_inspect
    classes = _classes()
    dirty = [o for o in session.dirty if type(o) in classes and getattr(o, 'id', None) is not None]
    if not dirty:
        return
    user_id = username = source = None
    try:
        from flask import has_request_context, request
        from flask_login import current_user
        if has_request_context():
            source = request.endpoint
            if current_user.is_authenticated:
                user_id, username = current_user.id, current_user.username
    except Exception:   # noqa: BLE001
        pass
    for obj in dirty:
        entity, fields = classes[type(obj)]
        state = sa_inspect(obj)
        for field in fields:
            if field not in state.attrs:
                continue
            hist = state.attrs[field].history
            if not hist.has_changes():
                continue
            old = hist.deleted[0] if hist.deleted else None
            new = hist.added[0] if hist.added else None
            if str(old if old is not None else '') == str(new if new is not None else ''):
                continue
            session.add(ChangeLog(entity=entity, record_id=obj.id, field=field, old_value=None if old is None else str(old)[:2000],
                                  new_value=None if new is None else str(new)[:2000], user_id=user_id, username=username, source=source))


def install_tracking():
    from sqlalchemy import event
    if not event.contains(db.session.__class__, 'before_flush', _track):
        event.listen(db.session.__class__, 'before_flush', _track)
