"""2.21: causa y detonante del paro de línea, aviso a mantenimiento ligado y jerarquía de puestos configurable."""
from conftest import login


def _user(username, role='tecnico', password='Clave1234'):
    from app import db
    from app.models.user import User
    user = User(username=username, email=f'{username}@test.local', role=role, is_active=True)
    user.set_password(password)
    db.session.add(user)
    db.session.commit()
    return user


def _area(name='Línea 3'):
    from app import db
    from app.models.areas import Area
    area = Area(name=name, is_active=True)
    db.session.add(area)
    db.session.commit()
    return area


def _fresh():
    from flask import g
    for key in ('_ls_roles', '_ls_function_names', '_ls_causes'):
        g.pop(key, None)


def test_default_causes_and_positions_are_seeded(app):
    from app.blueprints.line_stops.catalog import causes, function_names, positions
    keys = {c.key: c for c in causes()}
    assert keys['falla_equipo'].is_maintenance and 'equipment' in keys['falla_equipo'].kinds
    assert not keys['falta_material'].is_maintenance and keys['falta_material'].kinds == []
    assert {p.function for p in positions()} == {'line_leader', 'supervisor', 'manager', 'admin', 'viewer'}
    assert function_names()['supervisor'] == 'Supervisor'


def test_maintenance_cause_creates_linked_incident(app, admin_client, plant):
    from app import db
    from app.blueprints.incidents.models import Incident
    from app.blueprints.line_stops.models import LineStop
    area = _area()
    resp = admin_client.post('/line-stops/create', data={
        'area': area.name, 'initial_comment': 'Se trabó la prensa', 'cause_key': 'falla_equipo',
        'machine_state': 'detenida', 'trigger_type': 'equipment', 'trigger_id': str(plant['a'])})
    assert resp.status_code == 302, resp.get_data(as_text=True)[:400]
    stop = LineStop.query.one()
    assert stop.is_maintenance and stop.trigger_label.startswith('PR-01') and stop.machine_state == 'detenida'
    inc = db.session.get(Incident, stop.incident_id)
    assert inc is not None and inc.equipment_id == plant['a'] and inc.priority == 'critical'
    assert inc.affects_production and stop.number in inc.title
    html = admin_client.get(f'/line-stops/{stop.id}').get_data(as_text=True)
    assert 'Atribuible a mantenimiento' in html, html[html.find('Comentario inicial'):][:1500]
    assert inc.number in html


def test_production_cause_does_not_create_incident(app, admin_client):
    from app.blueprints.incidents.models import Incident
    from app.blueprints.line_stops.models import LineStop
    area = _area()
    admin_client.post('/line-stops/create', data={'area': area.name, 'cause_key': 'falta_material',
                                                  'trigger_type': 'equipment', 'trigger_id': '1'})
    stop = LineStop.query.one()
    assert stop.cause_key == 'falta_material' and not stop.is_maintenance and stop.trigger_type is None
    assert Incident.query.count() == 0
    html = admin_client.get('/line-stops/?origen=mantenimiento').get_data(as_text=True)
    assert stop.number not in html
    assert stop.number in admin_client.get('/line-stops/?origen=otros').get_data(as_text=True)


def test_trigger_must_match_cause(app, admin_client, plant):
    from app.blueprints.line_stops.models import LineStop
    area = _area()
    resp = admin_client.post('/line-stops/create', data={'area': area.name, 'cause_key': 'herramienta',
                                                         'trigger_type': 'equipment', 'trigger_id': str(plant['a'])},
                             follow_redirects=True)
    assert 'el detonante debe ser' in resp.get_data(as_text=True)
    assert LineStop.query.count() == 0


