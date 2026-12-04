"""Lógica de la app del técnico: vinculación con QR de un solo uso, datos para trabajar sin red y aplicación de
lo capturado en el celular.

Las operaciones de órdenes y preventivos se registran pasando por las MISMAS pantallas de SAMI (se reenvía el
formulario en nombre del técnico dentro del servidor). Así aplican exactamente las mismas reglas: bloqueo LOTO,
equipo de protección, mediciones obligatorias, consumo de refacciones, PDF, avisos y correos.
"""
import hashlib
import io
import secrets
from datetime import datetime, timedelta

from app import db
from app.blueprints.movil.models import MobileDevice, MobilePairing

KINDS = {
    'wo_start': 'Iniciar orden',
    'wo_complete': 'Terminar orden',
    'preventive': 'Preventivo ejecutado',
    'incident': 'Aviso nuevo',
}
MAX_FILES = 12
MAX_FILE_MB = 15


class PairingError(Exception):
    pass


class Conflict(Exception):
    """La operación no puede aplicarse tal cual (la orden cambió, falta un requisito…): la decide una persona."""


def _hash(raw):
    return hashlib.sha256((raw or '').encode('utf-8')).hexdigest()


def pair_minutes():
    from app.core.settings_schema import cfg
    try:
        return max(2, min(int(cfg('movil.pair_minutes') or 10), 120))
    except (TypeError, ValueError):
        return 10


# --------------------------------------------------------------------------------------------- vinculación
def create_pairing(user, actor):
    raw = secrets.token_urlsafe(24)
    pairing = MobilePairing(token_hash=_hash(raw), user_id=user.id, created_by_id=actor.id if actor else None,
                            expires_at=datetime.utcnow() + timedelta(minutes=pair_minutes()))
    db.session.add(pairing)
    db.session.commit()
    return pairing, raw


def server_base():
    """Dirección con la que el celular llega a SAMI: la de la red (https) si está activa; si no, la actual."""
    from flask import request
    try:
        from app.services import netinfo
        urls = netinfo.share_urls()
        if urls:
            return urls[0][0].rstrip('/')
    except Exception:   # noqa: BLE001
        pass
    return request.host_url.rstrip('/')


def pair_url(raw):
    return f'{server_base()}/movil/vincular/{raw}'


def consume_pairing(raw, user_agent=''):
    """Liga el celular. Devuelve (dispositivo, llave). El QR queda usado aunque dos celulares lo lean a la vez:
    la marca de «usado» se pone con una sola sentencia condicionada, así sólo uno gana."""
    pairing = MobilePairing.query.filter_by(token_hash=_hash(raw)).first() if raw else None
    if pairing is None:
        raise PairingError('Este código QR no es válido. Pide uno nuevo a tu supervisor.')
    if pairing.used_at:
        raise PairingError('Este código QR ya se usó. Cada QR sirve una sola vez: pide uno nuevo a tu supervisor.')
    if pairing.expires_at < datetime.utcnow():
        raise PairingError('Este código QR venció. Pide uno nuevo a tu supervisor.')
    if pairing.user is None or not pairing.user.is_active:
        raise PairingError('El usuario de este QR está inactivo.')
    now = datetime.utcnow()
    won = (MobilePairing.query.filter(MobilePairing.id == pairing.id, MobilePairing.used_at.is_(None))
           .update({MobilePairing.used_at: now}, synchronize_session=False))
    if not won:
        db.session.rollback()
        raise PairingError('Este código QR ya se usó. Cada QR sirve una sola vez: pide uno nuevo a tu supervisor.')
    key = secrets.token_urlsafe(32)
    device = MobileDevice(user_id=pairing.user_id, key_hash=_hash(key), name=_device_name(user_agent),
                          user_agent=(user_agent or '')[:300], last_seen_at=now)
    db.session.add(device)
    db.session.flush()
    pairing.device_id = device.id
    db.session.commit()
    _audit('Celular vinculado', f'{pairing.user.username} · {device.name}', pairing.user)
    return device, key


def _device_name(user_agent):
    ua = user_agent or ''
    import re
    m = re.search(r'Android [\d.]+; ([^;)]+?)(?: Build|\))', ua)
    if m:
        return m.group(1).strip()[:120]
    if 'iPhone' in ua:
        return 'iPhone'
    return 'Celular'


def device_from_key(raw):
    if not raw:
        return None
    device = MobileDevice.query.filter_by(key_hash=_hash(raw)).first()
    if device is None or not device.active or device.user is None or not device.user.is_active:
        return None
    return device


