"""Relación servicio externo ↔ orden de trabajo: vincular, desvincular, convertir y revertir.

Reglas:
* Un servicio se liga a lo más a una OT; una OT puede tener varios servicios.
* Sólo OT correctivas no canceladas; si ambos tienen equipo, debe ser el mismo.
* Vincular NO cambia el estado de la OT (el cierre automático sólo ocurre al finalizar el servicio).
* Desvincular exige motivo y deja la OT intacta.
* Convertir crea una OT correctiva nueva con folio seguro y la marca como generada por el servicio.
* Revertir una conversión cancela la OT sólo si fue generada por el servicio y no tiene avance
  (no fue iniciada/completada por un técnico, sin consumos de refacciones, sin adjuntos ni otros
  servicios). Con avance sólo se permite desvincular.
* Todo queda en el historial del servicio (ExternalServiceHistory) y en la nota de la OT.
"""
from datetime import datetime, timedelta
from decimal import Decimal

from flask_login import current_user

from app import db
from app.blueprints.external_services.models import ExternalService
from app.models.work_order import WorkOrder
from app.services import money

MANAGER_ROLES = ('admin', 'supervisor')


class LinkError(ValueError):
    pass


def can_manage(user=None):
    user = user or current_user
    return bool(user and user.is_authenticated and user.role in MANAGER_ROLES)


def _history(service, field, old, new):
    from app.blueprints.external_services.models import ExternalServiceHistory
    db.session.add(ExternalServiceHistory(service_id=service.id, user_id=current_user.id, action='update',
                                          field_name=field, old_value=old, new_value=new))


def _note(order, text):
    stamp = datetime.utcnow().strftime('%Y-%m-%d %H:%M')
    who = getattr(current_user, 'username', 'sistema')
    order.resolution_summary = (order.resolution_summary or '') + f'\n[{stamp}] {text} (Usuario: {who})'


# ---------------------------------------------------------------------------
# Dinero del servicio
# ---------------------------------------------------------------------------
def transaction_date(service):
    return service.start_date or (service.created_at.date() if service.created_at else None)


def service_conversion(service):
    """Costo del servicio convertido a moneda base con la tasa de la fecha de la transacción."""
    if service.cost is None:
        return None
    return money.to_base(service.cost, service.currency_code, transaction_date(service),
                         stored_rate=service.exchange_rate_to_base)


def missing_rate(service):
    conv = service_conversion(service)
    return bool(conv is not None and not conv.ok)


# ---------------------------------------------------------------------------
# Avance de una OT (para decidir si una conversión puede revertirse)
# ---------------------------------------------------------------------------
def work_order_progress(order, ignore_service=None):
    """Lista de razones por las que la OT tiene avance propio."""
    from app.blueprints.spare_parts.models import SparePartMovement
    from app.models.attachment import Attachment
    reasons = []
    if order.status in ('in_progress', 'completed'):
        reasons.append(f'la OT está en estado "{order.status}"')
    if SparePartMovement.query.filter_by(work_order_id=order.id).count():
        reasons.append('tiene consumos de refacciones')
    if Attachment.query.filter_by(work_order_id=order.id).count():
        reasons.append('tiene archivos adjuntos')
    others = ExternalService.query.filter(ExternalService.work_order_id == order.id,
                                          ExternalService.is_deleted.is_(False))
    if ignore_service is not None:
        others = others.filter(ExternalService.id != ignore_service.id)
    if others.count():
        reasons.append('tiene otros servicios externos vinculados')
    return reasons


def can_revert(service):
    order = service.work_order
    return bool(order and service.work_order_generated and order.status != 'cancelled'
                and not work_order_progress(order, ignore_service=service))