def test_open_work_order_as_trigger_links_without_new_incident(app, admin_client, plant):
    from app import db
    from app.blueprints.incidents.models import Incident
    from app.blueprints.line_stops.models import LineStop
    from app.models.work_order import WorkOrder
    wo = WorkOrder(number='OT-T-1', work_type='corrective', status='open', problem_description='Fuga',
                   created_by_id=1, equipment_id=plant['a'])
    db.session.add(wo)
    db.session.commit()
    area = _area()
    admin_client.post('/line-stops/create', data={'area': area.name, 'cause_key': 'falla_equipo',
                                                  'trigger_type': 'work_order', 'trigger_id': str(wo.id)})
    stop = LineStop.query.one()
    assert stop.work_order_id == wo.id and Incident.query.count() == 0


def test_converting_incident_links_order_and_downtime(app, admin_client, plant):
    from app import db
    from app.blueprints.incidents.services import convert_to_work_order
    from app.blueprints.line_stops.models import LineStop
    from app.blueprints.line_stops.services import resolve_line_stop
    from app.models.user import User
    area = _area()
    admin_client.post('/line-stops/create', data={'area': area.name, 'cause_key': 'falla_componente',
                                                  'machine_state': 'con_falla'})
    stop = LineStop.query.one()
    assert stop.incident is not None and stop.incident.priority == 'high'
    admin = db.session.get(User, 1)
    with app.test_request_context():
        order = convert_to_work_order(stop.incident, admin)
    db.session.expire_all()
    stop = db.session.get(LineStop, stop.id)
    assert stop.work_order_id == order.id
    stop.started_at = stop.started_at.replace(hour=max(stop.started_at.hour - 2, 0))
    db.session.commit()
    with app.test_request_context():
        resolve_line_stop(stop.id, admin.id, 'Se cambió el sensor')
    db.session.expire_all()
    stop = db.session.get(LineStop, stop.id)
    assert stop.downtime_hours >= 0 and stop.work_order.downtime_hours == stop.downtime_hours


def test_work_order_from_stop_converts_its_incident(app, admin_client):
    from app import db
    from app.blueprints.line_stops.models import LineStop, LineStopStatus
    area = _area()
    admin_client.post('/line-stops/create', data={'area': area.name, 'cause_key': 'servicios'})
    stop = LineStop.query.one()
    stop.status = LineStopStatus.CONFIRMED
    db.session.commit()
    admin_client.post(f'/line-stops/{stop.id}/work-order')
    db.session.expire_all()
    stop = db.session.get(LineStop, stop.id)
    assert stop.incident.status == 'converted' and stop.work_order_id == stop.incident.work_order_id


def test_trigger_search_api(app, admin_client, plant):
    from app import db
    from app.models.equipment import Equipment
    db.session.add(Equipment(code='PR-01-M', name='Motor principal', parent_id=plant['a'], asset_level='componente'))
    db.session.commit()
    rows = admin_client.get('/line-stops/api/triggers?type=component&q=motor').get_json()
    assert [r['code'] for r in rows] == ['PR-01-M'] and 'de PR-01' in rows[0]['label']
    rows = admin_client.get('/line-stops/api/triggers?type=equipment&q=PR').get_json()
    assert {r['code'] for r in rows} == {'PR-01', 'PR-02'}
    rows = admin_client.get('/line-stops/api/triggers?type=spare_part&q=grasa').get_json()
    assert rows[0]['code'] == 'CON-0001' and 'cost' not in str(rows)


