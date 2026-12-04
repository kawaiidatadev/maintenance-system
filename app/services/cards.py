"""Tarjeta común para OT, avisos, paros y compras.

Todas dicen lo mismo en el mismo lugar: folio y equipo arriba; estado (texto + icono) separado de la prioridad;
responsable actual con su puesto; cuánto lleva en la etapa y su plazo; motivo si está detenido; la siguiente acción
con su botón siempre abajo a la derecha; y quién lo actualizó y cuándo.
"""
from datetime import datetime

from flask import url_for

from app.core import status_catalog as sc


def _last_changes(entity, ids):
    """{id: (usuario, fecha)} del último cambio de estado registrado."""
    if not ids:
        return {}
    try:
        from app.core.states import StateChange
        rows = (StateChange.query.filter(StateChange.entity == entity, StateChange.record_id.in_(list(ids)))
                .order_by(StateChange.id.desc()).all())
    except Exception:   # noqa: BLE001
        return {}
    out = {}
    for r in rows:
        out.setdefault(r.record_id, (r.username, r.created_at))
    return out


def _equipment_line(eq):
    if not eq:
        return '', ''
    area = getattr(eq, 'location', '') or ''
    system = getattr(eq, 'system', None)
    if system is not None and getattr(system, 'name', None):
        area = f'{system.name}' + (f' · {area}' if area else '')
    return f'{eq.code} · {eq.name}', area


def work_order_card(o, changes=None, shortages=None):
    label, meaning, who, nxt = sc.info('work_order', o.status)
    since = {'assigned': o.assigned_at, 'in_progress': o.start_date, 'completed': o.completion_date,
             'closed': o.closed_at}.get(o.status) or o.created_at
    reason = None
    if o.status not in ('closed', 'cancelled'):
        if not o.assigned_to_id:
            reason = 'sin responsable'
        elif shortages and o.id in shortages:
            reason = 'sin refacción'
        elif getattr(o, 'pending_reason', None):
            reason = {'repuesto': 'esperando refacción', 'parada': 'esperando parada del equipo',
                      'otras': 'pendiente por otras causas'}.get(o.pending_reason, o.pending_reason)
    eq, area = _equipment_line(o.equipment)
    if not eq and getattr(o, 'temporary_description', None):
        eq = o.temporary_description
    upd = (changes or {}).get(o.id)
    responsible = o.assigned_to
    return {
        'kind': 'Orden de trabajo', 'icon': 'fa-screwdriver-wrench' if o.work_type == 'corrective' else 'fa-calendar-check',
        'folio': o.number, 'url': url_for('work_orders.view_order', id=o.id), 'title': (o.problem_description or '')[:140],
        'equipment': eq, 'area': area, 'entity': 'work_order', 'status': o.status,
        'priority': getattr(o, 'priority_level', None), 'show_priority': o.work_type == 'corrective',
        'responsible': sc.person(responsible) if responsible else None,
        'who_acts': who, 'since': since, 'due': getattr(o, 'priority_due_at', None), 'done': meaning in ('completado', 'cancelado'),
        'reason': reason, 'next': nxt, 'next_url': url_for('work_orders.view_order', id=o.id) if nxt else None,
        'updated_by': upd[0] if upd else (o.created_by.username if getattr(o, 'created_by', None) else None),
        'updated_at': upd[1] if upd else o.created_at,
    }


def incident_card(i, changes=None):
    label, meaning, who, nxt = sc.info('incident', i.status)
    eq, area = _equipment_line(i.equipment)
    upd = (changes or {}).get(i.id)
    reason = None
    if i.status in ('new', 'review') and not i.priority_level:
        reason = 'sin prioridad asignada'
    return {
        'kind': 'Aviso', 'icon': 'fa-bullhorn', 'folio': i.number, 'url': url_for('incidents.view', id=i.id),
        'title': i.title, 'equipment': eq or (i.location or ''), 'area': area, 'entity': 'incident', 'status': i.status,
        'priority': i.priority_level or i.priority, 'show_priority': True,
        'responsible': sc.person(i.reported_by) if i.reported_by else None, 'responsible_label': 'Reportó',
        'who_acts': who, 'since': i.updated_at or i.created_at, 'due': i.priority_due_at, 'done': meaning in ('completado', 'cancelado'),
        'reason': reason, 'next': nxt, 'next_url': url_for('incidents.view', id=i.id) if nxt else None,
        'flags': [f for f, on in (('Afecta producción', i.affects_production), ('Riesgo de seguridad', i.safety_risk)) if on],
        'updated_by': upd[0] if upd else None, 'updated_at': upd[1] if upd else i.updated_at,
    }


def line_stop_card(s):
    status = s.status.value if hasattr(s.status, 'value') else s.status
    label, meaning, who, nxt = sc.info('line_stop', status)
    actor = {'PENDING': None, 'CONFIRMED': s.supervisor, 'RESOLVED': s.resolved_by, 'DISCARDED': s.supervisor}.get(status)
    since = {'CONFIRMED': s.supervisor_decided_at, 'RESOLVED': s.resolved_at, 'DISCARDED': s.supervisor_decided_at}.get(status) or s.started_at
    end = s.resolved_at or (s.supervisor_decided_at if status == 'DISCARDED' else None) or datetime.utcnow()
    return {
        'kind': 'Paro de línea', 'icon': 'fa-circle-stop', 'folio': f'Paro #{s.id}', 'url': url_for('line_stops.detail', id=s.id),
        'title': (s.initial_comment or '')[:140], 'equipment': s.area_ref.name if s.area_ref else s.area, 'area': '',
        'entity': 'line_stop', 'status': status, 'priority': None, 'show_priority': False,
        'responsible': sc.person(actor) if actor else None, 'responsible_label': 'Decidió' if actor else 'Responsable',
        'who_acts': who, 'since': since, 'due': None, 'done': meaning in ('completado', 'cancelado'),
        'reason': 'esperando confirmación del supervisor' if status == 'PENDING' else None,
        'stopped': sc.human_delta(end - s.started_at) if s.started_at else '',
        'next': nxt, 'next_url': url_for('line_stops.detail', id=s.id) if nxt else None,
        'updated_by': (s.started_by.username if s.started_by else None), 'updated_at': since,
    }


def work_order_cards(orders):
    ids = [o.id for o in orders]
    changes = _last_changes('work_order', ids)
    shortages = set()
    try:
        from app.blueprints.spare_parts.reservations import MaterialReservation, shortages_for_order
        for o in orders:
            if o.status in ('open', 'assigned', 'in_progress') and MaterialReservation.query.filter_by(work_order_id=o.id, status='reservada').first():
                if shortages_for_order(o):
                    shortages.add(o.id)
    except Exception:   # noqa: BLE001
        pass
    return [work_order_card(o, changes, shortages) for o in orders]


def incident_cards(rows):
    changes = _last_changes('incident', [i.id for i in rows])
    return [incident_card(i, changes) for i in rows]
