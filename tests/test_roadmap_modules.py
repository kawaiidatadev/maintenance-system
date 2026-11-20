"""Pruebas de las 7 épicas del roadmap 2026, LDAP y barrido de pantallas."""
import io
from datetime import datetime, timedelta

from conftest import login, png


def _schedule(app, group_id, equipment_id):
    from app.models.preventive_schedule import PreventiveSchedule
    return PreventiveSchedule.query.filter_by(group_id=group_id, equipment_id=equipment_id).first()


# ---------------------------------------------------------------------------
# Barrido: ninguna pantalla GET sin parámetros responde 500
# ---------------------------------------------------------------------------
def test_all_simple_pages_render(app, admin_client):
    skip = {'/auth/logout', '/preventive/schedule/fix-all', '/consumables/import/template.xlsx',
            '/qr/scan'}  # qr/scan se prueba aparte
    from flask import got_request_exception
    failures, errors = [], {}

    def capture(sender, exception, **extra):
        from flask import request
        errors[request.path] = repr(exception)[:300]

    app.config['PROPAGATE_EXCEPTIONS'] = False
    got_request_exception.connect(capture, app)
    try:
        for rule in app.url_map.iter_rules():
            if 'GET' not in rule.methods or rule.arguments or rule.rule.startswith('/static') or rule.rule in skip:
                continue
            resp = admin_client.get(rule.rule)
            if resp.status_code >= 500:
                failures.append((rule.rule, resp.status_code, errors.get(rule.rule, '')))
    finally:
        got_request_exception.disconnect(capture, app)
        app.config['PROPAGATE_EXCEPTIONS'] = None
    assert not failures, '\n'.join(map(str, failures))


# ---------------------------------------------------------------------------
# Épica 1: programa por equipo + reprogramación individual/masiva
# ---------------------------------------------------------------------------
def test_execution_only_reschedules_that_equipment(app, admin_client, plant):
    before_b = _schedule(app, plant['group'], plant['b']).next_due_date
    resp = admin_client.post(f"/preventive/execute-group/{plant['group']}/{plant['a']}", data={
        'completed_activities': [str(plant['activity'])], f"consumed_qty_{plant['grease']}": '12',
        'general_notes': 'ok', 'total_duration': '600'})
    assert resp.status_code == 302, resp.data[:400]
    a = _schedule(app, plant['group'], plant['a'])
    b = _schedule(app, plant['group'], plant['b'])
    assert a.last_execution_date is not None
    assert a.next_due_date.date() > datetime.utcnow().date() + timedelta(days=25)
    assert b.next_due_date == before_b and b.last_execution_date is None
    # Consumo de 12 tomado de dos almacenes (10 + 5) y detalle por actividad
    from app.blueprints.spare_parts.models import InventoryStock
    from app.blueprints.consumables.models import ConsumptionRecord
    total = sum(float(s.current_stock) for s in InventoryStock.query.filter_by(spare_part_id=plant['grease']))
    assert total == 3
    rec = ConsumptionRecord.query.one()
    assert float(rec.quantity) == 12 and rec.activity_id == plant['activity']


def test_bulk_and_individual_reschedule(app, admin_client, plant):
    a0 = _schedule(app, plant['group'], plant['a']).next_due_date
    resp = admin_client.post(f"/preventive/groups/{plant['group']}/reschedule", data={
        'mode': 'bulk_shift', 'shift_days': '7', 'reason': 'Paro de línea',
        'equipment_ids': [str(plant['a']), str(plant['b'])]})
    assert resp.status_code == 302
    a = _schedule(app, plant['group'], plant['a'])
    assert (a.next_due_date - a0).days == 7 and a.is_postponed
    assert a.history.count() == 1
    target = (datetime.utcnow() + timedelta(days=40)).strftime('%Y-%m-%d')
    b = _schedule(app, plant['group'], plant['b'])
    admin_client.post(f"/preventive/groups/{plant['group']}/reschedule", data={
        'mode': 'individual', f'date_{b.id}': target, 'reason': 'Ajuste'})
    assert _schedule(app, plant['group'], plant['b']).next_due_date.strftime('%Y-%m-%d') == target
    assert admin_client.get(f"/preventive/groups/{plant['group']}/reschedule").status_code == 200


