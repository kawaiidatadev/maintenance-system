"""2.23: app del técnico para celular — QR de un solo uso, datos para trabajar sin red, sincronización que nunca
duplica (pasando por las mismas reglas de SAMI) y autoridad local para que el celular confíe en SAMI."""
import io
import json
import re
from datetime import datetime, timedelta


def _tech(username='movtec1'):
    from app import db
    from app.models.user import User
    user = User(username=username, email=f'{username}@test.local', role='tecnico', is_active=True, full_name='Técnico Uno')
    user.set_password('Clave1234')
    db.session.add(user)
    db.session.commit()
    return user


def _pair(app, admin_client, user):
    html = admin_client.post('/movil/vincular', data={'user_id': user.id}).get_data(as_text=True)
    token = re.search(r'/movil/vincular/([A-Za-z0-9_\-]+)', html).group(1)
    return html, token


def _device(app, user):
    from app.blueprints.movil import services
    with app.test_request_context('/', headers={'User-Agent': 'Mozilla/5.0 (Linux; Android 14; SM-A546E Build/UP1A) Chrome/131'}):
        from app.models.user import User
        pairing, raw = services.create_pairing(user, User.query.get(1))
        device, key = services.consume_pairing(raw, 'Mozilla/5.0 (Linux; Android 14; SM-A546E Build/UP1A) Chrome/131')
    return device, key


def _sync(client, key, kind, data, files=None, op_id=None, done_at=None):
    op = {'id': op_id or f'op-{kind}-{datetime.utcnow().timestamp()}', 'kind': kind, 'data': data,
          'done_at': done_at or datetime.utcnow().isoformat() + 'Z'}
    form = {'op': json.dumps(op)}
    for field, name, content in files or []:
        form.setdefault(field, []).append((io.BytesIO(content), name, 'image/jpeg'))
    resp = client.post('/movil/api/sync', data=form, headers={'X-SAMI-Device': key}, content_type='multipart/form-data')
    return resp.get_json(), op['id']


def _jpeg():
    from PIL import Image
    buf = io.BytesIO()
    Image.new('RGB', (40, 30), (200, 80, 40)).save(buf, format='JPEG')
    return buf.getvalue()


# ---------------------------------------------------------------- vinculación
def test_pairing_qr_works_only_once(app, admin_client):
    tech = _tech()
    html, token = _pair(app, admin_client, tech)
    assert 'Sirve una sola vez' in html and 'data:image/svg+xml;base64' in html
    phone = app.test_client()
    first = phone.get(f'/movil/vincular/{token}', headers={'User-Agent': 'Mozilla/5.0 (Linux; Android 13; Pixel 7)'})
    assert first.status_code == 200 and 'Celular vinculado' in first.get_data(as_text=True)
    assert 'deviceKey' in first.get_data(as_text=True)
    second = app.test_client().get(f'/movil/vincular/{token}')
    assert second.status_code == 410 and 'ya se usó' in second.get_data(as_text=True)
    from app.blueprints.movil.models import MobileDevice, MobilePairing
    assert MobileDevice.query.filter_by(user_id=tech.id).count() == 1
    assert MobilePairing.query.one().token_hash != token                     # sólo la huella, nunca el código


def test_expired_qr_is_rejected(app, admin_client):
    from app import db
    from app.blueprints.movil.models import MobilePairing
    tech = _tech()
    _html, token = _pair(app, admin_client, tech)
    pairing = MobilePairing.query.one()
    pairing.expires_at = datetime.utcnow() - timedelta(minutes=1)
    db.session.commit()
    resp = app.test_client().get(f'/movil/vincular/{token}')
    assert resp.status_code == 410 and 'venció' in resp.get_data(as_text=True)


def test_only_supervisors_generate_qr(app, client):
    from conftest import login
    _tech()
    login(client, 'movtec1', 'Clave1234')
    resp = client.post('/movil/vincular', data={'user_id': 1})
    assert resp.status_code == 302
    from app.blueprints.movil.models import MobilePairing
    assert MobilePairing.query.count() == 0


