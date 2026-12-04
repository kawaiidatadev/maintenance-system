"""Motor de estados y etiquetas.

Distingue tres cosas:

1. **Estado del proceso** (columna ``status`` del registro): sólo cambia por una transición válida. Cada cambio queda en
   ``state_changes`` con usuario, fecha, estado anterior, nuevo, motivo y origen.
2. **Condición calculada**: se deduce de los datos cada vez que se muestra (vencida, bajo mínimo, garantía por
   vencer…). Nadie tiene que actualizarla a mano.
3. **Etiqueta informativa**: lo mismo, pero sólo informa (prioridad alta, afecta producción…).

Las etiquetas (2 y 3) se configuran en Administrar › Estados y etiquetas: nombre, color, icono, prioridad, visibilidad,
activación y su parámetro (por ejemplo, cuántos días antes avisar). Su condición está en el código para que no se pueda
romper desde la pantalla.
"""
import json
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

from markupsafe import Markup, escape

from app import db

# ---------------------------------------------------------------------------
# Estados y transiciones
# ---------------------------------------------------------------------------
STATES = {
    'work_order': {
        'open': ('Por asignar', 'secondary'), 'assigned': ('Asignada', 'info'), 'in_progress': ('En ejecución', 'primary'),
        'completed': ('Terminada · por validar', 'warning'), 'closed': ('Cerrada', 'success'), 'cancelled': ('Cancelada', 'dark'),
    },
    'incident': {
        'new': ('Nuevo', 'secondary'), 'review': ('En revisión', 'primary'), 'converted': ('Convertido en OT', 'success'),
        'closed': ('Cerrado', 'success'), 'discarded': ('Descartado', 'dark'),
    },
    'equipment': {
        'Operativo': ('Operativo', 'success'), 'Mantenimiento': ('En mantenimiento', 'warning'),
        'Fuera de Servicio': ('Fuera de servicio', 'danger'), 'Retirado': ('Retirado', 'secondary'),
    },
    'tool': {'available': ('Disponible', 'success'), 'in_use': ('Prestada', 'warning'), 'repair': ('En reparación', 'info'),
             'retired': ('Baja', 'secondary')},
}
TRANSITIONS = {
    'work_order': {
        'open': {'assigned', 'in_progress', 'cancelled'},
        'assigned': {'open', 'in_progress', 'cancelled'},
        'in_progress': {'assigned', 'completed', 'cancelled'},
        'completed': {'in_progress', 'closed'},
        'closed': set(),
        'cancelled': set(),
    },
    'incident': {'new': {'review', 'closed', 'discarded', 'converted'}, 'review': {'new', 'closed', 'discarded', 'converted'},
                 'closed': {'review'}, 'discarded': {'review'}, 'converted': set()},
}
ENTITY_LABELS = {'work_order': 'Orden de trabajo', 'incident': 'Aviso', 'equipment': 'Equipo', 'tool': 'Herramienta',
                 'spare_part': 'Refacción', 'schedule': 'Preventivo programado'}


def state_label(entity, value):
    return STATES.get(entity, {}).get(value, (value or '—', 'secondary'))


def can_transition(entity, old, new):
    """True si el cambio de estado es válido. Sin reglas definidas para la entidad, se permite."""
    if old == new or entity not in TRANSITIONS or old is None:
        return True
    return new in TRANSITIONS[entity].get(old, set())


def allowed_next(entity, current):
    return sorted(TRANSITIONS.get(entity, {}).get(current, set()))


class StateChange(db.Model):
    __tablename__ = 'state_changes'

    id = db.Column(db.Integer, primary_key=True)
    entity = db.Column(db.String(30), nullable=False, index=True)
    record_id = db.Column(db.Integer, nullable=False, index=True)
    from_state = db.Column(db.String(40))
    to_state = db.Column(db.String(40))
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'))
    username = db.Column(db.String(80))
    reason = db.Column(db.String(500))
    source = db.Column(db.String(80))
    out_of_flow = db.Column(db.Boolean, default=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, index=True)


