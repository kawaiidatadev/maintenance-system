"""Causa y detonante de un paro de línea (v2.21).

Quien levanta el paro (normalmente el líder u operador de la línea) indica POR QUÉ se paró:

* Causa **ajena a mantenimiento** (falta de material de producción, calidad, operación, externa): queda registrada
  para el análisis de paros y nada más.
* Causa **de mantenimiento** (falla de máquina o componente, herramental, servicios, falta de refacción): se elige el
  detonante, un registro del propio sistema (equipo, componente, herramienta, refacción, OT o aviso ya abierto).
  Si no hay ya una OT o un aviso que lo atienda, el paro genera el **aviso a mantenimiento** (solicitud de trabajo)
  con prioridad alta, o crítica si la máquina está detenida. Mantenimiento lo evalúa, le asigna prioridad y lo
  convierte en OT correctiva; la OT queda ligada al paro y recibe las horas de paro, que son el costo mayor de la
  falla. Así el paro, el aviso, la OT y su costo forman una sola cadena de documentos.
"""
from flask import url_for
from sqlalchemy import or_

from app import db
from app.blueprints.line_stops.catalog import MACHINE_STATES, TRIGGER_KINDS, cause_by_key

class CauseError(ValueError):
    pass


# ---------------------------------------------------------------------------------------------------------------
# Detonantes: búsqueda y lectura
# ---------------------------------------------------------------------------------------------------------------

def _equipment_query(kind):
    from app.models.equipment import Equipment
    q = Equipment.query
    if kind == 'component':
        q = q.filter(or_(Equipment.parent_id.isnot(None), Equipment.asset_level.in_(('subconjunto', 'componente'))))
    else:
        q = q.filter(Equipment.parent_id.is_(None))
    return q.filter(or_(Equipment.status.is_(None), Equipment.status != 'Baja'))


def _equipment_item(e, kind):
    parent = f' · de {e.parent.code}' if kind == 'component' and getattr(e, 'parent', None) else ''
    return {'id': e.id, 'code': e.code, 'label': f'{e.code} · {e.name}{parent}',
            'detail': e.location or ''}


def search_triggers(kind, text='', area=None, limit=20):
    """Opciones para el buscador del formulario. Sólo devuelve código, nombre y ubicación (datos de consulta),
    así el líder de línea no necesita permiso sobre equipos o inventario para indicar qué falló."""
    text = (text or '').strip()
    like = f'%{text}%'
    if kind in ('equipment', 'component'):
        from app.models.equipment import Equipment
        q = _equipment_query(kind)
        if text:
            q = q.filter(or_(Equipment.code.ilike(like), Equipment.name.ilike(like)))
        rows = q.order_by(Equipment.code).limit(200).all()
        if area is not None and getattr(area, 'location_id', None):
            # primero los equipos que están en la ubicación del área
            rows.sort(key=lambda e: (e.location_id != area.location_id, e.code))
        return [_equipment_item(e, kind) for e in rows[:limit]]
    if kind == 'tool':
        from app.blueprints.tools.models import Tool
        q = Tool.query
        if text:
            q = q.filter(or_(Tool.code.ilike(like), Tool.name.ilike(like)))
        return [{'id': t.id, 'code': t.code, 'label': f'{t.code} · {t.name}', 'detail': t.location or ''}
                for t in q.order_by(Tool.code).limit(limit).all()]
    if kind == 'spare_part':
        from app.blueprints.spare_parts.models import SparePart
        q = SparePart.query.filter(SparePart.is_active.is_(True))
        if text:
            q = q.filter(or_(SparePart.code.ilike(like), SparePart.name.ilike(like)))
        return [{'id': p.id, 'code': p.code, 'label': f'{p.code} · {p.name}', 'detail': ''}
                for p in q.order_by(SparePart.code).limit(limit).all()]
    if kind == 'work_order':
        from app.models.work_order import WorkOrder
        q = WorkOrder.query.filter(WorkOrder.status.notin_(('closed', 'completed', 'cancelled')))
        if text:
            q = q.filter(or_(WorkOrder.number.ilike(like), WorkOrder.problem_description.ilike(like)))
        return [{'id': o.id, 'code': o.number,
                 'label': f'{o.number} · {(o.problem_description or "").splitlines()[0][:70] if o.problem_description else ""}',
                 'detail': o.equipment.code if o.equipment else (o.temporary_location or '')}
                for o in q.order_by(WorkOrder.id.desc()).limit(limit).all()]
    if kind == 'incident':
        from app.blueprints.incidents.models import OPEN_STATUSES, Incident
        q = Incident.query.filter(or_(Incident.status.in_(OPEN_STATUSES), Incident.status == 'converted'))
        if text:
            q = q.filter(or_(Incident.number.ilike(like), Incident.title.ilike(like)))
        return [{'id': i.id, 'code': i.number, 'label': f'{i.number} · {i.title[:70]}',
                 'detail': i.equipment.code if i.equipment else (i.location or '')}
                for i in q.order_by(Incident.id.desc()).limit(limit).all()]
    return []


def load_trigger(kind, trigger_id):
    if kind not in TRIGGER_KINDS or not trigger_id:
        return None
    if kind in ('equipment', 'component'):
        from app.models.equipment import Equipment
        return db.session.get(Equipment, trigger_id)
    if kind == 'tool':
        from app.blueprints.tools.models import Tool
        return db.session.get(Tool, trigger_id)
    if kind == 'spare_part':
        from app.blueprints.spare_parts.models import SparePart
        return db.session.get(SparePart, trigger_id)
    if kind == 'work_order':
        from app.models.work_order import WorkOrder
        return db.session.get(WorkOrder, trigger_id)
    if kind == 'incident':
        from app.blueprints.incidents.models import Incident
        return db.session.get(Incident, trigger_id)
    return None