def test_app_shell_manifest_and_service_worker_are_public(app, client):
    assert client.get('/movil/').status_code == 200
    manifest = client.get('/movil/manifest.webmanifest')
    assert manifest.status_code == 200 and manifest.get_json()['display'] == 'standalone'
    sw = client.get('/movil/sw.js')
    assert sw.status_code == 200 and sw.headers['Service-Worker-Allowed'] == '/movil/'
    assert "addEventListener('sync'" in sw.get_data(as_text=True)
    icon = client.get('/movil/icono-192.png')
    assert icon.status_code == 200 and icon.mimetype == 'image/png'
    assert client.get('/movil/api/datos').status_code == 401                   # sin celular vinculado no hay datos


# ---------------------------------------------------------------- datos y sincronización
def _order(plant, user, status='assigned', number='OT-2026-0970'):
    from app import db
    from app.models.work_order import WorkOrder
    order = WorkOrder(number=number, equipment_id=plant['a'], problem_description='Ruido en el motor', status=status,
                      work_type='corrective', created_by_id=1, assigned_to_id=user.id,
                      created_at=datetime.utcnow() - timedelta(hours=5))
    db.session.add(order)
    db.session.commit()
    return order


def test_my_work_lists_orders_and_preventives(app, client, plant):
    from app import db
    from app.models.preventive_schedule import PreventiveSchedule
    tech = _tech()
    _order(plant, tech)
    for s in PreventiveSchedule.query.all():          # el plan mensual vence hoy: entra en el horizonte de 7 días
        s.next_due_date = datetime.utcnow().replace(hour=0, minute=0, second=0, microsecond=0)
    db.session.commit()
    _device_obj, key = _device(app, tech)
    data = client.get('/movil/api/datos', headers={'X-SAMI-Device': key}).get_json()
    assert data['ok'] and data['user']['username'] == 'movtec1'
    assert [o['number'] for o in data['orders']] == ['OT-2026-0970'] and data['orders'][0]['can_start']
    assert any(p['group'] == 'Lubricación mensual' for p in data['preventives'])
    assert any(e['label'].startswith('PR-01') for e in data['equipment'])


def test_start_and_complete_offline_order_without_duplicates(app, client, plant):
    from app import db
    from app.models.attachment import Attachment
    from app.models.work_order import WorkOrder
    tech = _tech()
    order = _order(plant, tech)
    device, key = _device(app, tech)
    started_at = (datetime.utcnow() - timedelta(hours=2)).isoformat() + 'Z'
    res, op_id = _sync(client, key, 'wo_start', {'order_id': order.id}, done_at=started_at)
    assert res['status'] == 'ok', res
    again, _ = _sync(client, key, 'wo_start', {'order_id': order.id}, op_id=op_id)
    assert again['status'] == 'duplicate'                                       # reenviar nunca duplica
    db.session.expire_all()
    order = db.session.get(WorkOrder, order.id)
    assert order.status == 'in_progress' and abs((order.start_date - datetime.utcnow()).total_seconds() - (-7200)) < 120
    res, _ = _sync(client, key, 'wo_complete', {'order_id': order.id, 'work_performed': 'Cambio de rodamiento',
                                                'root_cause': 'Desgaste', 'resolution': 'Equipo operando', 'labor_hours': '1.5',
                                                'downtime_hours': '2'}, files=[('evidence', 'foto_1.jpg', _jpeg())])
    assert res['status'] == 'ok', res
    db.session.expire_all()
    order = db.session.get(WorkOrder, order.id)
    assert order.status == 'completed' and order.work_performed == 'Cambio de rodamiento' and order.labor_hours == 1.5
    assert Attachment.query.filter_by(work_order_id=order.id).count() == 1
    from app.blueprints.movil.models import MobileDevice
    assert db.session.get(MobileDevice, device.id).synced_ops == 2


def test_conflict_when_order_changed_meanwhile(app, client, plant):
    tech = _tech()
    order = _order(plant, tech, status='closed', number='OT-2026-0971')
    _d, key = _device(app, tech)
    res, _ = _sync(client, key, 'wo_start', {'order_id': order.id})
    assert res['status'] == 'conflict' and 'ya no se puede iniciar' in res['message']