def _status_models():
    from app.models.equipment import Equipment
    from app.models.work_order import WorkOrder
    from app.blueprints.incidents.models import Incident
    from app.blueprints.tools.models import Tool
    return ((WorkOrder, 'work_order'), (Incident, 'incident'), (Equipment, 'equipment'), (Tool, 'tool'))


def _record_states(session, flush_context):
    """Después de guardar (ya con id), anota cada cambio de estado en la misma transacción."""
    from sqlalchemy import inspect as sa_inspect
    user_id = username = source = reason = None
    try:
        from flask import g, has_request_context, request
        from flask_login import current_user
        if has_request_context():
            source = request.endpoint
            reason = (getattr(g, 'state_reason', None) or request.form.get('state_reason') or request.form.get('reason')
                      or request.form.get('notes') or None)
            if current_user.is_authenticated:
                user_id, username = current_user.id, current_user.username
    except Exception:
        pass
    rows = []
    for model, entity in _status_models():
        for obj in list(session.new) + list(session.dirty):
            if not isinstance(obj, model) or obj.id is None:
                continue
            state = sa_inspect(obj)
            hist = state.attrs.status.history
            if not hist.has_changes():
                continue
            new = hist.added[0] if hist.added else None
            old = hist.deleted[0] if hist.deleted else None
            if old == new:
                continue
            rows.append({'entity': entity, 'record_id': obj.id, 'from_state': old, 'to_state': new, 'user_id': user_id,
                         'username': username, 'reason': (str(reason)[:500] if reason else None), 'source': source,
                         'out_of_flow': not can_transition(entity, old, new), 'created_at': datetime.utcnow()})
    if rows:
        session.connection().execute(StateChange.__table__.insert(), rows)


def _keep_old(target, value, oldvalue, initiator):
    return value


def install(app):
    from sqlalchemy import event
    if not event.contains(db.session.__class__, 'after_flush', _record_states):
        event.listen(db.session.__class__, 'after_flush', _record_states)
    # Para conocer el estado anterior aunque el registro se haya recargado (después de un commit)
    for model, _ in _status_models():
        if not event.contains(model.status, 'set', _keep_old):
            event.listen(model.status, 'set', _keep_old, active_history=True)
    app.jinja_env.globals['sami_tags'] = render_tags
    app.jinja_env.globals['state_badge'] = state_badge


def state_badge(entity, value):
    from app.core import status_catalog
    if entity in status_catalog.CATALOG:            # mismo texto, icono y color en todo el sistema
        return status_catalog.status_chip(entity, value)
    label, color = state_label(entity, value)
    return Markup(f'<span class="badge text-bg-{escape(color)}">{escape(label)}</span>')


def history(entity, record_id):
    return StateChange.query.filter_by(entity=entity, record_id=record_id).order_by(StateChange.id.desc()).all()


# ---------------------------------------------------------------------------
# Etiquetas
# ---------------------------------------------------------------------------
@dataclass
class TagDef:
    key: str
    entity: str
    label: str
    color: str
    icon: str
    kind: str                # condicion | informativa
    priority: int
    condition: object
    param: int = None        # p. ej. días
    param_label: str = ''
    help: str = ''


def _now():
    return datetime.utcnow()


def _open_wo_equipment():
    from flask import g, has_request_context
    if has_request_context() and hasattr(g, '_tag_open_wo'):
        return g._tag_open_wo
    from app.models.work_order import WorkOrder
    ids = {i for (i,) in db.session.query(WorkOrder.equipment_id).filter(
        WorkOrder.equipment_id.isnot(None), WorkOrder.status.notin_(('closed', 'cancelled')))}
    if has_request_context():
        g._tag_open_wo = ids
    return ids