def revoke(device, actor):
    device.revoked_at = datetime.utcnow()
    device.revoked_by_id = actor.id if actor else None
    db.session.commit()
    _audit('Celular desvinculado', f'{device.user.username if device.user else ""} · {device.name}', actor)


def _audit(action, details, user):
    try:
        from app.core.access import audit
        audit('security', action, details, user=user)
    except Exception:   # noqa: BLE001
        pass


# --------------------------------------------------------------------------------------------- datos sin red
def _ppe(equipment=None, user=None, group=None, activities=None):
    try:
        from app.models.ppe import required_for
        seen = {}
        for item in required_for(equipment=equipment, group=group, user=user):
            seen[item.id] = item
        for act in activities or []:
            for item in required_for(activity=act):
                seen[item.id] = item
        return [{'id': p.id, 'name': p.name} for p in seen.values()]
    except Exception:   # noqa: BLE001
        return []


def _order_payload(order, user):
    from app.core import status_catalog as sc
    eq = order.equipment
    try:
        from app.blueprints.safety import services as safety
        loto = bool(safety.procedures_for_work_order(order))
    except Exception:   # noqa: BLE001
        loto = False
    return {
        'id': order.id, 'number': order.number, 'status': order.status,
        'status_label': sc.info('work_order', order.status)[0],
        'type': order.work_type, 'priority': order.priority_level or '',
        'equipment': f'{eq.code} · {eq.name}' if eq else (order.temporary_location or ''),
        'equipment_id': order.equipment_id,
        'problem': order.problem_description or '',
        'created_at': order.created_at.isoformat() if order.created_at else None,
        'can_start': order.can_start(user), 'can_complete': order.can_complete(user),
        'loto': loto,
        'ppe': _ppe(equipment=eq, user=user),
        'work_performed': order.work_performed or '', 'root_cause': order.root_cause or '',
    }


def _preventive_payload(schedule, user):
    from app.services import schedule_service, units as units_svc
    group, eq = schedule.group, schedule.equipment
    activities = [a for a in group.activities if a.is_active]
    days, _color, label = schedule_service.status_for(schedule)
    try:
        from app.blueprints.safety import services as safety
        loto = bool(safety.procedures_for_group(group, activities, eq))
    except Exception:   # noqa: BLE001
        loto = False
    acts = []
    for a in activities:
        unit = a.measure_unit
        acts.append({
            'id': a.id, 'name': a.name, 'instructions': a.instructions or a.description or '',
            'unit': unit.code if unit else '', 'min': a.measure_min, 'max': a.measure_max,
            'points': [{'id': p.id, 'label': p.label} for p in (a.measure_points or [])] if unit else [],
            'photo': bool(units_svc.photo_required(a)),
            'parts': [{'id': l.spare_part_id, 'qty': float(l.quantity_required or 0),
                       'name': f'{l.spare_part.code} {l.spare_part.name}' if l.spare_part else ''}
                      for l in a.spare_parts_links],
        })
    return {
        'key': f'{group.id}-{eq.id}', 'group_id': group.id, 'equipment_id': eq.id,
        'group': group.name, 'frequency': group.frequency_suggested,
        'equipment': f'{eq.code} · {eq.name}', 'due': schedule.next_due_date.date().isoformat(),
        'days': days, 'state': label, 'loto': loto, 'activities': acts,
        'ppe': _ppe(equipment=eq, user=user, group=group, activities=activities),
        'minutes': group.estimated_minutes,
    }


def my_work(user, horizon_days=7):
    from app.models.equipment import Equipment
    from app.models.work_order import WorkOrder
    from app.services import schedule_service
    orders = (WorkOrder.query.filter(WorkOrder.assigned_to_id == user.id,
                                     WorkOrder.status.in_(('open', 'assigned', 'in_progress')))
              .order_by(WorkOrder.created_at.desc()).limit(80).all())
    limit = datetime.utcnow().date() + timedelta(days=horizon_days)
    preventives = []
    for s in schedule_service.visible_schedules(user):
        if s.next_due_date.date() > limit:
            continue
        if s.group.assigned_to_id not in (None, user.id) and user.role not in ('admin', 'supervisor'):
            continue
        try:
            preventives.append(_preventive_payload(s, user))
        except Exception:   # noqa: BLE001 - un plan incompleto no impide trabajar con el resto
            continue
        if len(preventives) >= 60:
            break
    equipment = [{'id': e.id, 'label': f'{e.code} · {e.name}'}
                 for e in Equipment.query.order_by(Equipment.code).limit(3000).all()]
    from app.core.settings_schema import cfg
    from app.blueprints.qr.services import qr_required
    return {
        'user': {'id': user.id, 'name': user.full_name or user.username, 'username': user.username},
        'server_time': datetime.utcnow().isoformat(),
        'orders': [_order_payload(o, user) for o in orders],
        'preventives': preventives,
        'equipment': equipment,
        'rules': {'incident_photo': bool(cfg('incidents.require_photo')), 'qr_required': qr_required()},
    }