def test_positions_are_configurable(app, admin_client):
    from app import db
    from app.blueprints.line_stops.catalog import LineStopPosition, function_names
    from app.blueprints.line_stops.membership import LineStopMember, ls_role
    sup = LineStopPosition.query.filter_by(key='supervisor').one()
    admin_client.post('/line-stops/config/puesto', data={'action': 'save', 'id': sup.id, 'name': 'Jefe de turno',
                                                        'function': 'supervisor', 'level': 20})
    admin_client.post('/line-stops/config/puesto', data={'action': 'add', 'name': 'Supervisor de calidad',
                                                        'function': 'supervisor', 'level': 22,
                                                        'escalate_minutes': 30})
    _fresh()
    assert function_names()['supervisor'] == 'Jefe de turno'
    second = LineStopPosition.query.filter_by(name='Supervisor de calidad').one()
    assert second.escalate_minutes == 30 and second.key == 'supervisor_de_calidad'
    u = _user('jt1')
    admin_client.post('/line-stops/members/add', data={'user_ids': [str(u.id)], 'position_id': str(second.id)})
    member = LineStopMember.query.filter_by(user_id=u.id).one()
    assert member.position_id == second.id and member.role_label == 'Supervisor de calidad'
    _fresh()
    assert ls_role(u) == 'supervisor'
    # con personas asignadas no se puede desactivar
    admin_client.post('/line-stops/config/puesto', data={'action': 'toggle', 'id': second.id})
    db.session.expire_all()
    assert db.session.get(LineStopPosition, second.id).is_active
    # cambiar la función del puesto cambia lo que pueden hacer sus personas
    admin_client.post('/line-stops/config/puesto', data={'action': 'save', 'id': second.id, 'name': 'Gerente de calidad',
                                                        'function': 'manager', 'level': 35})
    _fresh()
    db.session.expire_all()
    assert ls_role(u) == 'manager'
    html = admin_client.get('/line-stops/members').get_data(as_text=True)
    assert 'Gerente de calidad' in html and 'Jefe de turno' in html
    html = admin_client.get('/line-stops/config').get_data(as_text=True)
    assert 'Puestos (jerarquía)' in html and 'Causas del paro' in html


def test_area_responsible_with_custom_position(app, admin_client):
    from app.blueprints.line_stops.catalog import LineStopPosition
    from app.models.areas import AreaResponsible
    area = _area()
    u = _user('jefe2')
    pos = LineStopPosition.query.filter_by(key='supervisor').one()
    resp = admin_client.post('/admin/area/responsible/add', json={'area_id': area.id, 'user_id': u.id,
                                                                  'position': 'line_leader', 'position_id': pos.id})
    assert resp.get_json()['success']
    r = AreaResponsible.query.filter_by(user_id=u.id).one()
    assert r.position == 'supervisor' and r.position_id == pos.id   # manda el puesto elegido
    data = admin_client.get(f'/admin/area/{area.id}/responsibles').get_json()
    assert data['supervisors'][0]['position_name'] == 'Supervisor'
    viewer = LineStopPosition.query.filter_by(key='viewer').one()
    resp = admin_client.post('/admin/area/responsible/add', json={'area_id': area.id, 'user_id': u.id,
                                                                  'position_id': viewer.id})
    assert not resp.get_json()['success']


def test_without_confirmation_stops_start_confirmed(app, admin_client):
    from app.blueprints.line_stops.models import LineStop, LineStopStatus
    admin_client.post('/line-stops/config/opciones', data={'line_stops.auto_incident': '1'})
    area = _area()
    admin_client.post('/line-stops/create', data={'area': area.name, 'cause_key': 'calidad'})
    assert LineStop.query.one().status == LineStopStatus.CONFIRMED


def test_causes_are_configurable(app, admin_client):
    from app.blueprints.line_stops.catalog import LineStopCause
    admin_client.post('/line-stops/config/causa', data={'action': 'add', 'name': 'Falla hidráulica',
                                                       'is_maintenance': '1', 'kinds': ['equipment', 'nada']})
    c = LineStopCause.query.filter_by(name='Falla hidráulica').one()
    assert c.is_maintenance and c.kinds == ['equipment'] and c.key == 'falla_hidraulica'
    admin_client.post('/line-stops/config/causa', data={'action': 'toggle', 'id': c.id})
    _fresh()
    html = admin_client.get('/line-stops/create').get_data(as_text=True)
    assert '>Falla hidráulica</option>' not in html and '¿Por qué se paró la línea?' in html