def _planned_equipment():
    from flask import g, has_request_context
    if has_request_context() and hasattr(g, '_tag_planned'):
        return g._tag_planned
    from app.models.frequency_group import FrequencyGroup
    ids = set()
    for group in FrequencyGroup.query.filter_by(is_active=True):
        ids |= {e.id for e in group.equipments}
    if has_request_context():
        g._tag_planned = ids
    return ids


def _stock(part):
    from app.blueprints.spare_parts.models import InventoryStock
    rows = InventoryStock.query.filter_by(spare_part_id=part.id).all()
    current = sum(float(r.current_stock or 0) for r in rows)
    minimum = sum(float(r.minimum_stock or 0) for r in rows)
    return current, minimum


def _reserved(part):
    try:
        from app.blueprints.spare_parts.reservations import reserved_quantity
        return reserved_quantity(part.id)
    except Exception:
        return 0


def _wo_short(order, p):
    try:
        from app.blueprints.spare_parts.reservations import shortages_for_order
        return bool(shortages_for_order(order))
    except Exception:
        return False


OPEN_WO = ('open', 'assigned', 'in_progress')
TAGS = [
    TagDef('wo_overdue', 'work_order', 'Vencida', 'danger', 'fa-clock', 'condicion', 10,
           lambda o, p: o.status in OPEN_WO and o.priority_due_at is not None and o.priority_due_at < _now(),
           help='Pasó la fecha objetivo de su prioridad sin terminarse.'),
    TagDef('wo_high', 'work_order', 'Prioridad alta', 'warning', 'fa-bolt', 'informativa', 20,
           lambda o, p: o.status in OPEN_WO and o.priority_level in ('P0', 'P1', 'SEG'), help='Emergencia, urgente o seguridad.'),
    TagDef('wo_parts', 'work_order', 'Espera refacción', 'warning', 'fa-box-open', 'condicion', 30,
           lambda o, p: o.status in OPEN_WO and (o.pending_reason == 'repuesto' or _wo_short(o, p)),
           help='Marcada en espera de repuesto, o le faltan materiales reservados.'),
    TagDef('wo_stop', 'work_order', 'Espera parada', 'info', 'fa-pause', 'condicion', 40,
           lambda o, p: o.status in OPEN_WO and o.pending_reason == 'parada', help='Sólo puede hacerse con el equipo parado.'),
    TagDef('wo_unassigned', 'work_order', 'Sin técnico', 'secondary', 'fa-user-slash', 'condicion', 50,
           lambda o, p: o.status in ('open',) and not o.assigned_to_id, help='Nadie la tiene asignada.'),
    TagDef('eq_critical', 'equipment', 'Crítico', 'danger', 'fa-triangle-exclamation', 'informativa', 10,
           lambda o, p: o.criticality == 'A', help='Criticidad A.'),
    TagDef('eq_open_wo', 'equipment', 'Con OT abierta', 'warning', 'fa-screwdriver-wrench', 'condicion', 20,
           lambda o, p: o.id in _open_wo_equipment(), help='Tiene al menos una orden sin cerrar.'),
    TagDef('eq_warranty', 'equipment', 'Garantía por vencer', 'info', 'fa-shield-halved', 'condicion', 30,
           lambda o, p: getattr(o, 'warranty_until', None) is not None and date.today() <= o.warranty_until <= date.today() + timedelta(days=p),
           param=60, param_label='Días antes', help='La garantía vence dentro del plazo indicado.'),
    TagDef('eq_no_plan', 'equipment', 'Sin plan', 'secondary', 'fa-calendar-xmark', 'condicion', 40,
           lambda o, p: o.status != 'Retirado' and o.maintenance_model in ('condicional', 'sistematico', 'alta_disponibilidad')
           and o.id not in _planned_equipment(), help='Su estrategia pide mantenimiento programado y no está en ningún plan activo.'),
    TagDef('sp_out', 'spare_part', 'Agotada', 'danger', 'fa-circle-xmark', 'condicion', 10,
           lambda o, p: not getattr(o, 'is_emergency', False) and _stock(o)[0] <= 0, help='Sin existencias.'),
    TagDef('sp_low', 'spare_part', 'Bajo mínimo', 'warning', 'fa-arrow-down', 'condicion', 20,
           lambda o, p: not getattr(o, 'is_emergency', False) and 0 < _stock(o)[0] <= _stock(o)[1], help='Existencias en o por debajo del mínimo.'),
    TagDef('sp_reserved', 'spare_part', 'Reservada', 'info', 'fa-lock', 'informativa', 30,
           lambda o, p: _reserved(o) > 0, help='Parte de las existencias está apartada para órdenes.'),
    TagDef('inc_safety', 'incident', 'Riesgo de seguridad', 'danger', 'fa-helmet-safety', 'informativa', 10,
           lambda o, p: o.is_open and o.safety_risk, help='Quien reportó marcó riesgo de seguridad.'),
    TagDef('inc_prod', 'incident', 'Afecta producción', 'warning', 'fa-industry', 'informativa', 20,
           lambda o, p: o.is_open and o.affects_production, help='Detiene o afecta la producción.'),
    TagDef('inc_old', 'incident', 'Sin atender', 'secondary', 'fa-hourglass-half', 'condicion', 30,
           lambda o, p: o.status == 'new' and o.created_at is not None and o.created_at < _now() - timedelta(days=p),
           param=2, param_label='Días', help='Nadie la ha revisado en el plazo indicado.'),
]
TAG_BY_KEY = {t.key: t for t in TAGS}