# --------------------------------------------------------------------------------------------- sincronización
def _done_record(op_id):
    from app.core.models import SyncOperation
    return SyncOperation.query.filter_by(op_id=op_id).first()


def _remember(op_id, kind, table, target_id, user):
    from app.core.models import SyncOperation
    db.session.add(SyncOperation(op_id=op_id, kind=f'movil_{kind}'[:30], target_table=table, target_id=target_id,
                                 username=user.username))
    db.session.commit()


def _when(value):
    """Hora en que el técnico lo hizo en el celular (sin red), acotada: nunca en el futuro ni de hace más de 14 días."""
    try:
        when = datetime.fromisoformat(str(value).replace('Z', '+00:00'))
        if when.tzinfo is not None:            # el celular manda UTC con zona: se guarda en UTC sin zona
            when = (when - when.utcoffset()).replace(tzinfo=None)
    except (TypeError, ValueError):
        return None
    now = datetime.utcnow()
    if when > now or when < now - timedelta(days=14):
        return None
    return when


def _replay(user, path, form, files, presence_equipment_id=None):
    """Envía el formulario a la pantalla real de SAMI en nombre del técnico. Devuelve (respuesta, avisos)."""
    from flask import current_app
    client = current_app.test_client()
    now = datetime.utcnow()
    with client.session_transaction() as sess:
        sess['_user_id'] = str(user.id)
        sess['_fresh'] = True
        sess['_sami_last_seen'] = now.timestamp()
        if presence_equipment_id:
            from app.blueprints.qr.services import SESSION_KEY
            sess[SESSION_KEY] = {str(presence_equipment_id): now.isoformat()}
    data = {}
    for key, value in form.items():
        data[key] = value
    for field, (name, content, mime) in files:
        data.setdefault(field, [])
        if not isinstance(data[field], list):
            data[field] = [data[field]]
        data[field].append((io.BytesIO(content), name, mime))
    db.session.commit()       # nada abierto en esta sesión mientras la pantalla escribe en la base
    # Contexto de aplicación propio: si no, la petición interna hereda `g` de la del celular (usuario anónimo).
    with current_app.app_context():
        resp = client.post(path, data=data, content_type='multipart/form-data')
        with client.session_transaction() as sess:
            flashes = list(sess.get('_flashes', []))
    db.session.expire_all()
    return resp, flashes


def _problem(flashes, default):
    bad = [msg for cat, msg in flashes if cat in ('danger', 'warning', 'error')]
    return bad[0] if bad else default


def _adjust(fn):
    """Ajusta fechas a la hora real del celular SIN poner en riesgo lo ya registrado: si alguna validación de fechas
    no lo permite, se deja la hora de sincronización (el registro ya existe y la operación queda recordada)."""
    try:
        fn()
        db.session.commit()
    except Exception:   # noqa: BLE001
        db.session.rollback()


def _apply_wo_start(op, files, user):
    from flask import url_for
    from app.models.work_order import WorkOrder
    order = db.session.get(WorkOrder, int(op['data']['order_id']))
    if order is None:
        raise Conflict('La orden ya no existe.')
    if order.status == 'in_progress' and order.assigned_to_id == user.id:
        return order, 'La orden ya estaba iniciada.'
    if not order.can_start(user):
        raise Conflict(f'La orden {order.number} ya no se puede iniciar (está {order.status} o ya no es tuya).')
    resp, flashes = _replay(user, url_for('work_orders.start_order', id=order.id), {}, [])
    order = db.session.get(WorkOrder, order.id)
    if order.status != 'in_progress':
        raise Conflict(_problem(flashes, 'No se pudo iniciar la orden.'))
    when = _when(op.get('done_at'))
    if when and order.created_at and when >= order.created_at:
        _adjust(lambda: setattr(order, 'start_date', when))
    return order, f'Orden {order.number} iniciada.'