# ---------------------------------------------------------------------------
# Operaciones
# ---------------------------------------------------------------------------
def validate_link(service, order):
    if service.is_deleted:
        raise LinkError('El servicio está eliminado.')
    if order is None:
        raise LinkError('La orden de trabajo no existe.')
    if order.status == 'cancelled':
        raise LinkError(f'La OT {order.number} está cancelada.')
    if order.work_type != 'corrective':
        raise LinkError('Sólo se pueden vincular órdenes correctivas.')
    if service.equipment_id and order.equipment_id and service.equipment_id != order.equipment_id:
        raise LinkError(f'La OT {order.number} es de otro equipo.')
    if service.work_order_id and service.work_order_id != order.id:
        raise LinkError('El servicio ya está vinculado a otra OT; desvincúlalo primero.')


def link_work_order(service, order, notes=None):
    validate_link(service, order)
    if service.work_order_id == order.id:
        return order
    service.work_order_id = order.id
    service.work_order_generated = False
    if not service.equipment_id and order.equipment_id:
        service.equipment_id = order.equipment_id
    _history(service, 'work_order_id', None, f'Vinculada a {order.number}' + (f' · {notes}' if notes else ''))
    _note(order, f'Servicio externo {service.code} vinculado' + (f': {notes}' if notes else ''))
    db.session.commit()
    return order


def unlink_work_order(service, reason):
    reason = (reason or '').strip()
    if not reason:
        raise LinkError('Indica el motivo para desvincular.')
    order = service.work_order
    if order is None:
        raise LinkError('El servicio no tiene OT vinculada.')
    service.work_order_id = None
    service.work_order_generated = False
    _history(service, 'work_order_id', order.number, f'Desvinculada. Motivo: {reason}')
    _note(order, f'Servicio externo {service.code} desvinculado. Motivo: {reason}')
    db.session.commit()
    return order


def _downtime_hours(service):
    if service.start_date and service.end_date and service.end_date >= service.start_date:
        return float((service.end_date - service.start_date).days * 24)
    return 0.0


def _description(service):
    conv = service_conversion(service)
    cost = money.fmt_conversion(conv) if conv is not None else 'sin costo registrado'
    return (f'SERVICIO EXTERNO {service.code}: {service.title}\n\n{service.description or ""}\n\n'
            f'Proveedor: {service.provider_name or "-"} · Costo: {cost}')


def convert_to_work_order(service, closed=None):
    """Crea una OT correctiva nueva a partir del servicio (folio seguro)."""
    from app.services.folios import insert_with_folio
    from app.services.license_service import LicenseService
    from app.utils.work_order_utils import generate_work_order_number
    if service.is_deleted:
        raise LinkError('El servicio está eliminado.')
    if service.work_order_id:
        raise LinkError('El servicio ya tiene una OT vinculada.')
    from app.blueprints.workflows.engine import can_proceed
    if not can_proceed('external_service', service):
        raise LinkError('El servicio tiene una aprobación pendiente o rechazada; no puede convertirse en OT.')
    if not LicenseService.can_create('work_orders'):
        raise LinkError('Se alcanzó el límite de órdenes de trabajo de la licencia.')
    closed = (service.status == 'finalizado') if closed is None else closed
    now = datetime.utcnow()
    actor_id = current_user.id if getattr(current_user, 'is_authenticated', False) else service.created_by_id
    order = WorkOrder(
        equipment_id=service.equipment_id,
        problem_description=_description(service),
        work_type='corrective',
        created_by_id=actor_id,
        created_at=now,
        needs_equipment_registration=service.equipment_id is None,
        temporary_location=None if service.equipment_id else (service.provider_name or 'Servicio externo'),
        temporary_description=None if service.equipment_id else service.title[:200],
        downtime_hours=_downtime_hours(service),
        root_cause=f'Servicio externo contratado (Proveedor: {service.provider_name or "-"})',
    )
    if closed:
        # Fechas coherentes: inicio >= creación, fin >= inicio, cierre >= fin (validación del modelo)
        order.status = 'closed'
        order.assigned_to_id = service.created_by_id
        order.assigned_at = now
        order.start_date = now
        order.completion_date = now + timedelta(seconds=1)
        order.closed_at = now + timedelta(seconds=2)
        order.closed_by_id = actor_id
        order.work_performed = 'Según factura/evidencia del servicio externo.'
        order.resolution_summary = f'Generada y cerrada a partir del servicio externo {service.code}.'
    else:
        order.status = 'open'
    insert_with_folio(order, 'number', generate_work_order_number)
    service = db.session.get(ExternalService, service.id)  # recargar por si hubo reintento de folio
    service.work_order_id = order.id
    service.work_order_generated = True
    _history(service, 'work_order_id', None, f'Convertido en OT {order.number}')
    db.session.commit()
    LicenseService.increment_count('work_orders')
    return order


