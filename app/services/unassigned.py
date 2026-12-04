"""Registros que esperan responsable y recordatorio periódico.

La advertencia «falta asignar responsable» se veía sólo dentro de cada pantalla. Aquí se reúnen todos los casos para
mostrarlos en el encabezado y en una sola página, y para mandar un recordatorio con la frecuencia que elija el
administrador (Configuración → Mantenimiento → Registros sin responsable).
"""
import time
from datetime import datetime, timedelta

from flask import current_app

from app import db

OPEN_ORDERS = ('open', 'assigned', 'in_progress')
_TTL = 300


def items():
    """[(clave, texto, cantidad, endpoint, argumentos, permiso)] con cantidad > 0."""
    from app.models.equipment import Equipment
    from app.models.frequency_group import FrequencyGroup
    from app.models.work_order import WorkOrder
    out = []
    try:
        n = WorkOrder.query.filter(WorkOrder.status.in_(OPEN_ORDERS), WorkOrder.assigned_to_id.is_(None)).count()
        out.append(('ordenes', 'Órdenes de trabajo abiertas sin técnico', n, 'work_orders.list_orders', {}, ('work_orders', 'aprobar')))
        n = FrequencyGroup.query.filter(FrequencyGroup.is_active.is_(True), FrequencyGroup.assigned_to_id.is_(None)).count()
        out.append(('gamas', 'Gamas de preventivo activas sin responsable', n, 'preventive.structure_map', {}, ('preventive', 'editar')))
        q = Equipment.query.filter(Equipment.responsible_id.is_(None))
        if hasattr(Equipment, 'deleted_at'):
            q = q.filter(Equipment.deleted_at.is_(None))
        if hasattr(Equipment, 'status'):
            q = q.filter(db.or_(Equipment.status.is_(None), Equipment.status != 'Baja'))
        out.append(('equipos', 'Equipos sin responsable', q.count(), 'equipment.list_equipment', {}, ('equipment', 'editar')))
    except Exception:   # noqa: BLE001 - nunca impide mostrar la pantalla
        db.session.rollback()
    return [i for i in out if i[2] > 0]


def visible_for(user):
    return [i for i in items() if user.can(*i[5])]


def summary_for(user):
    """Para el encabezado: (total, partes), con caché corto por persona para no consultar en cada pantalla."""
    cache = current_app.extensions.setdefault('sami_unassigned', {})
    hit = cache.get(user.id)
    if hit and time.time() - hit[0] < _TTL:
        return hit[1]
    parts = visible_for(user)
    result = (sum(i[2] for i in parts), parts)
    cache[user.id] = (time.time(), result)
    return result


def remind(force=False):
    """Recordatorio periódico (lo llama el programador de tareas). Devuelve cuántas personas lo recibieron."""
    from app.core.settings_schema import cfg
    from app.models.setting import Setting
    every = int(cfg('alerts.unassigned_every') or 0)
    if every <= 0 and not force:
        return 0
    last_raw = Setting.get('alerts.unassigned_last') or ''
    try:
        last = datetime.fromisoformat(last_raw) if last_raw else None
    except ValueError:
        last = None
    now = datetime.utcnow()
    if not force and last and now - last < timedelta(days=every) - timedelta(minutes=30):
        return 0
    rows = items()
    Setting.set('alerts.unassigned_last', now.isoformat(timespec='minutes'))
    if not rows:
        db.session.commit()
        return 0
    from app.models.user import User
    from app.notifications_helper import create_notification
    sent = 0
    for user in User.query.filter(User.is_active.is_(True)):
        mine = [i for i in rows if user.can(*i[5])]
        if not mine or not (user.role in ('admin', 'supervisor') or user.can('work_orders', 'aprobar')):
            continue
        create_notification(user_id=user.id, title='Registros sin responsable',
                            message='; '.join(f'{label}: {n}' for _k, label, n, *_ in mine) + '. Asígnalos para que nada se quede sin atender.',
                            event_type='unassigned_reminder')
        sent += 1
    db.session.commit()
    return sent