def test_legacy_group_schedule_is_distributed(app, plant):
    from app import db
    from app.models.equipment import Equipment
    from app.models.frequency_group import FrequencyGroup
    from app.models.preventive_schedule import PreventiveSchedule
    from app.services import schedule_service
    eq = Equipment(code='PR-03', name='Prensa 3')
    db.session.add(eq)
    group = FrequencyGroup(name='Grupo viejo', freq_type='weeks', freq_value=2, responsible_role='specialized')
    group.equipments = [eq]
    db.session.add(group)
    db.session.flush()
    due = datetime(2026, 12, 1)
    db.session.add(PreventiveSchedule(group_id=group.id, equipment_id=None, next_due_date=due))
    db.session.commit()
    schedule_service.sync_group_schedules(group)
    own = PreventiveSchedule.query.filter_by(group_id=group.id, equipment_id=eq.id).one()
    assert own.next_due_date == due
    legacy = PreventiveSchedule.query.filter_by(group_id=group.id, equipment_id=None).one()
    assert legacy.status == 'legacy'


# ---------------------------------------------------------------------------
# Épica 2: consumibles (importación Excel + reporte)
# ---------------------------------------------------------------------------
def test_consumables_import_and_report(app, admin_client):
    from app.blueprints.consumables.services import import_template
    buf = io.BytesIO()
    import_template().save(buf)
    buf.seek(0)
    resp = admin_client.post('/consumables/import', data={'file': (buf, 'items.xlsx')},
                             content_type='multipart/form-data')
    assert resp.status_code == 302
    from app.blueprints.spare_parts.models import InventoryStock, SparePart
    part = SparePart.query.filter_by(code='CON-0001').one()
    assert part.item_type == 'consumable'
    assert float(InventoryStock.query.filter_by(spare_part_id=part.id).one().current_stock) == 24
    assert SparePart.query.filter_by(code='REF-0101').one().item_type == 'spare'
    assert admin_client.get('/consumables/report?group_by=part').status_code == 200
    xlsx = admin_client.get('/consumables/report?export=xlsx')
    assert xlsx.status_code == 200 and xlsx.data[:2] == b'PK'


# ---------------------------------------------------------------------------
# Épica 3: QR como llave de ejecución
# ---------------------------------------------------------------------------
def test_qr_gate(app, admin_client, plant):
    from app.models.setting import Setting
    from app.models.equipment import Equipment
    from app.blueprints.qr.services import get_token
    Setting.set('qr_required_for_execution', 'true')
    url = f"/preventive/execute-group/{plant['group']}/{plant['a']}"
    resp = admin_client.get(url)
    assert resp.status_code == 302 and '/qr/scan' in resp.headers['Location']
    token = get_token(Equipment.query.get(plant['a']))
    bad = admin_client.post('/qr/verify', json={'code': 'falso'})
    assert bad.status_code == 400
    wrong = admin_client.post('/qr/verify', json={'code': token.token, 'equipment_id': plant['b']})
    assert wrong.status_code == 400
    ok = admin_client.post('/qr/verify', json={'code': f'http://x/q/{token.token}', 'equipment_id': plant['a'],
                                               'next': url})
    assert ok.json['ok'] and ok.json['redirect'] == url
    assert admin_client.get(url).status_code == 200
    assert admin_client.get(f"/q/{token.token}").status_code == 302
    pdf = admin_client.post('/qr/labels', data={'equipment_ids': [str(plant['a'])]})
    assert pdf.status_code == 200 and pdf.data[:4] == b'%PDF'
    assert admin_client.get(f"/qr/hub/{plant['a']}").status_code == 200
    assert admin_client.get('/qr/scan').status_code == 200


# ---------------------------------------------------------------------------
# Épica 4: archivo documental + plan automático
# ---------------------------------------------------------------------------
def test_documents_versions_and_plan(app, admin_client, plant):
    resp = admin_client.post('/documents/new', data={
        'title': 'Manual prensa', 'section': 'manuals', 'equipment_ids': [str(plant['a'])],
        'file': (io.BytesIO(b'%PDF-1.4 v1'), 'manual.pdf')}, content_type='multipart/form-data')
    assert resp.status_code == 302
    from app.blueprints.documents.models import Document
    doc = Document.query.filter_by(title='Manual prensa').one()
    same = admin_client.post(f'/documents/{doc.id}/version', data={'file': (io.BytesIO(b'%PDF-1.4 v1'), 'm.pdf')},
                             content_type='multipart/form-data', follow_redirects=True)
    assert 'idéntico' in same.get_data(as_text=True)
    admin_client.post(f'/documents/{doc.id}/version', data={'file': (io.BytesIO(b'%PDF-1.4 v2'), 'm.pdf')},
                      content_type='multipart/form-data')
    assert doc.current.version == 2
    assert 'Manual prensa' in admin_client.get('/documents/?q=prensa').get_data(as_text=True)
    resp = admin_client.post(f"/documents/plans/generate/{plant['a']}")
    assert resp.status_code == 302
    plan = Document.query.filter_by(code='PLAN-PR-01').one()
    dl = admin_client.get(f'/documents/version/{plan.current.id}/download')
    assert dl.status_code == 200 and dl.data[:4] == b'%PDF'