def test_escalation_by_position(app, admin_client):
    from datetime import datetime, timedelta
    from app import db
    from app.blueprints.line_stops.catalog import LineStopPosition
    from app.blueprints.line_stops.models import LineStop, LineStopStatus
    from app.models.areas import AreaResponsible
    from app.models.notification import Notification
    from app.services.line_stop_alerts import escalate_by_position
    area, other = _area('Línea 7'), _area('Línea 8')
    jefe = LineStopPosition(key='jefe', name='Jefe de turno', function='supervisor', level=25, escalate_minutes=15)
    db.session.add(jefe)
    db.session.commit()
    a, b = _user('jefe_a'), _user('jefe_b')
    for u, ar in ((a, area), (b, other)):
        admin_client.post('/line-stops/members/add', data={'user_ids': [str(u.id)], 'position_id': str(jefe.id)})
        db.session.add(AreaResponsible(area_id=ar.id, user_id=u.id, position='supervisor', position_id=jefe.id))
    db.session.commit()
    stop = LineStop(area=area.name, area_id=area.id, started_by_id=1, status=LineStopStatus.PENDING,
                    started_at=datetime.utcnow() - timedelta(minutes=20))
    young = LineStop(area=area.name, area_id=area.id, started_by_id=1, status=LineStopStatus.PENDING)
    db.session.add_all([stop, young])
    db.session.commit()
    with app.test_request_context():
        assert escalate_by_position() == 1          # sólo el jefe del área del paro, sólo el paro viejo
        assert escalate_by_position() == 0          # no se repite
    notes = Notification.query.filter_by(related_id=stop.id).all()
    assert [n.user_id for n in notes] == [a.id] and 'Jefe de turno' in notes[0].message
    assert not Notification.query.filter_by(related_id=young.id).first()


def test_flow_of_stop_shows_incident_and_lanes_use_position_names(app, admin_client):
    from app import db
    from app.blueprints.line_stops.catalog import LineStopPosition
    from app.blueprints.line_stops.models import LineStop
    from app.core.doc_flow import build
    pos = LineStopPosition.query.filter_by(key='supervisor').one()
    pos.name = 'Jefe de área'
    db.session.commit()
    _fresh()
    area = _area()
    admin_client.post('/line-stops/create', data={'area': area.name, 'cause_key': 'falla_equipo'})
    stop = LineStop.query.one()
    f = build('line_stop', stop)
    codes = [d.code for d in f.stage('origen').docs]
    assert codes == [stop.number, stop.incident.number]
    assert any('Convertir el aviso' in t for t, _ in f.pending)
    _fresh()
    html = admin_client.get(f'/line-stops/{stop.id}').get_data(as_text=True)
    assert 'Jefe de área' in html and 'Aviso generado por el paro' in html
    # desde el aviso se ve el paro que lo originó
    g = build('incident', stop.incident)
    assert [d.code for d in g.stage('origen').docs] == [stop.number, stop.incident.number]


# ---------------------------------------------------------------------------------------------------------------
# Notificaciones (v2.21): catálogo, canales, resumen diario y avisos nuevos
# ---------------------------------------------------------------------------------------------------------------

def _mails(monkeypatch):
    sent = []
    import app.notifications_helper as helper
    monkeypatch.setattr(helper, 'send_email', lambda to, subject, *a, **k: sent.append((to, subject)) or True)
    return sent


def _rule(event_type):
    from app.models.notification_rule import NotificationRule
    return NotificationRule.query.filter_by(event_type=event_type).one()


def test_catalog_creates_every_rule_and_groups_them(app):
    from app.core.notification_catalog import EVENTS, grouped_rules, sync_rules
    from app.models.notification_rule import NotificationRule
    sync_rules()
    keys = {r.event_type for r in NotificationRule.query.all()}
    assert {e.key for e in EVENTS} <= keys
    for key in ('work_order_overdue', 'training_scheduled', 'activity_responsible_assigned', 'purchase_requested'):
        assert key in keys                        # antes se generaban y se perdían por no tener regla
    groups = {g[0]: g for g in grouped_rules()}
    assert 'paros' in groups and 'inventario' in groups
    assert _rule('preventive_due_soon').email_mode == 'digest' and _rule('safety_lockout_applied').mandatory


