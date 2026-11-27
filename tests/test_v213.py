"""2.13: unidades estandarizadas, foto obligatoria en mediciones, botón + en listas y modo sencillo."""
import io

from conftest import png


# --------------------------------------------------------------------------- unidades
def test_units_seeded_and_recognized(app):
    from app.services import units
    assert units.canonical('PZAS') == 'pza'
    assert units.canonical('piezas') == 'pza'
    assert units.canonical('Litros') == 'L'
    assert units.canonical('kgs') == 'kg'
    assert units.canonical('grados c') == '°C'
    assert units.canonical('m') == 'm' and units.canonical('mL') == 'mL'
    assert units.canonical('cosa rara') == 'cosa rara'          # lo desconocido se respeta
    assert units.find('A').is_measurement and not units.find('pza').is_measurement


def test_spare_part_unit_is_standardized_on_save(app, admin_client):
    from app.blueprints.spare_parts.models import SparePart
    admin_client.post('/spare-parts/create', data={'code': 'UNI-01', 'name': 'Grasa de prueba', 'unit': 'PIEZAS',
                                                   'item_type': 'spare', 'criticality': 'medium'}, follow_redirects=True)
    part = SparePart.query.filter_by(code='UNI-01').first()
    assert part is not None and part.unit == 'pza'


def test_units_page_and_standardize(app, admin_client):
    from app import db
    from app.blueprints.spare_parts.models import SparePart
    db.session.add(SparePart(code='UNI-02', name='Aceite', unit='Litros', is_active=True))
    db.session.commit()
    page = admin_client.get('/config/unidades').get_data(as_text=True)
    assert 'Unidades de medida' in page and '«Litros»' in page
    admin_client.post('/config/unidades', data={'action': 'standardize'})
    assert SparePart.query.filter_by(code='UNI-02').first().unit == 'L'
    resp = admin_client.post('/config/unidades/nueva', data={'value': 'barriles'})
    assert resp.get_json()['ok']


# --------------------------------------------------------------------------- foto en mediciones
def _measure_plan(plant):
    from app import db
    from app.models.preventive_activity import PreventiveActivity
    from app.services import units
    act = db.session.get(PreventiveActivity, plant['activity'])
    act.measure_unit_id, act.measure_min, act.measure_max = units.find('°C').id, 20, 60
    db.session.commit()
    return act


def test_measurement_requires_value_and_photo(app, admin_client, plant):
    from app.models.work_order import WorkOrder
    act = _measure_plan(plant)
    url = f"/preventive/execute-group/{plant['group']}/{plant['a']}"
    page = admin_client.get(url).get_data(as_text=True)
    assert f'photo_{act.id}' in page and 'Foto del instrumento' in page
    before = WorkOrder.query.count()
    resp = admin_client.post(url, data={'completed_activities': str(act.id), f'measurement_{act.id}': '45'},
                             content_type='multipart/form-data', follow_redirects=True)
    assert 'falta la foto' in resp.get_data(as_text=True) and WorkOrder.query.count() == before
    resp = admin_client.post(url, data={'completed_activities': str(act.id), f'measurement_{act.id}': '75',
                                        f'photo_{act.id}': png('lectura.png'), f'consumed_qty_{plant["grease"]}': '0'},
                             content_type='multipart/form-data', follow_redirects=True)
    order = WorkOrder.query.order_by(WorkOrder.id.desc()).first()
    assert WorkOrder.query.count() == before + 1
    assert order.measurements[str(act.id)]['out_of_range'] is True
    assert any('Foto de medición' in (a.description or '') for a in order.attachments)


def test_admin_can_turn_photo_rule_off(app, admin_client, plant):
    from app.models.setting import Setting
    from app.models.work_order import WorkOrder
    act = _measure_plan(plant)
    Setting.set('measurement.photo_required', 'false')
    before = WorkOrder.query.count()
    admin_client.post(f"/preventive/execute-group/{plant['group']}/{plant['a']}",
                      data={'completed_activities': str(act.id), f'measurement_{act.id}': '40'},
                      content_type='multipart/form-data', follow_redirects=True)
    assert WorkOrder.query.count() == before + 1


def test_only_admin_removes_photo_per_activity(app, client, plant):
    from app import db
    from app.models.preventive_activity import PreventiveActivity
    from app.models.user import User
    from conftest import login
    act = _measure_plan(plant)
    sup = User(username='sup1', email='s1@test.local', role='supervisor', is_active=True)
    sup.set_password('Sup123!')
    db.session.add(sup)
    db.session.commit()
    from app.core.access import assign_profile
    from app.core.models import Profile
    assign_profile(sup, Profile.query.filter_by(key='supervisor').first())
    db.session.commit()
    login(client, 'sup1', 'Sup123!')
    client.post(f'/preventive/groups/activity/measure/{act.id}', data={'measure_unit_id': act.measure_unit_id, 'measure_max': '70'})
    db.session.expire_all()
    act = db.session.get(PreventiveActivity, act.id)
    assert act.photo_required is not False                 # sin la casilla, pero no es administrador: sigue pidiendo foto