class TagRule(db.Model):
    """Ajustes de cada etiqueta hechos por el administrador."""
    __tablename__ = 'tag_rules'

    key = db.Column(db.String(40), primary_key=True)
    label = db.Column(db.String(60))
    color = db.Column(db.String(20))
    icon = db.Column(db.String(40))
    priority = db.Column(db.Integer)
    param = db.Column(db.Integer)
    visible = db.Column(db.Boolean, default=True)
    active = db.Column(db.Boolean, default=True)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


def effective_tags():
    from flask import g, has_request_context
    if has_request_context() and hasattr(g, '_tag_defs'):
        return g._tag_defs
    try:
        rules = {r.key: r for r in TagRule.query.all()}
    except Exception:
        db.session.rollback()
        rules = {}
    out = []
    for t in TAGS:
        r = rules.get(t.key)
        out.append({'def': t, 'key': t.key, 'entity': t.entity, 'label': (r.label if r and r.label else t.label),
                    'color': (r.color if r and r.color else t.color), 'icon': (r.icon if r and r.icon else t.icon),
                    'priority': r.priority if r and r.priority is not None else t.priority,
                    'param': r.param if r and r.param is not None else t.param,
                    'visible': r.visible if r else True, 'active': r.active if r else True})
    out.sort(key=lambda x: x['priority'])
    if has_request_context():
        g._tag_defs = out
    return out


def entity_of(obj):
    from app.models.equipment import Equipment
    from app.models.work_order import WorkOrder
    from app.blueprints.incidents.models import Incident
    from app.blueprints.spare_parts.models import SparePart
    for cls, name in ((WorkOrder, 'work_order'), (Equipment, 'equipment'), (Incident, 'incident'), (SparePart, 'spare_part')):
        if isinstance(obj, cls):
            return name
    return None


def tags_for(obj):
    entity = entity_of(obj)
    if not entity:
        return []
    result = []
    for t in effective_tags():
        if t['entity'] != entity or not t['active'] or not t['visible']:
            continue
        try:
            if t['def'].condition(obj, t['param']):
                result.append(t)
        except Exception:
            continue
    return result


def render_tags(obj, limit=4):
    items = tags_for(obj)[:limit]
    return Markup(''.join(
        f'<span class="badge text-bg-{escape(t["color"])} sami-tag me-1" title="{escape(t["def"].help)}">'
        f'<i class="fas {escape(t["icon"])} me-1"></i>{escape(t["label"])}</span>' for t in items))
