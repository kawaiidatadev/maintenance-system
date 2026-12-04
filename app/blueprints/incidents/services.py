"""Reglas de negocio de incidencias y su conversión bidireccional con órdenes de trabajo."""
from datetime import datetime

from app import db
from app.blueprints.incidents.models import Incident, IncidentAttachment, IncidentHistory, OPEN_STATUSES
from app.models.work_order import WorkOrder
from app.services.common import DOC_EXT, save_upload, notify_roles, rule_roles

PRIORITY_TO_TEXT = {'low': 'Baja', 'medium': 'Media', 'high': 'Alta', 'critical': 'CRÍTICA'}


class IncidentError(ValueError):
    pass


def log(incident, user_id, action, notes=None, from_status=None, to_status=None, work_order_id=None):
    entry = IncidentHistory(incident_id=incident.id, user_id=user_id, action=action, notes=notes,
                            from_status=from_status, to_status=to_status, work_order_id=work_order_id)
    db.session.add(entry)
    return entry


def add_attachments(incident, files, user_id):
    added = 0
    for f in files or []:
        if not f or not f.filename:
            continue
        info = save_upload(f, 'incidents', f'inc_{incident.id}', allowed=DOC_EXT)
        db.session.add(IncidentAttachment(incident_id=incident.id, file_path=info['relative_path'],
                                          original_name=info['original_name'], mime_type=info['mime'],
                                          file_size=info['size'], uploaded_by_id=user_id))
        added += 1
    return added


def create_incident(data, files, user, op_id=None, skip_photo=False):
    from app.core.settings_schema import cfg
    title = (data.get('title') or '').strip()
    if not title:
        raise IncidentError('El título es obligatorio.')
    if not skip_photo and cfg('incidents.require_photo') and not any(f and f.filename for f in (files or [])):
        raise IncidentError('Adjunta al menos una foto o evidencia.')
    equipment_id = data.get('equipment_id')
    incident = Incident(
        title=title[:200],
        description=(data.get('description') or '').strip(),
        category=data.get('category') or 'Otro',
        priority=data.get('priority') if data.get('priority') in PRIORITY_TO_TEXT else cfg('incidents.default_priority'),
        equipment_id=int(equipment_id) if str(equipment_id or '').isdigit() else None,
        location=(data.get('location') or '').strip()[:200] or None,
        affects_production=bool(data.get('affects_production')),
        safety_risk=bool(data.get('safety_risk')),
        reported_by_id=user.id,
        status='new',
    )
    if cfg('incidents.safety_escalates') and incident.safety_risk and incident.priority in ('low', 'medium'):
        incident.priority = 'high'
    from app.core.record_codes import CodeError, insert as insert_with_code
    try:
        insert_with_code(incident, 'incident', data)   # folio automático o el que escribió quien reporta
    except CodeError as exc:
        raise IncidentError(str(exc)) from exc
    if op_id:  # capturado sin conexión: el identificador se guarda en la misma transacción
        from app.core.models import SyncOperation
        db.session.add(SyncOperation(op_id=op_id, kind='incident', target_table='incidents', target_id=incident.id,
                                     username=user.username))
    add_attachments(incident, files, user.id)
    log(incident, user.id, 'created', to_status='new')
    db.session.commit()

    roles = rule_roles('incident_created', 'supervisor,admin')
    if roles:
        where = incident.equipment.code if incident.equipment else (incident.location or 'sin ubicación')
        notify_roles(roles, f'🚨 Incidencia {incident.number} ({PRIORITY_TO_TEXT[incident.priority]})',
                     f'{incident.title} — {where}. Reportó: {user.username}', 'incident_created',
                     related_id=incident.id, endpoint='incidents.view', exclude_user_id=user.id,
                     id=incident.id)
    return incident


TRANSITIONS = {
    'new': {'review', 'closed', 'discarded'},
    'review': {'new', 'closed', 'discarded'},
    'closed': {'review'},
    'discarded': {'review'},
    'converted': set(),
}


def change_status(incident, new_status, user, notes=None):
    if new_status not in TRANSITIONS.get(incident.status, set()):
        raise IncidentError(f'No se puede pasar de "{incident.status_label}" a "{new_status}".')
    if new_status in ('closed', 'discarded') and not (notes or '').strip():
        raise IncidentError('Indica la resolución o el motivo para cerrar/descartar.')
    old = incident.status
    incident.status = new_status
    if new_status in ('closed', 'discarded'):
        incident.closed_at = datetime.utcnow()
        incident.closed_by_id = user.id
        incident.resolution = notes
    else:
        incident.closed_at = None
        incident.closed_by_id = None
    log(incident, user.id, 'status', notes=notes, from_status=old, to_status=new_status)
    db.session.commit()