def revert_conversion(service, reason):
    reason = (reason or '').strip()
    if not reason:
        raise LinkError('Indica el motivo para revertir la conversión.')
    order = service.work_order
    if order is None or not service.work_order_generated:
        raise LinkError('Este servicio no generó la OT vinculada; sólo puedes desvincularla.')
    progress = work_order_progress(order, ignore_service=service)
    if progress:
        raise LinkError('No se puede revertir: ' + '; '.join(progress) + '. Sólo puedes desvincular.')
    order.status = 'cancelled'
    _note(order, f'OT cancelada: se revirtió la conversión del servicio externo {service.code}. Motivo: {reason}')
    service.work_order_id = None
    service.work_order_generated = False
    _history(service, 'work_order_id', order.number, f'Conversión revertida (OT cancelada). Motivo: {reason}')
    db.session.commit()
    return order


def record_exchange_rate(service, rate):
    """Captura manual de la tasa (moneda del servicio → base) para la fecha del servicio."""
    from app.models.currency import Currency, ExchangeRate
    from app.blueprints.external_services.services import set_exchange_rate
    value = money.D(rate)
    if value is None or value <= 0:
        raise LinkError('Captura una tasa mayor a cero.')
    base = money.base_code()
    from_curr = Currency.query.filter_by(code=service.currency_code).first()
    to_curr = Currency.query.filter_by(code=base).first()
    if not from_curr or not to_curr or from_curr.id == to_curr.id:
        raise LinkError('El servicio no requiere tasa de cambio.')
    when = transaction_date(service) or datetime.utcnow().date()
    entry = ExchangeRate.query.filter_by(from_currency_id=from_curr.id, to_currency_id=to_curr.id, date=when).first()
    if entry is None:
        entry = ExchangeRate(from_currency_id=from_curr.id, to_currency_id=to_curr.id, date=when, rate=value)
        db.session.add(entry)
    else:
        entry.rate = value
    db.session.flush()
    from flask import g
    g.pop('_sami_rates', None)  # limpiar caché de tasas de la petición
    old = str(service.exchange_rate_to_base) if service.exchange_rate_to_base is not None else None
    set_exchange_rate(service, when)
    _history(service, 'exchange_rate_to_base', old, f'{value} {service.currency_code}→{base} ({when:%Y-%m-%d})')
    db.session.commit()
    return entry


# ---------------------------------------------------------------------------
# Contexto para la vista de la OT
# ---------------------------------------------------------------------------
def services_for_order(order):
    services = (ExternalService.query.filter(ExternalService.work_order_id == order.id,
                                             ExternalService.is_deleted.is_(False))
                .order_by(ExternalService.created_at).all())
    total = money.Total(money.base_code())
    rows = []
    for service in services:
        conv = service_conversion(service)
        if conv is not None:
            total.add(conv, service.code)
        rows.append({'service': service, 'conv': conv})
    candidates = []
    if can_manage() and order.work_type == 'corrective' and order.status != 'cancelled':
        query = ExternalService.query.filter(ExternalService.work_order_id.is_(None),
                                             ExternalService.is_deleted.is_(False))
        if order.equipment_id:
            query = query.filter((ExternalService.equipment_id == order.equipment_id) |
                                 (ExternalService.equipment_id.is_(None)))
        candidates = query.order_by(ExternalService.created_at.desc()).limit(50).all()
    return {'rows': rows, 'total': total, 'candidates': candidates, 'can_manage': can_manage(),
            'fmt': money.fmt, 'fmt_conversion': money.fmt_conversion}
