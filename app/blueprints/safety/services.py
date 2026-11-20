import json
from datetime import datetime

from sqlalchemy import or_

from app import db
from app.blueprints.safety.models import SafetyEvidence, SafetyLockout, SafetyProcedure, SafetyProcedureLink
from app.services.common import IMAGE_EXT, notify_roles, rule_roles, save_upload

DEFAULT_LOTO = {
    'code': 'SEG-LOTO-001',
    'name': 'Bloqueo y etiquetado de energías peligrosas (plantilla)',
    'procedure_type': 'LOTO (bloqueo / etiquetado)',
    'description': 'Plantilla basada en OSHA 29 CFR 1910.147. Sustitúyela o compleméntala con el '
                   'procedimiento oficial de la planta (puedes adjuntarlo desde Documentación).',
    'energy_sources': 'Eléctrica\nNeumática\nHidráulica\nMecánica (resortes, gravedad, inercia)\nTérmica',
    'required_ppe': 'Lentes de seguridad\nGuantes\nCalzado de seguridad\nCandado y tarjeta personal',
    'steps': ('Notificar al personal afectado y al líder de línea que el equipo se detendrá\n'
              'Identificar todas las fuentes de energía del equipo\n'
              'Apagar el equipo con los controles normales de operación\n'
              'Aislar las fuentes de energía (interruptores, válvulas)\n'
              'Colocar candado y tarjeta personal en cada punto de aislamiento\n'
              'Liberar o restringir la energía residual (purgar aire, bloquear partes, descargar capacitores)\n'
              'Verificar el aislamiento intentando arrancar el equipo (prueba de arranque)'),
    'release_steps': ('Retirar herramientas y materiales; reinstalar guardas\n'
                      'Verificar que no haya personal en la zona de riesgo\n'
                      'Retirar candados y tarjetas (sólo quien los colocó)\n'
                      'Restablecer las fuentes de energía\n'
                      'Notificar al personal afectado que el equipo está liberado'),
}


def seed_default_procedure():
    if SafetyProcedure.query.count() == 0:
        db.session.add(SafetyProcedure(**DEFAULT_LOTO, requires_photo_before=True, requires_photo_after=True))
        db.session.commit()


def preventive_key(group_id, equipment_id):
    return f'{group_id}:{equipment_id}'


def _active(query):
    return query.join(SafetyProcedure).filter(SafetyProcedure.is_active.is_(True))


def procedures_for_group(group, activities, equipment=None):
    activity_ids = [a.id for a in activities] or [0]
    conditions = [SafetyProcedureLink.group_id == group.id, SafetyProcedureLink.activity_id.in_(activity_ids)]
    if equipment is not None:
        conditions.append(SafetyProcedureLink.equipment_id == equipment.id)
    links = _active(SafetyProcedureLink.query.filter(or_(*conditions))).all()
    return _unique(links)


def procedures_for_work_order(order):
    conditions = [SafetyProcedureLink.work_order_id == order.id]
    if order.equipment_id:
        conditions.append(SafetyProcedureLink.equipment_id == order.equipment_id)
    return _unique(_active(SafetyProcedureLink.query.filter(or_(*conditions))).all())


def _unique(links):
    seen, result = set(), []
    for link in links:
        if link.procedure_id not in seen:
            seen.add(link.procedure_id)
            result.append(link.procedure)
    return result


def open_lockout(context_type, context_key, user_id=None):
    query = SafetyLockout.query.filter_by(context_type=context_type, context_key=str(context_key), status='applied')
    if user_id:
        query = query.filter_by(user_id=user_id)
    return query.order_by(SafetyLockout.applied_at.desc()).first()