def test_delivery_follows_company_and_person(app, monkeypatch):
    from app import db
    from app.models.notification import Notification
    from app.models.user_notification_preference import UserNotificationPreference
    from app.notifications_helper import create_notification
    from app.core.notification_catalog import sync_rules
    sync_rules()
    sent = _mails(monkeypatch)
    u = _user('tec1')
    rule = _rule('training_scheduled')
    n = create_notification(u.id, 'Capacitación', 'Mañana', 'training_scheduled', related_id=1)
    assert n.in_app and sent == [(u.email, 'Capacitación')]           # por defecto: campanita y correo
    # la persona apaga la campanita pero deja el correo: no aparece en su campanita
    db.session.add(UserNotificationPreference(user_id=u.id, rule_id=rule.id, is_enabled=True, channel_in_app=False,
                                              channel_email=True))
    db.session.commit()
    n2 = create_notification(u.id, 'Capacitación 2', 'x', 'training_scheduled', related_id=2)
    assert n2.in_app is False and len(sent) == 2
    # la empresa no permite correo: sólo campanita (y la persona sin campanita no recibe nada)
    rule.allow_email = False
    db.session.commit()
    assert create_notification(u.id, 'Capacitación 3', 'x', 'training_scheduled', related_id=3) is None
    assert len(sent) == 2
    # obligatorio: llega a la campanita aunque la persona la haya apagado
    rule.mandatory = True
    db.session.commit()
    assert create_notification(u.id, 'Capacitación 4', 'x', 'training_scheduled', related_id=4).in_app
    # regla apagada: nada
    rule.is_active = False
    db.session.commit()
    assert create_notification(u.id, 'Capacitación 5', 'x', 'training_scheduled', related_id=5) is None
    html_count = Notification.query.filter_by(user_id=u.id).filter(Notification.in_app.isnot(False)).count()
    assert html_count == 2


def test_digest_collects_and_sends_once(app, monkeypatch):
    from datetime import datetime
    from app import db
    from app.models.notification import NotificationDigestItem
    from app.notifications_helper import create_notification
    from app.services.notify_prefs import send_digests
    from app.core.notification_catalog import sync_rules
    sync_rules()
    sent = _mails(monkeypatch)
    u = _user('tec2')
    rule = _rule('purchase_received')
    rule.email_mode = 'digest'
    db.session.commit()
    create_notification(u.id, 'Material recibido: OC-1', 'Completa', 'purchase_received', related_id=1)
    create_notification(u.id, 'Material recibido: OC-2', 'Parcial', 'purchase_received', related_id=2)
    assert sent == [] and NotificationDigestItem.query.filter_by(user_id=u.id).count() == 2
    digests = []
    import app.email_dispatcher as dispatcher
    monkeypatch.setattr(dispatcher, 'send_email', lambda to, subject, body, *a, **k: digests.append((to, subject, body)) or True)
    assert send_digests(now=datetime(2026, 1, 5, 3, 0)) == 0          # no es la hora
    with app.test_request_context():
        assert send_digests(now=datetime(2026, 1, 5, 7, 0)) == 1
        assert send_digests(now=datetime(2026, 1, 5, 7, 30)) == 0     # una vez al día
    assert digests[0][0] == u.email and '2 pendiente' in digests[0][1] and 'OC-2' in digests[0][2]
    assert NotificationDigestItem.query.filter(NotificationDigestItem.sent_at.is_(None)).count() == 0