def _apply_wo_complete(op, files, user):
    from flask import url_for
    from app.models.work_order import WorkOrder
    d = op['data']
    order = db.session.get(WorkOrder, int(d['order_id']))
    if order is None:
        raise Conflict('La orden ya no existe.')
    if order.status in ('completed', 'closed') and order.closed_by_id == user.id:
        return order, 'La orden ya estaba terminada.'
    if not order.can_complete(user):
        raise Conflict(f'La orden {order.number} ya no se puede terminar (está {order.status} o ya no es tuya).')
    form = {k: str(d.get(k) or '') for k in ('resolution', 'downtime_hours', 'labor_hours', 'failure_type',
                                              'root_cause', 'work_performed', 'parts_used', 'release_notes')}
    form['consumptions'] = '[]'
    for pid in d.get('ppe_ok') or []:
        form[f'ppe_ok_{int(pid)}'] = '1'
    resp, flashes = _replay(user, url_for('work_orders.complete_order', id=order.id), form, files)
    order = db.session.get(WorkOrder, order.id)
    if order.status != 'completed':
        raise Conflict(_problem(flashes, 'No se pudo terminar la orden.'))
    when = _when(op.get('done_at'))
    if when and (not order.start_date or when >= order.start_date):
        _adjust(lambda: setattr(order, 'completion_date', when))
    order = db.session.get(WorkOrder, order.id)
    _attach(order, files, user, skip_fields=('release_',))
    return order, f'Orden {order.number} terminada.'


def _attach(order, files, user, skip_fields=()):
    """Las fotos del celular quedan como evidencia de la orden."""
    from werkzeug.datastructures import FileStorage
    from app.blueprints.attachments import ALLOWED_EXTENSIONS
    from app.models.attachment import Attachment
    from app.services.common import save_upload
    saved = 0
    for field, (name, content, mime) in files:
        if not field.startswith('evidence') or any(field.startswith(s) for s in skip_fields):
            continue
        storage = FileStorage(stream=io.BytesIO(content), filename=name, content_type=mime)
        try:
            info = save_upload(storage, f'ot_{order.id}', allowed=ALLOWED_EXTENSIONS)
        except Exception:   # noqa: BLE001
            continue
        db.session.add(Attachment(work_order_id=order.id, filename=info['stored_name'], original_filename=name[:200],
                                  file_path=info['relative_path'], file_size=info['size'],
                                  file_type=(info['mime'] or '')[:50], description='Foto desde la app del técnico',
                                  uploaded_by_id=user.id))
        saved += 1
    if saved:
        db.session.commit()
    return saved