# --------------------------------------------------------------------------- botón +
def test_quickadd_custom_option_is_saved_and_offered(app, admin_client):
    resp = admin_client.post('/listas/opcion', data={'field': 'failure_mechanism', 'value': 'Cavitación'})
    assert resp.get_json()['ok']
    again = admin_client.post('/listas/opcion', data={'field': 'failure_mechanism', 'value': 'cavitacion'}).get_json()
    assert again['existed'] and again['value'] == 'Cavitación'
    assert admin_client.post('/listas/opcion', data={'field': 'status', 'value': 'inventado'}).status_code == 400
    assert admin_client.post('/listas/opcion', data={'field': 'equipment_id', 'value': '9'}).status_code == 400
    page = admin_client.get('/work-orders/create').get_data(as_text=True)
    assert 'SAMI_QUICKADD' in page and 'Cavitaci' in page and 'quickadd.js' in page


def test_quickadd_accepted_by_wtforms(app):
    from wtforms import Form, SelectField
    from app import db
    from app.core.catalogs import CatalogValue
    db.session.add(CatalogValue(list_key='opt:color_ejemplo', value='Turquesa'))
    db.session.commit()

    class F(Form):
        color_ejemplo = SelectField(choices=[('Rojo', 'Rojo')])
        status = SelectField(choices=[('open', 'open')])
    from werkzeug.datastructures import MultiDict
    assert F(MultiDict({'color_ejemplo': 'Turquesa', 'status': 'open'})).validate()
    assert not F(MultiDict({'color_ejemplo': 'Verde', 'status': 'open'})).validate()


# --------------------------------------------------------------------------- modo sencillo
def test_simple_mode_toggle_and_home(app, admin_client):
    page = admin_client.get('/').get_data(as_text=True)
    assert 'Modo sencillo' in page
    resp = admin_client.post('/sencillo/modo', data={'modo': 'sencillo'})
    assert resp.status_code == 302 and '/sencillo' in resp.headers['Location']
    assert '/sencillo' in admin_client.get('/').headers.get('Location', '')
    page = admin_client.get('/sencillo/').get_data(as_text=True)
    assert 'Reportar una falla' in page and 'Dar de alta un equipo' in page and 'sami-simple-mode' in page
    admin_client.post('/sencillo/modo', data={'modo': 'completo'})
    assert admin_client.get('/').status_code == 200


def test_simple_mode_equipment_flow(app, admin_client):
    from app import db
    from app.blueprints.spare_parts.models import EquipmentSparePart, InventoryStock, SparePart
    from app.models.equipment import Equipment
    bad = admin_client.post('/sencillo/equipo', data={'name': 'Sin tipo'}).get_json()
    assert not bad['ok']
    res = admin_client.post('/sencillo/equipo', data={'name': 'Bomba de agua 3', 'category': 'Bomba', 'criticality': 'B'}).get_json()
    assert res['ok'] and res['created'] and res['code']
    eq_id = res['id']
    upd = admin_client.post('/sencillo/equipo', data={'id': eq_id, 'manufacturer': 'Grundfos', 'plant_section': 'Línea 2'}).get_json()
    assert upd['ok'] and not upd['created']
    eq = db.session.get(Equipment, eq_id)
    assert eq.manufacturer == 'Grundfos' and eq.name == 'Bomba de agua 3'
    part = admin_client.post(f'/sencillo/equipo/{eq_id}/refaccion', data={
        'spare_part_id': 'nueva', 'new_name': 'Sello mecánico 1"', 'new_unit': 'piezas', 'new_stock': '4', 'quantity': '2'}).get_json()
    assert part['ok']
    sp = db.session.get(SparePart, part['part_id'])
    assert sp.unit == 'pza'
    assert EquipmentSparePart.query.filter_by(equipment_id=eq_id, spare_part_id=sp.id).first().quantity_required == 2
    assert sum(float(s.current_stock) for s in InventoryStock.query.filter_by(spare_part_id=sp.id)) == 4
    comp = admin_client.post(f'/sencillo/equipo/{eq_id}/componente', data={'component_id': 'nuevo', 'new_name': 'Motor 5 HP'}).get_json()
    assert comp['ok']
    assert db.session.get(Equipment, comp['id']).parent_id == eq_id