def resolve_context(context_type, context_key):
    """Devuelve (equipment, procedimientos, descripción) para un contexto."""
    from app.models.equipment import Equipment
    from app.models.frequency_group import FrequencyGroup
    from app.models.work_order import WorkOrder
    if context_type == 'preventive':
        group_id, equipment_id = (int(x) for x in str(context_key).split(':'))
        group = db.session.get(FrequencyGroup, group_id)
        equipment = db.session.get(Equipment, equipment_id)
        if not group or not equipment:
            return None, [], ''
        activities = [a for a in group.activities if a.is_active]
        return equipment, procedures_for_group(group, activities, equipment), f'Preventivo "{group.name}"'
    if context_type == 'work_order':
        order = db.session.get(WorkOrder, int(context_key))
        if not order:
            return None, [], ''
        return order.equipment, procedures_for_work_order(order), f'OT {order.number}'
    return None, [], ''


class SafetyError(ValueError):
    pass


def apply_lockout(context_type, context_key, equipment, procedures, user, form, files):
    confirmed = {}
    missing = []
    for proc in procedures:
        for idx, step in enumerate(proc.step_list):
            ok = form.get(f'step_{proc.id}_{idx}') == '1'
            confirmed[f'{proc.id}:{idx}'] = ok
            if not ok:
                missing.append(step)
    if missing:
        raise SafetyError(f'Faltan pasos por confirmar: {missing[0]}' + (f' (+{len(missing) - 1})' if len(missing) > 1 else ''))
    from app.core.settings_schema import cfg
    photos = [f for f in files.getlist('photos_before') if f and f.filename]
    if (cfg('safety.force_photo_before') or any(p.requires_photo_before for p in procedures)) and not photos:
        raise SafetyError('Se requiere al menos una foto de los candados y etiquetas colocados.')

    lockout = SafetyLockout(context_type=context_type, context_key=str(context_key),
                            equipment_id=equipment.id if equipment else None, user_id=user.id,
                            procedure_ids=','.join(str(p.id) for p in procedures),
                            steps_confirmed=json.dumps(confirmed), lock_numbers=(form.get('lock_numbers') or '')[:200],
                            notes=form.get('notes') or None)
    db.session.add(lockout)
    db.session.flush()
    _save_photos(lockout, photos, 'before', user.id)
    db.session.commit()

    roles = rule_roles('safety_lockout_applied', '')
    if roles:
        where = equipment.code if equipment else context_key
        notify_roles(roles, f'🔒 Bloqueo LOTO aplicado en {where}',
                     f'{user.username} aplicó bloqueo en {where}.', 'safety_lockout_applied',
                     related_id=lockout.id, endpoint='safety.lockout_view', exclude_user_id=user.id, id=lockout.id)
    return lockout


def _save_photos(lockout, files, phase, user_id):
    for f in files:
        info = save_upload(f, 'safety', f'lockout_{lockout.id}', allowed=IMAGE_EXT)
        db.session.add(SafetyEvidence(lockout_id=lockout.id, phase=phase, file_path=info['relative_path'],
                                      original_name=info['original_name'], user_id=user_id))


def release_requirements_missing(lockout, files):
    from app.core.settings_schema import cfg
    photos = [f for f in files.getlist('release_photos') if f and f.filename]
    if (cfg('safety.force_photo_after') or any(p.requires_photo_after for p in lockout.procedures)) and not photos:
        return 'Se requiere la foto de retiro de candados/etiquetas para cerrar el trabajo.'
    return None


def release_lockout(lockout, files, user_id, notes=None, work_order_id=None):
    photos = [f for f in files.getlist('release_photos') if f and f.filename]
    extra = [f for f in files.getlist('extra_photos') if f and f.filename]
    _save_photos(lockout, photos, 'after', user_id)
    _save_photos(lockout, extra, 'extra', user_id)
    lockout.status = 'released'
    lockout.released_at = datetime.utcnow()
    lockout.release_notes = notes
    if work_order_id:
        lockout.work_order_id = work_order_id
    db.session.flush()


def next_code():
    n = SafetyProcedure.query.count() + 1
    code = f'SEG-{n:03d}'
    while SafetyProcedure.query.filter_by(code=code).first():
        n += 1
        code = f'SEG-{n:03d}'
    return code