def _apply_preventive(op, files, user):
    from flask import url_for
    from app.models.equipment import Equipment
    from app.models.preventive_execution_log import PreventiveExecutionLog
    from app.models.work_order import WorkOrder
    from app.models.frequency_group import FrequencyGroup
    d = op['data']
    group = db.session.get(FrequencyGroup, int(d['group_id']))
    equipment = db.session.get(Equipment, int(d['equipment_id']))
    if group is None or equipment is None or equipment not in group.equipments:
        raise Conflict('El plan o el equipo ya no existen o se separaron.')
    presence = None
    if d.get('qr'):
        from app.blueprints.qr.models import EquipmentQRToken
        raw = str(d['qr']).rsplit('/q/', 1)[-1].split('?')[0].strip('/')
        token = EquipmentQRToken.query.filter_by(token=raw).first()
        if token and token.is_active and token.equipment_id == equipment.id:
            presence = equipment.id
    form = {'general_notes': d.get('notes') or '', 'total_duration': str(int(d.get('total_seconds') or 0)),
            'release_notes': d.get('release_notes') or ''}
    completed = [str(int(a)) for a in d.get('completed') or []]
    form['completed_activities'] = completed
    for act_id, value in (d.get('measurements') or {}).items():
        form[f'measurement_{int(act_id)}'] = str(value)
    for act_id, unit in (d.get('units') or {}).items():
        form[f'unit_{int(act_id)}'] = str(unit)
    for key, value in (d.get('points') or {}).items():          # "act_point": valor
        act_id, point_id = str(key).split('_', 1)
        form[f'point_{int(act_id)}_{int(point_id)}'] = str(value)
    for act_id, secs in (d.get('durations') or {}).items():
        form[f'duration_{int(act_id)}'] = str(int(secs or 0))
    for pid in d.get('ppe_ok') or []:
        form[f'ppe_ok_{int(pid)}'] = '1'
    for part_id, qty in (d.get('consumed') or {}).items():
        form[f'consumed_qty_{int(part_id)}'] = str(qty)
    tools = [str(int(t)) for t in d.get('tools_ok') or []]
    if tools:
        form['required_tool_ids'] = tools
        for t in tools:
            form[f'tool_ok_{t}'] = '1'
    before = db.session.query(db.func.max(PreventiveExecutionLog.id)).scalar() or 0
    replay_started = datetime.utcnow() - timedelta(seconds=2)
    resp, flashes = _replay(user, url_for('preventive.execute_group_for_equipment', group_id=group.id,
                                          equipment_id=equipment.id), form, files, presence_equipment_id=presence)
    log = (PreventiveExecutionLog.query.filter(PreventiveExecutionLog.id > before,
                                               PreventiveExecutionLog.group_id == group.id,
                                               PreventiveExecutionLog.equipment_id == equipment.id,
                                               PreventiveExecutionLog.executed_by_id == user.id)
           .order_by(PreventiveExecutionLog.id.desc()).first())
    if log is None:
        location = resp.headers.get('Location', '')
        if '/qr/' in location or '/q/' in location:
            raise Conflict(f'El equipo {equipment.code} exige escanear su QR en sitio: ábrelo en el celular y escanéalo.')
        if '/safety/' in location or 'lockout' in location:
            raise Conflict(f'{group.name} / {equipment.code} requiere bloqueo LOTO con evidencia antes de ejecutarse.')
        raise Conflict(_problem(flashes, 'No se pudo registrar el preventivo.'))
    order = db.session.get(WorkOrder, log.work_order_id) if log.work_order_id else None
    when = _when(op.get('done_at'))
    if when and order is not None:
        start = when - timedelta(seconds=int(d.get('total_seconds') or 0))

        def _dates():
            created_now = order.created_at is None or order.created_at >= replay_started
            if created_now:          # la OT la generó esta misma ejecución: nace cuando empezó el trabajo en sitio
                order.created_at = start
            begin = start if created_now or start >= order.created_at else order.created_at
            end = max(when, begin)
            order.start_date = begin
            order.completion_date = end
            if order.closed_at is not None:
                order.closed_at = end
            log.executed_at = end
        _adjust(_dates)
        order = db.session.get(WorkOrder, order.id)
        log = db.session.get(PreventiveExecutionLog, log.id)
    if order is not None:
        _attach(order, files, user)
    return order, f'Preventivo {group.name} en {equipment.code} registrado' + (f' (OT {order.number}).' if order else '.')


def _apply_incident(op, files, user):
    from werkzeug.datastructures import FileStorage
    from app.blueprints.incidents import services
    d = dict(op['data'])
    storages = [FileStorage(stream=io.BytesIO(c), filename=n, content_type=m) for f, (n, c, m) in files]
    try:
        incident = services.create_incident(d, storages, user, op_id=op['id'])
    except services.IncidentError as exc:
        raise Conflict(str(exc))
    return incident, f'Aviso {incident.number} registrado.'


APPLY = {'wo_start': _apply_wo_start, 'wo_complete': _apply_wo_complete, 'preventive': _apply_preventive,
         'incident': _apply_incident}


def apply_op(op, files, user, device=None):
    """Aplica una operación del celular. Devuelve {'id', 'status': ok|duplicate|conflict|error, 'message', 'ref'}."""
    op_id = str(op.get('id') or '')[:40]
    kind = op.get('kind')
    result = {'id': op_id, 'kind': kind}
    if not op_id or kind not in APPLY:
        return dict(result, status='error', message='Operación desconocida.')
    done = _done_record(op_id)
    if done is not None:
        return dict(result, status='duplicate', message='Ya se había registrado.', ref=done.target_id)
    try:
        record, message = APPLY[kind](op, files, user)
        if kind != 'incident':   # el aviso guarda su identificador en la misma transacción
            table = getattr(record, '__tablename__', 'work_orders') if record is not None else 'work_orders'
            _remember(op_id, kind, table, getattr(record, 'id', 0) or 0, user)
        if device is not None:
            device.synced_ops = (device.synced_ops or 0) + 1
            device.last_sync_at = datetime.utcnow()
            db.session.commit()
        ref = getattr(record, 'number', None) or getattr(record, 'id', None)
        return dict(result, status='ok', message=message, ref=ref)
    except Conflict as exc:
        db.session.rollback()
        return dict(result, status='conflict', message=str(exc))
    except Exception as exc:   # noqa: BLE001 - se reintenta en la siguiente sincronización
        db.session.rollback()
        from flask import current_app
        current_app.logger.exception('App del técnico: falló la operación %s (%s)', op.get('id'), op.get('kind'))
        return dict(result, status='error', message=f'Error al registrar: {exc.__class__.__name__}. Se reintentará.')