# ---------------------------------------------------------------------------
# Épica 5: seguridad LOTO con evidencia antes/después
# ---------------------------------------------------------------------------
def test_loto_required_before_and_after(app, admin_client, plant):
    from app import db
    from app.blueprints.safety.models import SafetyLockout, SafetyProcedure, SafetyProcedureLink
    proc = SafetyProcedure.query.first()
    db.session.add(SafetyProcedureLink(procedure_id=proc.id, group_id=plant['group']))
    db.session.commit()
    url = f"/preventive/execute-group/{plant['group']}/{plant['a']}"
    resp = admin_client.get(url)
    assert resp.status_code == 302 and '/safety/lockout/preventive/' in resp.headers['Location']
    key = f"{plant['group']}:{plant['a']}"
    steps = {f'step_{proc.id}_{i}': '1' for i in range(len(proc.step_list))}
    incomplete = admin_client.post(f'/safety/lockout/preventive/{key}', data={'photos_before': png()},
                                   content_type='multipart/form-data')
    assert incomplete.status_code == 200 and SafetyLockout.query.count() == 0
    admin_client.post(f'/safety/lockout/preventive/{key}?next={url}', data={**steps, 'photos_before': png()},
                      content_type='multipart/form-data')
    assert SafetyLockout.query.filter_by(status='applied').count() == 1
    assert admin_client.get(url).status_code == 200
    no_photo = admin_client.post(url, data={'completed_activities': [str(plant['activity'])]})
    assert no_photo.status_code == 302 and SafetyLockout.query.one().status == 'applied'
    done = admin_client.post(url, data={'completed_activities': [str(plant['activity'])], 'release_photos': png()},
                             content_type='multipart/form-data')
    assert done.status_code == 302
    lock = SafetyLockout.query.one()
    assert lock.status == 'released' and lock.work_order_id
    assert {e.phase for e in lock.evidences} == {'before', 'after'}


# ---------------------------------------------------------------------------
# Épica 6: herramientas
# ---------------------------------------------------------------------------
def test_tools_catalog_link_and_usage(app, admin_client, plant):
    resp = admin_client.post('/tools/new', data={'code': 'HER-0001', 'name': 'Pistola de grasa', 'quantity': '2',
                                                 'status': 'available', 'category': 'Manual', 'photo': png()},
                             content_type='multipart/form-data')
    assert resp.status_code == 302
    from app.blueprints.tools.models import Tool, ToolUsage
    tool = Tool.query.one()
    assert tool.photo_path
    admin_client.post(f"/tools/activity/{plant['activity']}", data={'tool_id': tool.id, 'quantity': '1'})
    page = admin_client.get(f"/preventive/execute-group/{plant['group']}/{plant['a']}").get_data(as_text=True)
    assert 'Pistola de grasa' in page
    admin_client.post(f"/preventive/execute-group/{plant['group']}/{plant['a']}", data={
        'completed_activities': [str(plant['activity'])], 'required_tool_ids': [str(tool.id)],
        f'tool_ok_{tool.id}': '1'})
    assert ToolUsage.query.filter_by(usage_type='confirmed').count() == 1
    admin_client.post(f'/tools/{tool.id}/checkout', data={'quantity': '2'})
    assert Tool.query.one().available_quantity == 0 and Tool.query.one().status == 'in_use'
    loan = ToolUsage.query.filter_by(usage_type='checkout').one()
    admin_client.post(f'/tools/usage/{loan.id}/checkin', data={'condition': 'OK'})
    assert Tool.query.one().status == 'available'