def test_simple_mode_report(app, admin_client):
    from app.blueprints.incidents.models import Incident
    res = admin_client.post('/sencillo/aviso', data={'title': 'Fuga de aire en la línea 3', 'priority': 'high',
                                                     'files': (io.BytesIO(b''), '')}, content_type='multipart/form-data').get_json()
    assert res['ok'] and Incident.query.filter_by(number=res['number']).first().title == 'Fuga de aire en la línea 3'
    assert not admin_client.post('/sencillo/aviso', data={'title': ''}).get_json()['ok']


def test_technician_cannot_create_equipment_in_simple_mode(app, client):
    from conftest import login
    login(client, 'tecnico1', 'Tec123!')
    assert client.post('/sencillo/equipo', data={'name': 'X', 'category': 'Y'}).status_code == 403


# --------------------------------------------------------------------------- base de datos propia
def test_dev_never_uses_other_systems_mysql(monkeypatch):
    """Sin DB_ENGINE explícito se usa la base SQLite propia aunque haya DB_NAME de otro sistema (p. ej. contable)."""
    import config
    monkeypatch.delenv('DB_ENGINE', raising=False)
    monkeypatch.delenv('DATABASE_URL', raising=False)
    monkeypatch.setenv('DB_NAME', 'sistema_contable')
    assert config.build_database_uri().startswith('sqlite:///')
    monkeypatch.setenv('DB_ENGINE', 'mysql')
    assert config.build_database_uri().startswith('mysql')


# --------------------------------------------------------------------------- modo sencillo: todos los flujos
def test_simple_home_offers_every_flow_to_admin(app, admin_client, plant):
    page = admin_client.get('/sencillo/').get_data(as_text=True)
    for title in ('Reportar una falla', 'Avisar un paro de línea', 'Autónomo de hoy', 'Avisos por atender',
                  'Crear una orden de trabajo', 'Órdenes abiertas', 'Preventivos de hoy', 'Registrar un servicio externo',
                  'Sacar material del almacén', 'Recibir material', 'Prestar o devolver herramienta', 'Consultar un equipo',
                  'Dar de alta un equipo', 'Registrar horómetro', '¿Qué preventivos lleva?'):
        assert title in page, title


def test_simple_incident_to_order_flow(app, admin_client, plant):
    from app import db
    from app.blueprints.incidents.models import Incident
    from app.models.user import User
    from app.models.work_order import WorkOrder
    num = admin_client.post('/sencillo/aviso', data={'title': 'Fuga en prensa', 'equipment_id': plant['a']}).get_json()['number']
    inc = Incident.query.filter_by(number=num).first()
    tech = User.query.filter_by(username='tecnico1').first()
    res = admin_client.post(f'/sencillo/aviso/{inc.id}/convertir', data={'priority_level': 'P1', 'assigned_to_id': tech.id}).get_json()
    assert res['ok'] and res['remove']
    db.session.expire_all()
    order = db.session.get(WorkOrder, db.session.get(Incident, inc.id).work_order_id)
    assert order.priority_level == 'P1' and order.assigned_to_id == tech.id and order.status == 'assigned'
    other = admin_client.post('/sencillo/aviso', data={'title': 'Duplicado'}).get_json()['number']
    other_id = Incident.query.filter_by(number=other).first().id
    assert not admin_client.post(f'/sencillo/aviso/{other_id}/descartar', data={'notes': ''}).get_json()['ok']
    assert admin_client.post(f'/sencillo/aviso/{other_id}/descartar', data={'notes': 'Ya reportado'}).get_json()['ok']
    assert db.session.get(Incident, other_id).status == 'discarded'


def test_simple_order_create_and_assign(app, admin_client, plant):
    from app import db
    from app.models.user import User
    from app.models.work_order import WorkOrder
    res = admin_client.post('/sencillo/orden', data={'problem_description': 'Revisar guardas', 'equipment_id': plant['b'],
                                                     'priority_level': 'P2'}).get_json()
    assert res['ok']
    order = WorkOrder.query.order_by(WorkOrder.id.desc()).first()
    assert order.status == 'open' and order.priority_level == 'P2'
    tech = User.query.filter_by(username='tecnico1').first()
    assert admin_client.post(f'/sencillo/orden/{order.id}/asignar', data={'assigned_to_id': tech.id}).get_json()['ok']
    assert db.session.get(WorkOrder, order.id).status == 'assigned'


