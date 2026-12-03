"""2.16: correcciones de la revisión de usuario y módulos nuevos (EPP, capacitación, calibraciones, costo de OT)."""
import io
from datetime import date, datetime, timedelta


# --------------------------------------------------------------------------- correcciones
def test_amount_words():
    from app.services.num_words import amount_words, quantity_words
    assert amount_words(1, 'MXN') == 'un peso 00/100 M.N.'
    assert amount_words(21000, 'MXN') == 'veintiún mil pesos 00/100 M.N.'
    assert amount_words(45200.75, 'MXN') == 'cuarenta y cinco mil doscientos pesos 75/100 M.N.'
    assert amount_words(1000000, 'USD') == 'un millón de dólares 00/100 USD'
    assert quantity_words(12, 'piezas') == 'doce piezas'


def test_equipment_qr_uses_network_address_when_opened_on_localhost(app, monkeypatch):
    from app.blueprints.qr import services
    from app.services import netinfo
    monkeypatch.setattr(netinfo, 'share_urls', lambda for_mode=None: [('http://192.168.1.50:5000', 'Celulares')])
    with app.test_request_context('/', base_url='http://localhost:5000'):
        assert services.base_url() == 'http://192.168.1.50:5000'
    with app.test_request_context('/', base_url='http://planta-srv:5000'):
        assert services.base_url() == 'http://planta-srv:5000'


def test_tech_spec_catalog_and_range_values(app, admin_client, plant):
    from app import db
    from app.models.equipment import Equipment
    from app.models.tech_spec import TechSpec, seed_defaults
    seed_defaults()
    assert TechSpec.query.filter_by(name='Voltaje de operación', kind='rango').first() is not None
    admin_client.post('/activos/datos-tecnicos', data={'spec_name': 'Presión de aceite', 'spec_kind': 'rango', 'spec_unit': 'bar'})
    assert TechSpec.query.filter_by(name='Presión de aceite').first().unit == 'bar'
    e = db.session.get(Equipment, plant['a'])
    admin_client.post(f'/equipment/edit/{e.id}', data={'code': e.code, 'name': e.name, 'location': 'L1',
                                                       'spec_key': ['voltaje de operación', 'Potencia', ''],
                                                       'spec_value': ['', '15', ''], 'spec_min': ['380', '', ''], 'spec_max': ['460', '', '']})
    db.session.expire_all()
    specs = db.session.get(Equipment, plant['a']).specs
    assert specs['Voltaje de operación'] == {'min': 380.0, 'max': 460.0, 'unit': 'V'} and specs['Potencia'] == '15 kW'
    assert '380 – 460 V' in admin_client.get(f'/equipment/{e.id}').get_data(as_text=True)


def test_part_search_returns_stock_and_works_without_text(app, admin_client, plant):
    rows = admin_client.get('/spare-parts/api/spare-parts-search').get_json()
    grease = next(r for r in rows if r['id'] == plant['grease'])
    assert grease['current_stock'] == 15.0 and {w['warehouse'] for w in grease['by_warehouse']} == {'General', 'Almacén 2'}


def test_suggest_code_padded(app, admin_client):
    assert admin_client.get('/spare-parts/suggest-code?item_type=spare').get_json()['code'].startswith('REF0')


def test_incident_conversion_lists_custom_profiles_and_sets_priority(app, admin_client, plant):
    from app import db
    from app.blueprints.incidents.models import Incident
    from app.core.access import assign_profile
    from app.core.models import Profile
    from app.models.user import User
    from app.models.work_order import WorkOrder
    prof = Profile.query.filter_by(key='supervisor').first()
    u = User(username='mtto.ldap', email='m@test.local', role='viewer', is_active=True, password_hash='ldap$x')
    db.session.add(u)
    db.session.flush()
    assign_profile(u, prof, 1)
    inc = Incident(number='AV-T-1', title='Fuga de aire', description='x', priority='high', category='Mecánica', equipment_id=plant['a'],
                   status='new', reported_by_id=1)
    db.session.add(inc)
    db.session.commit()
    page = admin_client.get(f'/incidents/{inc.id}').get_data(as_text=True)
    assert 'mtto.ldap' in page and 'priority_level' in page
    admin_client.post(f'/incidents/{inc.id}/convert', data={'assigned_to_id': str(u.id), 'priority_level': 'P1'})
    wo = WorkOrder.query.filter_by(assigned_to_id=u.id).first()
    assert wo is not None and wo.priority_level == 'P1'


