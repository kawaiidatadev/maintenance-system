"""OT que nacen de otro documento y quedan ligadas a él (v2.20).

* Paro de línea -> OT correctiva que lo atiende (``line_stops.work_order_id``).
* Hallazgo en una OT (normalmente preventiva) -> OT correctiva con ``origin_work_order_id``.

Buena práctica: la falla que se encuentra durante un preventivo NO se repara «dentro» de la OT preventiva si va más
allá de un ajuste menor; se abre una OT correctiva ligada. Así el preventivo conserva su tiempo y costo planeados, y
el correctivo registra su propio costo (incluido el paro) y su causa, sin mezclar indicadores.
"""
from datetime import datetime

from app import db


class LinkError(ValueError):
    pass


def _new_corrective(user, description, equipment_id=None, location=None, short=None, priority_level=None):
    from app.models.work_order import WorkOrder
    from app.services.folios import insert_with_folio
    from app.services.license_service import LicenseService
    from app.utils.work_order_utils import generate_work_order_number

    if not LicenseService.can_create('work_orders'):
        raise LinkError('Se alcanzó el límite de órdenes de trabajo de la licencia.')
    order = WorkOrder(
        number=generate_work_order_number(), equipment_id=equipment_id, problem_description=description,
        created_by_id=user.id, status='open', work_type='corrective', detected_at=datetime.utcnow(),
        needs_equipment_registration=equipment_id is None,
        temporary_location=None if equipment_id else (location or 'Sin ubicación')[:200],
        temporary_description=None if equipment_id else (short or description)[:200],
    )
    from app.blueprints.metodo.services import LEVELS
    if priority_level in LEVELS:
        order.priority_level = priority_level
    insert_with_folio(order, 'number', generate_work_order_number)
    LicenseService.increment_count('work_orders')
    return order


def order_from_line_stop(stop, user):
    from app.blueprints.line_stops.models import LineStopStatus
    if stop.work_order_id:
        raise LinkError(f'Este paro ya está ligado a la OT {stop.work_order.number}.')
    if stop.status not in (LineStopStatus.CONFIRMED, LineStopStatus.RESOLVED):
        raise LinkError('Primero el supervisor debe confirmar el paro.')
    incident = stop.incident
    if incident is not None and incident.status in ('new', 'review'):
        # el paro ya generó su aviso a mantenimiento: se convierte ese aviso (no se duplica la solicitud)
        from app.blueprints.incidents.services import IncidentError, convert_to_work_order
        try:
            order = convert_to_work_order(incident, user, priority_level='P1')
        except IncidentError as exc:
            raise LinkError(str(exc)) from exc
        db.session.expire(stop)
        if not stop.work_order_id:
            stop.work_order_id = order.id
        if stop.downtime_hours and not order.downtime_hours:
            order.downtime_hours = stop.downtime_hours
        _history(stop, user, f'Aviso {incident.number} convertido en la OT {order.number} para atender el paro')
        db.session.commit()
        return order
    if incident is not None and incident.work_order_id:
        return link_line_stop(stop, incident.work_order.number, user)
    folio = stop.number or f'Paro #{stop.id}'
    text = f'[{folio}] Paro de línea en {stop.area}\n\n{stop.initial_comment or ""}'.strip()
    if stop.resolution_comment:
        text += f'\n\nSolución registrada en el paro: {stop.resolution_comment}'
    order = _new_corrective(user, text, location=stop.area, short=f'Paro de línea {folio}', priority_level='P1')
    if stop.downtime_hours:
        order.downtime_hours = stop.downtime_hours
    stop.work_order_id = order.id
    _history(stop, user, f'OT {order.number} generada para atender el paro')
    db.session.commit()
    return order


def link_line_stop(stop, number, user):
    from sqlalchemy import func
    from app.models.work_order import WorkOrder
    number = (number or '').strip()
    order = WorkOrder.query.filter(func.lower(WorkOrder.number) == number.lower()).first() if number else None
    if order is None:
        raise LinkError(f'No existe la OT «{number}».')
    if order.status == 'cancelled':
        raise LinkError(f'La OT {order.number} está cancelada.')
    stop.work_order_id = order.id
    _history(stop, user, f'Ligado a la OT {order.number}')
    db.session.commit()
    return order


def _history(stop, user, comment):
    try:
        from app.blueprints.line_stops.membership import ls_role
        from app.blueprints.line_stops.services import add_history_entry
        add_history_entry(stop.id, user.id, ls_role(user), 'work_order', comment=comment)
    except Exception:   # noqa: BLE001 - el historial no debe impedir la liga
        pass


def order_from_finding(origin, user, description, priority_level=None):
    """OT correctiva por una falla encontrada durante ``origin`` (p. ej. una OT preventiva)."""
    description = (description or '').strip()
    if len(description) < 5:
        raise LinkError('Describe la falla encontrada (qué viste y dónde).')
    if origin.status == 'cancelled':
        raise LinkError('La OT de origen está cancelada.')
    eq = origin.equipment
    text = f'[Hallazgo en {origin.number}] {description}'
    order = _new_corrective(user, text, equipment_id=origin.equipment_id,
                            location=None if eq else origin.temporary_location,
                            short=None if eq else origin.temporary_description, priority_level=priority_level)
    order.origin_work_order_id = origin.id
    db.session.commit()
    return order