def test_simple_material_in_and_out(app, admin_client, plant):
    from app.blueprints.spare_parts.models import InventoryStock, SparePartMovement

    def total():
        return sum(float(s.current_stock) for s in InventoryStock.query.filter_by(spare_part_id=plant['grease']))
    start = total()
    assert not admin_client.post('/sencillo/material/salida', data={'spare_part_id': plant['grease'], 'quantity': '999'}).get_json()['ok']
    assert admin_client.post('/sencillo/material/salida', data={'spare_part_id': plant['grease'], 'quantity': '3'}).get_json()['ok']
    assert total() == start - 3
    assert admin_client.post('/sencillo/material/entrada', data={'spare_part_id': plant['grease'], 'quantity': '10',
                                                                 'reference': 'OC-77'}).get_json()['ok']
    assert total() == start + 7
    assert SparePartMovement.query.filter_by(reference_number='OC-77').count() == 1
    new = admin_client.post('/sencillo/material/entrada', data={'spare_part_id': 'nueva', 'new_name': 'Banda V A-42',
                                                                'new_unit': 'piezas', 'quantity': '5'}).get_json()
    assert new['ok'] and 'pza' in new['message']


def test_simple_tools_reading_plans_and_service(app, admin_client, plant):
    from app import db
    from app.blueprints.external_services.models import ExternalService
    from app.blueprints.tools.models import Tool, ToolUsage
    from app.models.equipment import Equipment
    from app.models.equipment_reading import EquipmentReading
    from app.models.frequency_group import FrequencyGroup
    tool = Tool(code='HT-1', name='Torquímetro', quantity=1, status='available', is_active=True)
    db.session.add(tool)
    db.session.commit()
    assert admin_client.post('/sencillo/herramienta/prestar', data={'tool_id': tool.id}).get_json()['ok']
    assert not admin_client.post('/sencillo/herramienta/prestar', data={'tool_id': tool.id}).get_json()['ok']
    usage = ToolUsage.query.filter_by(tool_id=tool.id, returned_at=None).first()
    assert admin_client.post(f'/sencillo/herramienta/{usage.id}/devolver', data={'returned_condition': 'OK'}).get_json()['ok']
    assert admin_client.post('/sencillo/lectura', data={'equipment_id': plant['a'], 'reading_value': '1200'}).get_json()['ok']
    assert not admin_client.post('/sencillo/lectura', data={'equipment_id': plant['a'], 'reading_value': '900'}).get_json()['ok']
    assert EquipmentReading.query.filter_by(equipment_id=plant['a']).count() == 1
    eq = Equipment(code='NUEVO-1', name='Equipo nuevo', status='Operativo', currency_code='MXN')
    db.session.add(eq)
    db.session.commit()
    assert admin_client.post(f'/sencillo/equipo/{eq.id}/planes', data={'group_ids': plant['group']}).get_json()['ok']
    assert eq in db.session.get(FrequencyGroup, plant['group']).equipments
    res = admin_client.post('/sencillo/servicio', data={'title': 'Calibración', 'provider_name': 'Metrología SA',
                                                        'cost': '1500', 'currency_code': 'USD', 'equipment_id': plant['a']}).get_json()
    assert res['ok']
    assert ExternalService.query.filter_by(title='Calibración').first().currency_code == 'USD'


def test_simple_autonomous_and_lookup(app, admin_client, plant):
    from app import db
    from app.blueprints.autonomous.models import AutonomousActivity, AutonomousExecution
    from app.models.work_order import WorkOrder
    act = AutonomousActivity(equipment_id=plant['a'], name='Limpiar mesa', frequency_type='daily', frequency_value=1)
    db.session.add(act)
    db.session.commit()
    assert 'Limpiar mesa' in admin_client.get('/sencillo/').get_data(as_text=True)
    assert not admin_client.post('/sencillo/autonomo', data={'activity_id': act.id, 'compliance': '0'}).get_json()['ok']
    before = WorkOrder.query.count()
    assert admin_client.post('/sencillo/autonomo', data={'activity_id': act.id, 'compliance': '0', 'comments': 'Fuga',
                                                         'create_order': '1'}).get_json()['ok']
    assert WorkOrder.query.count() == before + 1 and AutonomousExecution.query.count() == 1
    html = admin_client.get('/sencillo/equipo/buscar?q=PR-0').get_json()['html']
    assert 'PR-01' in html and 'Próximos preventivos' in html


def test_line_leader_sees_production_flows_only(app, client):
    from app import db
    from app.core.access import assign_profile
    from app.core.models import Profile
    from app.models.user import User
    from conftest import login
    lead = User(username='lider1', email='l1@test.local', role='line_leader', is_active=True)
    lead.set_password('Lid123!')
    db.session.add(lead)
    db.session.commit()
    assign_profile(lead, Profile.query.filter_by(key='line_leader').first())
    db.session.commit()
    login(client, 'lider1', 'Lid123!')
    page = client.get('/sencillo/').get_data(as_text=True)
    assert 'Reportar una falla' in page and 'Crear una orden de trabajo' in page   # paros: según los miembros de paros
    assert 'Recibir material' not in page and 'Avisos por atender' not in page and 'Dar de alta un equipo' not in page
    assert client.post('/sencillo/material/entrada', data={'spare_part_id': '1', 'quantity': '1'}).status_code == 403