def test_copies_are_sent_once_not_per_recipient(app, monkeypatch):
    from app import db
    from app.notifications_helper import create_notification
    from app.core.notification_catalog import sync_rules
    sync_rules()
    sent = _mails(monkeypatch)
    rule = _rule('purchase_requested')
    rule.recipient_config = {'type': 'external', 'targets': ['compras@planta.test']}
    db.session.commit()
    a, b = _user('ca'), _user('cb')
    with app.test_request_context():
        for u in (a, b):
            create_notification(u.id, 'Compra solicitada: OC-9', 'x', 'purchase_requested', related_id=9)
    assert sent.count((['compras@planta.test'], 'Compra solicitada: OC-9')) == 1
    assert (a.email, 'Compra solicitada: OC-9') in sent and (b.email, 'Compra solicitada: OC-9') in sent


def test_admin_page_and_my_notifications(app, admin_client):
    from app import db
    from app.models.user_notification_preference import UserNotificationPreference
    html = admin_client.get('/settings/').get_data(as_text=True)
    assert 'Resumen diario' in html and 'Paros de línea' in html and 'Inventario y compras' in html
    rule = _rule('incident_created')
    admin_client.post('/settings/update', data={'rule_ids': [str(rule.id)], f'rule_{rule.id}_active': '1',
                                                f'rule_{rule.id}_email': '1', f'rule_{rule.id}_email_mode': 'digest',
                                                f'rule_{rule.id}_repeat': '4', 'digest_hour': '6'})
    db.session.expire_all()
    rule = _rule('incident_created')
    assert rule.email_mode == 'digest' and rule.throttling_hours == 4 and rule.allow_in_app is False
    assert not rule.email_default
    from app.models.setting import Setting
    assert Setting.get('notifications.digest_hour') == '6'
    # una regla que no viene en el formulario no cambia
    assert _rule('work_order_assigned').is_active
    html = admin_client.get('/notifications/preferences').get_data(as_text=True)
    assert 'Mis notificaciones' in html and 'Aviso de falla reportado' in html
    admin_client.post('/notifications/preferences', data={f'rule_{rule.id}_seen': '1', f'rule_{rule.id}_email': '1',
                                                         f'rule_{rule.id}_mode': 'immediate'})
    pref = UserNotificationPreference.query.filter_by(user_id=1, rule_id=rule.id).one()
    assert pref.channel_email and pref.email_mode == 'immediate' and pref.is_enabled


def test_new_module_alerts(app, admin_client, monkeypatch, plant):
    from datetime import date, datetime, timedelta
    from app import db
    from app.blueprints.tools.models import Tool, ToolUsage
    from app.models.notification import Notification
    from app.models.purchasing import PurchaseOrder
    from app.models.work_order import WorkOrder
    from app.services import extra_alerts
    from app.core.notification_catalog import sync_rules
    sync_rules()
    _mails(monkeypatch)
    sup = _user('sup_alertas', role='supervisor')
    tech = _user('tec_alertas')
    wo = WorkOrder(number='OT-SLA-1', work_type='corrective', status='assigned', problem_description='x',
                   created_by_id=1, assigned_to_id=tech.id, priority_level='P1',
                   priority_due_at=datetime.utcnow() - timedelta(hours=5))
    tool = Tool(code='MIC-1', name='Micrómetro', requires_calibration=True, calibration_due=date.today() + timedelta(days=2))
    db.session.add_all([wo, tool])
    db.session.commit()
    db.session.add(ToolUsage(tool_id=tool.id, user_id=tech.id, usage_type='checkout',
                             created_at=datetime.utcnow() - timedelta(days=5)))
    po = PurchaseOrder(number='OC-N-1', status='solicitada', requested_by_id=tech.id, work_order_id=wo.id)
    db.session.add(po)
    db.session.commit()
    with app.test_request_context():
        assert extra_alerts.check_sla_overdue() == 2                  # técnico + supervisor
        assert extra_alerts.check_sla_overdue() == 0                  # no repite antes de 24 h
        assert extra_alerts.check_tool_calibrations() >= 1
        assert extra_alerts.check_tool_checkouts() == 2
        assert extra_alerts.purchase_requested(po, actor_id=tech.id) >= 1
        po.status = 'recibida'
        assert extra_alerts.purchase_received(po, actor_id=1) == 1    # quien la pidió (también es el técnico)
        assert extra_alerts.backup_failed(RuntimeError('disco lleno')) >= 1
    titles = {n.title for n in Notification.query.all()}
    assert 'OT P1 vencida: OT-SLA-1' in titles and 'Calibración: MIC-1' in titles
    assert 'Herramienta sin devolver: MIC-1' in titles and 'Material recibido: OC-N-1' in titles