def test_offline_incident_is_created_once(app, client, plant):
    from app.blueprints.incidents.models import Incident
    from app.models.setting import Setting
    Setting.set('incidents.require_photo', 'false')
    tech = _tech()
    _d, key = _device(app, tech)
    data = {'title': 'Fuga de aceite', 'description': 'Bajo la prensa', 'priority': 'high', 'equipment_id': plant['a']}
    res, op_id = _sync(client, key, 'incident', data, files=[('files', 'f.jpg', _jpeg())])
    assert res['status'] == 'ok', res
    again, _ = _sync(client, key, 'incident', data, op_id=op_id)
    assert again['status'] == 'duplicate'
    assert Incident.query.filter_by(title='Fuga de aceite').count() == 1


def test_offline_preventive_goes_through_the_real_checklist(app, client, plant):
    from app.models.preventive_execution_log import PreventiveExecutionLog
    from app.models.work_order import WorkOrder
    tech = _tech()
    _d, key = _device(app, tech)
    done_at = (datetime.utcnow() - timedelta(hours=1)).isoformat() + 'Z'
    res, op_id = _sync(client, key, 'preventive', {'group_id': plant['group'], 'equipment_id': plant['a'],
                                                    'completed': [plant['activity']], 'notes': 'Sin novedad',
                                                    'total_seconds': 900, 'consumed': {str(plant['grease']): 2}},
                       done_at=done_at)
    assert res['status'] == 'ok', res
    log = PreventiveExecutionLog.query.filter_by(group_id=plant['group'], equipment_id=plant['a']).one()
    order = WorkOrder.query.get(log.work_order_id)
    assert order.work_type == 'preventive' and order.status == 'completed' and log.notes == 'Sin novedad'
    assert abs((log.executed_at - datetime.utcnow()).total_seconds() + 3600) < 120         # hora real del celular
    again, _ = _sync(client, key, 'preventive', {'group_id': plant['group'], 'equipment_id': plant['a'],
                                                  'completed': [plant['activity']]}, op_id=op_id)
    assert again['status'] == 'duplicate' and PreventiveExecutionLog.query.count() == 1


def test_revoked_phone_cannot_sync(app, admin_client, plant):
    from app.blueprints.movil.models import MobileDevice
    tech = _tech()
    device, key = _device(app, tech)
    admin_client.post(f'/movil/dispositivos/{device.id}/desvincular')
    resp = app.test_client().get('/movil/api/datos', headers={'X-SAMI-Device': key})
    assert resp.status_code == 401 and not MobileDevice.query.get(device.id).active


# ---------------------------------------------------------------- autoridad local (HTTPS de confianza)
def test_server_certificate_is_signed_by_local_authority(app, tmp_path, monkeypatch):
    import config
    from cryptography import x509
    from app.services import netinfo
    monkeypatch.setattr(config, 'LOCAL_DIR', str(tmp_path))
    monkeypatch.delenv('SSL_CERT', raising=False)
    monkeypatch.delenv('SSL_KEY', raising=False)
    monkeypatch.setattr(netinfo, 'local_ips', lambda: ['10.20.30.40'])
    monkeypatch.setattr(netinfo, '_restrict', lambda folder: None)
    cert_path, key_path = netinfo.certificate()
    ca_path = netinfo.ca_certificate()
    leaf = x509.load_pem_x509_certificate(open(cert_path, 'rb').read())
    ca = x509.load_pem_x509_certificate(open(ca_path, 'rb').read())
    assert leaf.issuer == ca.subject and ca.extensions.get_extension_for_class(x509.BasicConstraints).value.ca
    ips = [str(i) for i in leaf.extensions.get_extension_for_class(x509.SubjectAlternativeName).value.get_values_for_type(x509.IPAddress)]
    assert '10.20.30.40' in ips
    # cambia la IP del servidor: se renueva el certificado con la MISMA autoridad (el celular sigue confiando)
    monkeypatch.setattr(netinfo, 'local_ips', lambda: ['10.20.30.99'])
    netinfo.certificate()
    leaf2 = x509.load_pem_x509_certificate(open(cert_path, 'rb').read())
    ca2 = x509.load_pem_x509_certificate(open(ca_path, 'rb').read())
    assert ca2.serial_number == ca.serial_number and leaf2.serial_number != leaf.serial_number
    with app.test_request_context('/'):
        pass
    resp = app.test_client().get('/movil/certificado.crt')
    assert resp.status_code == 200 and resp.mimetype == 'application/x-x509-ca-cert'