# ---------------------------------------------------------------------------
# Épica 7: incidencias ↔ OT
# ---------------------------------------------------------------------------
def test_incident_flow(app, client, plant):
    login(client, 'tecnico1', 'Tec123!')
    resp = client.post('/incidents/new', data={'title': 'Fuga de aire', 'equipment_id': plant['a'],
                                               'priority': 'medium', 'safety_risk': '1', 'photos': png()},
                       content_type='multipart/form-data')
    assert resp.status_code == 302
    from app.blueprints.incidents.models import Incident
    inc = Incident.query.one()
    assert inc.priority == 'high' and inc.number.startswith('INC-') and len(inc.attachments) == 1
    assert client.post(f'/incidents/{inc.id}/convert').status_code == 403  # técnico no convierte
    client.get('/auth/logout')
    login(client)
    resp = client.post(f'/incidents/{inc.id}/convert', data={'notes': 'Revisar'})
    assert resp.status_code == 302
    inc = Incident.query.one()
    order = inc.work_order
    assert inc.status == 'converted' and order.work_type == 'corrective' and order.equipment_id == plant['a']
    assert client.get(f'/work-orders/{order.id}').status_code == 200
    client.post(f'/incidents/from-work-order/{order.id}', data={'notes': 'No procede aún'})
    inc = Incident.query.one()
    assert inc.status == 'review' and inc.work_order_id is None
    from app.models.work_order import WorkOrder
    assert WorkOrder.query.get(order.id).status == 'cancelled'
    assert [h.action for h in inc.history][:2] == ['reverted', 'converted']
    bad = client.post(f'/incidents/{inc.id}/status', data={'status': 'closed'}, follow_redirects=True)
    assert 'resolución' in bad.get_data(as_text=True)


# ---------------------------------------------------------------------------
# Roadmap: siembra y borrado lógico
# ---------------------------------------------------------------------------
def test_roadmap_seed_and_soft_delete(app, admin_client):
    from app.roadmap.models import RoadmapTask
    assert RoadmapTask.query.count() == 28
    assert RoadmapTask.query.filter_by(parent_id=None).count() == 7
    page = admin_client.get('/roadmap/').get_data(as_text=True)
    assert 'Sistema de incidencias' in page
    child = RoadmapTask.query.filter(RoadmapTask.parent_id.isnot(None)).first()
    assert admin_client.post(f'/roadmap/delete/{child.id}').status_code == 302
    assert RoadmapTask.query.get(child.id).status == 'Eliminado'


# ---------------------------------------------------------------------------
# LDAP / Active Directory
# ---------------------------------------------------------------------------
def test_ldap_login_provisions_user(app, client, monkeypatch):
    from app.services import ldap_auth
    monkeypatch.setenv('LDAP_ENABLED', 'true')
    monkeypatch.setenv('LDAP_SERVER', 'ldap://dc.test')
    monkeypatch.setenv('LDAP_UPN_SUFFIX', 'idear.local')
    monkeypatch.setenv('LDAP_ROLE_GROUPS', 'supervisor:SAMI-Supervisores')

    def fake_auth(raw, password, settings=None):
        settings = settings or ldap_auth.LdapSettings.load()
        user = ldap_auth.normalize_username(raw)
        if user == 'jperez' and password == 'RedPass1':
            groups = ['CN=SAMI-Supervisores,OU=Grupos,DC=Idear,DC=local']
            return ldap_auth.LdapResult('ok', username=user, full_name='Juan Pérez', email='jperez@idear.com',
                                        department='Mantenimiento', groups=groups,
                                        role=ldap_auth._role_for(groups, settings))
        return ldap_auth.LdapResult('invalid', username=user)

    monkeypatch.setattr(ldap_auth, 'authenticate', fake_auth)
    resp = login(client, 'IDEAR\\JPerez', 'RedPass1')
    assert resp.status_code == 302
    from app.models.user import User
    user = User.query.filter_by(username='jperez').one()
    assert user.role == 'supervisor' and user.full_name == 'Juan Pérez'
    assert user.password_hash.startswith('ldap$')
    client.get('/auth/logout')
    # Admin local de respaldo sigue entrando; técnico local no (LDAP_LOCAL_FALLBACK=admin)
    assert login(client, 'admin', 'Admin123!').status_code == 302
    client.get('/auth/logout')
    assert login(client, 'tecnico1', 'Tec123!').status_code == 200
    # Directorio caído → respaldo local para admin
    monkeypatch.setattr(ldap_auth, 'authenticate',
                        lambda *a, **k: ldap_auth.LdapResult('unavailable', 'sin red'))
    assert login(client, 'admin', 'Admin123!').status_code == 302


def test_login_rejects_open_redirect(app, client):
    resp = client.post('/auth/login?next=https://evil.example', data={'username': 'admin', 'password': 'Admin123!'})
    assert resp.status_code == 302 and 'evil.example' not in resp.headers['Location']