def convert_to_work_order(incident, user, assigned_to_id=None, notes=None, priority_level=None):
    from app.services.license_service import LicenseService
    from app.utils.work_order_utils import generate_work_order_number

    if incident.status not in OPEN_STATUSES:
        raise IncidentError('Sólo las incidencias abiertas pueden convertirse en OT.')
    if not LicenseService.can_create('work_orders'):
        raise IncidentError('Se alcanzó el límite de órdenes de trabajo de la licencia.')

    flags = ''
    if incident.affects_production:
        flags += ' · AFECTA PRODUCCIÓN'
    if incident.safety_risk:
        flags += ' · RIESGO DE SEGURIDAD'
    description = (f'[{incident.number}] {incident.title}\n\n{incident.description or ""}\n\n'
                   f'Prioridad: {incident.priority_label} · Categoría: {incident.category}{flags}')
    if notes:
        description += f'\nIndicaciones: {notes}'

    order = WorkOrder(
        number=generate_work_order_number(),
        equipment_id=incident.equipment_id,
        problem_description=description,
        created_by_id=user.id,
        status='assigned' if assigned_to_id else 'open',
        work_type='corrective',
        needs_equipment_registration=incident.equipment_id is None,
        temporary_location=None if incident.equipment_id else (incident.location or 'Sin ubicación'),
        temporary_description=None if incident.equipment_id else incident.title[:200],
    )
    if assigned_to_id:
        order.assigned_to_id = assigned_to_id
        order.assigned_at = datetime.utcnow()
    from app.blueprints.metodo.services import LEVELS
    if priority_level in LEVELS:              # prioridad decidida al convertir (se puede cambiar después en la OT)
        order.priority_level = priority_level
    from app.services.folios import insert_with_folio
    insert_with_folio(order, 'number', generate_work_order_number)
    incident = db.session.get(Incident, incident.id)  # recargar por si hubo reintento

    # Copiar evidencias a la OT como adjuntos (mismo archivo físico)
    from app.models.attachment import Attachment
    for att in incident.attachments:
        db.session.add(Attachment(work_order_id=order.id, filename=att.file_path.rsplit('/', 1)[-1],
                                  original_filename=att.original_name, file_path=att.file_path,
                                  file_size=att.file_size or 0, file_type=att.mime_type,
                                  description=f'Evidencia de {incident.number}',
                                  uploaded_by_id=att.uploaded_by_id))

    old = incident.status
    incident.status = 'converted'
    incident.work_order_id = order.id
    from app.blueprints.line_stops.causes import on_incident_converted
    on_incident_converted(incident, order)     # paros ligados a este aviso -> quedan ligados a la OT (v2.21)
    log(incident, user.id, 'converted', notes=notes, from_status=old, to_status='converted',
        work_order_id=order.id)
    db.session.commit()
    LicenseService.increment_count('work_orders')

    if assigned_to_id:
        from flask import url_for
        from app.notifications_helper import create_notification
        try:
            create_notification(user_id=assigned_to_id, title=f'OT asignada: {order.number}',
                                message=f'Se te asignó la OT {order.number} (desde {incident.number}).',
                                event_type='work_order_assigned', related_id=order.id,
                                link=url_for('work_orders.view_order', id=order.id, _external=True))
        except Exception:
            db.session.rollback()
    roles = rule_roles('incident_converted', '')
    if roles:
        notify_roles(roles, f'🛠️ {incident.number} → {order.number}',
                     f'La incidencia "{incident.title}" se convirtió en la OT {order.number}.',
                     'incident_converted', related_id=order.id, endpoint='work_orders.view_order',
                     exclude_user_id=user.id, id=order.id)
    return order


def can_revert(order):
    return (order is not None and order.work_type == 'corrective'
            and order.status in ('open', 'assigned') and order.start_date is None)


def work_order_to_incident(order, user, notes=None):
    """Regresa una OT no iniciada a incidencia (la OT queda cancelada con trazabilidad)."""
    if not can_revert(order):
        raise IncidentError('Sólo una OT correctiva abierta/asignada y sin iniciar puede regresar a incidencia.')
    if not (notes or '').strip():
        raise IncidentError('Indica el motivo para regresar la OT a incidencia.')

    incident = Incident.query.filter_by(work_order_id=order.id).first()
    if incident:
        old = incident.status
        incident.status = 'review'
        incident.work_order_id = None
        log(incident, user.id, 'reverted', notes=notes, from_status=old, to_status='review',
            work_order_id=order.id)
    else:
        first_line = (order.problem_description or 'Incidencia desde OT').strip().splitlines()[0]
        incident = Incident(number=Incident.generate_number(), title=first_line[:200],
                            description=order.problem_description, category='Otro', priority='medium',
                            equipment_id=order.equipment_id, location=order.temporary_location,
                            reported_by_id=order.created_by_id or user.id, status='review')
        from app.services.folios import insert_with_folio
        insert_with_folio(incident, 'number', Incident.generate_number)
        order = db.session.get(WorkOrder, order.id)
        log(incident, user.id, 'from_work_order', notes=notes, to_status='review', work_order_id=order.id)

    order.status = 'cancelled'
    order.resolution_summary = f'Cancelada: regresada a incidencia {incident.number}. Motivo: {notes}'
    db.session.commit()
    return incident