def trigger_text(kind, obj):
    if obj is None:
        return ''
    if kind in ('equipment', 'component', 'tool', 'spare_part'):
        return f'{obj.code} · {obj.name}'[:200]
    if kind == 'work_order':
        return obj.number
    if kind == 'incident':
        return f'{obj.number} · {obj.title}'[:200]
    return ''


def trigger_url(kind, trigger_id):
    if not kind or not trigger_id:
        return None
    endpoints = {'equipment': ('equipment.view_equipment', 'id'), 'component': ('equipment.view_equipment', 'id'),
                 'tool': ('tools.view', 'id'), 'spare_part': ('spare_parts.view', 'id'),
                 'work_order': ('work_orders.view_order', 'id'), 'incident': ('incidents.view', 'id')}
    endpoint, arg = endpoints.get(kind, (None, None))
    if not endpoint:
        return None
    try:
        return url_for(endpoint, **{arg: trigger_id})
    except Exception:   # noqa: BLE001 - endpoint con otro nombre o sin contexto
        return None


# ---------------------------------------------------------------------------------------------------------------
# Aplicar la causa al crear el paro
# ---------------------------------------------------------------------------------------------------------------

def apply_cause(stop, cause_key, trigger_type=None, trigger_id=None, machine_state=None, user=None):
    """Valida y guarda la causa y el detonante en ``stop`` (sin commit). Devuelve la causa."""
    cause = cause_by_key(cause_key) if cause_key else None
    if cause_key and (cause is None or not cause.is_active):
        raise CauseError('La causa elegida no existe o está desactivada.')
    if cause is None:
        return None
    stop.cause_key = cause.key
    stop.is_maintenance = bool(cause.is_maintenance)
    if not cause.is_maintenance:
        stop.trigger_type = stop.trigger_id = stop.trigger_label = stop.machine_state = None
        return cause
    trigger_id = int(trigger_id) if str(trigger_id or '').isdigit() else None
    if trigger_type and trigger_id:
        if trigger_type not in cause.kinds:
            raise CauseError(f'Para «{cause.name}» el detonante debe ser: '
                             + ', '.join(TRIGGER_KINDS[k][0].lower() for k in cause.kinds) + '.')
        obj = load_trigger(trigger_type, trigger_id)
        if obj is None:
            raise CauseError('No se encontró el registro elegido como detonante.')
        stop.trigger_type, stop.trigger_id = trigger_type, trigger_id
        stop.trigger_label = trigger_text(trigger_type, obj)
        if trigger_type == 'work_order':
            if obj.status == 'cancelled':
                raise CauseError(f'La OT {obj.number} está cancelada.')
            stop.work_order_id = obj.id
        elif trigger_type == 'incident':
            stop.incident_id = obj.id
            if obj.work_order_id:
                stop.work_order_id = obj.work_order_id
    elif cause.needs_trigger:
        raise CauseError(f'Indica qué {TRIGGER_KINDS[cause.kinds[0]][0].lower()} provocó el paro.'
                         if cause.kinds else 'Indica el detonante del paro.')
    stop.machine_state = machine_state if machine_state in MACHINE_STATES else 'detenida'
    return cause


def needs_incident(stop):
    return bool(stop.is_maintenance and not stop.work_order_id and not stop.incident_id)


def create_incident_for_stop(stop, user):
    """Aviso a mantenimiento por un paro de causa de mantenimiento. Devuelve el aviso o None si no aplica."""
    from app.core.settings_schema import cfg
    if not needs_incident(stop) or not cfg('line_stops.auto_incident'):
        return None
    from app.blueprints.incidents.services import create_incident
    cause = stop.cause
    stopped = stop.machine_state == 'detenida'
    equipment_id = stop.trigger_id if stop.trigger_type in ('equipment', 'component') else None
    folio = stop.number or f'#{stop.id}'
    what = stop.trigger_label or stop.area
    lines = [f'Generado por el paro de línea {folio} en {stop.area}.',
             f'Causa: {cause.name if cause else stop.cause_key}.',
             MACHINE_STATES.get(stop.machine_state, '') + '.']
    if stop.trigger_type and stop.trigger_label:
        lines.append(f'{TRIGGER_KINDS[stop.trigger_type][0]}: {stop.trigger_label}.')
    if stop.initial_comment:
        lines.append(f'Comentario de la línea: {stop.initial_comment}')
    category = 'Eléctrica' if stop.cause_key == 'servicios' else 'Mecánica'
    data = {'title': f'Paro de línea {folio}: {what}'[:200], 'description': '\n'.join(lines),
            'category': category, 'priority': 'critical' if stopped else 'high',
            'equipment_id': equipment_id, 'location': stop.area, 'affects_production': True}
    incident = create_incident(data, [], user, skip_photo=True)
    stop.incident_id = incident.id
    db.session.commit()
    return incident


def on_incident_converted(incident, order):
    """Al convertir un aviso en OT, los paros ligados a ese aviso quedan ligados a la OT (y le pasan sus horas)."""
    from app.blueprints.line_stops.models import LineStop
    for stop in LineStop.query.filter(LineStop.incident_id == incident.id, LineStop.work_order_id.is_(None)).all():
        stop.work_order_id = order.id
        if stop.downtime_hours and not order.downtime_hours:
            order.downtime_hours = stop.downtime_hours


def on_stop_resolved(stop):
    """Al terminar el paro, su tiempo pasa a la OT ligada si ésta aún no registra horas de paro."""
    order = stop.work_order
    if order is not None and stop.downtime_hours and not order.downtime_hours:
        order.downtime_hours = stop.downtime_hours