def test_equipment_list_pending_flags_and_filters(app, admin_client, plant):
    page = admin_client.get('/equipment/?vista=pendientes').get_data(as_text=True)
    assert 'Pendientes de análisis de criticidad' in page and 'PR-01' in page and 'Sin análisis' in page
    assert 'Sin responsable' in page


def test_activity_edit_soft_delete_and_measure_points(app, admin_client, plant):
    from app import db
    from app.models.preventive_activity import PreventiveActivity
    from app.models.unit import UnitOfMeasure
    act = db.session.get(PreventiveActivity, plant['activity'])
    admin_client.post(f'/preventive/groups/activity/edit/{act.id}', data={'activity_name': 'Medir voltaje del tablero', 'activity_shutdown': '1'})
    db.session.expire_all()
    act = db.session.get(PreventiveActivity, plant['activity'])
    assert act.name == 'Medir voltaje del tablero' and act.requires_shutdown
    unit = UnitOfMeasure.query.filter(UnitOfMeasure.code.in_(('V', 'VAC', 'Vca'))).first() or UnitOfMeasure.query.first()
    admin_client.post(f'/preventive/groups/activity/measure/{act.id}', data={
        'measure_unit_id': str(unit.id), 'point_label': ['L1–L2', 'L2–L3', 'L1–N', ''], 'point_min': ['400', '400', '220', ''],
        'point_max': ['460', '460', '240', '']})
    db.session.expire_all()
    act = db.session.get(PreventiveActivity, plant['activity'])
    assert [p.label for p in act.measure_points] == ['L1–L2', 'L2–L3', 'L1–N'] and act.measure_points[2].max_value == 240
    page = admin_client.get(f'/preventive/execute-group/{plant["group"]}/{plant["a"]}').get_data(as_text=True)
    assert f'point_{act.id}_{act.measure_points[0].id}' in page
    admin_client.post(f'/preventive/groups/activity/delete/{act.id}')
    db.session.expire_all()
    assert db.session.get(PreventiveActivity, act.id) is not None and not db.session.get(PreventiveActivity, act.id).is_active


def test_gama_specialties_include_equipment_ones(app, admin_client, plant):
    from app import db
    from app.models.equipment import Equipment
    db.session.get(Equipment, plant['a']).recommended_specialty = 'Neumático'
    db.session.commit()
    page = admin_client.get('/preventive/groups/create').get_data(as_text=True)
    assert '>Neumático<' in page and 'data-counter=' in page


# --------------------------------------------------------------------------- EPP
def test_ppe_catalog_requirement_and_confirmation(app, admin_client, plant):
    from app import db
    from app.models.ppe import PPEAssignment, PPEItem, required_for
    from app.models.equipment import Equipment
    admin_client.post('/epp/nuevo', data={'code': 'EPP-900', 'name': 'Guantes dieléctricos', 'category': 'electrico', 'unit_cost': '850',
                                          'currency_code': 'MXN', 'life_months': '6', 'stock_qty': '10'})
    item = PPEItem.query.filter_by(code='EPP-900').first()
    assert item is not None and float(item.unit_cost) == 850
    admin_client.post(f'/epp/{item.id}/exigir', data={'target': 'equipment', 'req_equipment': str(plant['a'])})
    assert [i.id for i in required_for(equipment=db.session.get(Equipment, plant['a']))] == [item.id]
    page = admin_client.get(f'/preventive/execute-group/{plant["group"]}/{plant["a"]}').get_data(as_text=True)
    assert f'ppe_ok_{item.id}' in page
    admin_client.post(f'/epp/{item.id}/entregar', data={'assign_user': '1', 'assign_qty': '2', 'assign_size': 'G'})
    a = PPEAssignment.query.filter_by(ppe_id=item.id).first()
    assert a.quantity == 2 and a.valid_until is not None and db.session.get(PPEItem, item.id).stock_qty == 8
    assert 'Guantes dieléctricos' in admin_client.get(f'/equipment/{plant["a"]}').get_data(as_text=True)