# --- Instalador: datos de la planta y borrado total ------------------------------------------------------------

def test_install_settings_apply(app, tmp_path):
    from app.core.settings_schema import cfg
    from app.models.currency import Currency
    from app.models.setting import Setting
    from app.services import install_settings
    from app.services.seed_data import seed_currencies
    with app.app_context():
        seed_currencies()
        Setting.set('company_name', 'Sistema de Mantenimiento')      # valor sembrado: se puede reemplazar
        Setting.set('company.plant', 'Elegida en SAMI')                # elegido por alguien: se respeta
        path = tmp_path / 'ajustes.txt'
        path.write_text('# comentario\ncompany_name=Planta Demo SA\ncompany.plant=Norte\n'
                        'company.maintenance_email=no-es-correo\ntimezone=America/Bogota\ncurrency=usd\n'
                        'backup.hour=25\nbackup.retention_days=60\nline_stops.require_confirmation=false\n'
                        'SECRET_KEY=algo\n', encoding='utf-8-sig')
        applied, skipped = install_settings.apply(str(path))
        assert cfg('company_name') == 'Planta Demo SA'
        assert cfg('company.plant') == 'Elegida en SAMI' and 'company.plant' in skipped
        assert cfg('timezone') == 'America/Bogota'
        assert Setting.get('base_currency_id') == str(Currency.query.filter_by(code='USD').first().id)
        assert cfg('backup.hour') == 2 and 'backup.hour' in skipped           # fuera de rango: se ignora
        assert cfg('backup.retention_days') == 60
        assert cfg('line_stops.require_confirmation') is False
        assert 'company.maintenance_email' in skipped and 'SECRET_KEY' in skipped
        assert Setting.get('SECRET_KEY') is None                                # sólo claves permitidas


def test_installer_has_plant_page_and_purge():
    import os
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    iss = open(os.path.join(root, 'installer', 'sami.iss'), encoding='utf-8-sig').read()
    server = open(os.path.join(root, 'sami_server.py'), encoding='utf-8').read()
    assert "CreatePlantPages(LdapPage.ID)" in iss and "' --ajustes \"'" in iss and 'WriteSettingsFile();' in iss
    for param in ('EMPRESA', 'PLANTA', 'CORREO', 'ZONA', 'MONEDA', 'PUERTO', 'RESPALDOS', 'CONFIRMARPAROS'):
        assert '{param:' + param in iss or f"Answer('{param}'" in iss  # 2.22: vía Answer()
    assert "'--ajustes'" in server and 'install_settings import apply' in server
    # desinstalar: formulario, doble confirmación, aviso de red y modo desatendido
    assert 'function InitializeUninstall' in iss and "UninstallParam('PURGE')" in iss
    assert 'MB_DEFBUTTON2' in iss and 'OutsideThisPC' in iss and 'IsSafeDataDir' in iss
    assert "RegDeleteKeyIncludingSubkeys(HKCU, 'Software\SAMI')" in iss
    # nunca se borra la carpeta de datos sólo con «configuración»
    config_part = iss.split('procedure DeleteLocalConfig')[1].split('procedure DeleteAllData')[0]
    assert 'UninstallDataDir' not in config_part