# --------------------------------------------------------------------------- capacitación
def test_training_course_session_attendance_and_validity(app, admin_client):
    from app.models.training import Course, TrainingRecord, TrainingSession, user_status
    admin_client.post('/capacitacion/curso/nuevo', data={'code': 'CAP-900', 'name': 'Trabajo eléctrico seguro', 'mandatory': '1',
                                                         'required_profiles': ['tecnico'], 'recurrence_months': '12', 'has_exam': '1',
                                                         'passing_score': '80'})
    c = Course.query.filter_by(code='CAP-900').first()
    assert c.mandatory and c.profile_keys() == ['tecnico']
    admin_client.post(f'/capacitacion/curso/{c.id}/sesion', data={'starts_at': '2026-11-10T09:00', 'invite_required': '1'})
    s = TrainingSession.query.filter_by(course_id=c.id).first()
    rec = TrainingRecord.query.filter_by(session_id=s.id).first()
    assert rec is not None and rec.mandatory
    admin_client.post(f'/capacitacion/sesion/{s.id}', data={'accion': 'cerrar', f'att_{rec.id}': '1', f'score_{rec.id}': '92'})
    rec = TrainingRecord.query.get(rec.id)
    assert rec.passed and rec.valid_until == date(2027, 11, 10)
    assert user_status(rec.user_id, c)[0] == 'vigente'
    assert 'Trabajo eléctrico seguro' in admin_client.get(f'/capacitacion/persona/{rec.user_id}').get_data(as_text=True)


# --------------------------------------------------------------------------- herramientas
def test_tool_calibration_recurrence_and_costs(app, admin_client):
    from app import db
    from app.blueprints.tools.models import Tool, tool_economics
    t = Tool(code='TL-900', name='Torquímetro', quantity=1, status='available', purchase_cost=4000, currency_code='MXN',
             purchase_date=date.today() - timedelta(days=365), calibration_interval_months=6, useful_life_months=60)
    db.session.add(t)
    db.session.commit()
    admin_client.post(f'/tools/{t.id}/calibracion', data={'cal_date': '2026-11-01', 'cal_cost': '1,200', 'cal_result': 'aprobada'})
    db.session.expire_all()
    t = db.session.get(Tool, t.id)
    assert t.calibration_due == date(2027, 5, 1) and len(t.calibrations) == 1
    admin_client.post(f'/tools/{t.id}/evento', data={'ev_kind': 'reparacion', 'ev_cost': '2100', 'ev_wear': '85'})
    eco = tool_economics(db.session.get(Tool, t.id))
    assert eco['total'] == 7300.0 and any('desgaste' in r for r in eco['replace']) and any('mitad' in r for r in eco['replace'])


# --------------------------------------------------------------------------- OT: paro y costo
def test_work_order_downtime_marks_and_cost_card(app, admin_client, plant):
    from app import db
    from app.models.work_order import WorkOrder
    wo = WorkOrder(number='OT-DT-1', equipment_id=plant['a'], problem_description='x', status='in_progress', assigned_to_id=1)
    db.session.add(wo)
    db.session.commit()
    admin_client.post(f'/work-orders/{wo.id}/paro', data={'paro': 'inicio'})
    db.session.expire_all()
    w = db.session.get(WorkOrder, wo.id)
    w.downtime_started_at = datetime.utcnow() - timedelta(hours=2)
    db.session.commit()
    admin_client.post(f'/work-orders/{wo.id}/paro', data={'paro': 'fin'})
    db.session.expire_all()
    assert 1.9 < db.session.get(WorkOrder, wo.id).downtime_hours < 2.1
    assert 'Costo de la orden' in admin_client.get(f'/work-orders/{wo.id}').get_data(as_text=True)


# --------------------------------------------------------------------------- cuentas propias sin LDAP
def test_local_accounts_when_enabled(app, admin_client, client):
    from app.models.setting import Setting
    from app.models.user import User
    Setting.set('auth.local_accounts', '1')
    admin_client.post('/config/users/new', data={'username': 'operador.local', 'local_password': 'Planta2026x', 'profile': 'tecnico'})
    u = User.query.filter_by(username='operador.local').first()
    assert u is not None and not u.password_hash.startswith('ldap$')
    admin_client.post('/config/users/new', data={'username': 'debil', 'local_password': '123', 'profile': 'tecnico'})
    assert User.query.filter_by(username='debil').first() is None
    from app.services.ldap_auth import local_login_allowed
    with app.test_request_context():
        assert local_login_allowed()


def test_ai_settings_are_per_provider(app, admin_client):
    section = admin_client.get('/config/section/asistente').get_data(as_text=True)
    assert 'Sin inteligencia artificial' in section and 'GPT (OpenAI)' in section and 'Claude (Anthropic)' in section
    assert 'ai.base_url' not in section and 'Ollama' not in section
