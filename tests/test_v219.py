"""2.19: cada registro nace con un código único generado por SAMI; la persona puede seguir o escribir uno propio
con «Escribir mi código». Ya no hay botones «Sugerir»."""
import os
import re

import pytest

FORMS = [
    ('equipment.create_equipment', 'equipment'), ('spare_parts.create', 'spare_part'), ('tools.create', 'tool'),
    ('spare_parts.kit_create', 'kit'), ('epp.create', 'ppe'), ('capacitacion.course_create', 'course'),
    ('compras.supplier_create', 'supplier'), ('documents.create', 'document'), ('safety.procedure_create', 'procedure'),
    ('equipment.systems', 'system'), ('assets.hierarchy', 'location'), ('work_orders.create_order', 'work_order'),
    ('incidents.create', 'incident'), ('compras.order_create', 'purchase_order'),
    ('external_services.create', 'external_service'), ('sencillo.index', 'equipment'),
]


def _url(app, endpoint):
    from flask import url_for
    with app.test_request_context():
        return url_for(endpoint)


@pytest.mark.parametrize('endpoint,kind', FORMS)
def test_every_form_shows_generated_code_and_own_code_button(app, admin_client, endpoint, kind):
    resp = admin_client.get(_url(app, endpoint))
    html = resp.get_data(as_text=True)
    assert resp.status_code == 200, endpoint
    assert 'data-code-field' in html and 'Escribir mi código' in html, endpoint
    assert f'/codigos/{kind}/siguiente' in html, endpoint
    tag = re.search(r'<input[^>]*data-code-input[^>]*>', html).group(0)
    assert re.search(r'value="[^"]+"', tag) and 'readonly' in tag, (endpoint, 'el código debe venir ya generado')
    assert '>Sugerir<' not in html.replace(' ', '')


def test_no_suggest_buttons_left_in_templates():
    root = os.path.join(os.path.dirname(__file__), '..', 'app', 'templates')
    found = []
    for folder, _dirs, files in os.walk(root):
        for f in files:
            if f.endswith('.html'):
                text = open(os.path.join(folder, f), encoding='utf-8').read()
                if re.search(r'>\s*Sugerir\s*<', text) or 'id="suggestCode' in text or 'id="suggestName' in text:
                    found.append(f)
    assert not found, found


def test_series_ignores_hand_written_codes_and_skips_taken(app):
    from app import db
    from app.blueprints.tools.models import Tool
    from app.core.record_codes import next_code
    db.session.add_all([Tool(code='HER-0005', name='A', quantity=1), Tool(code='MI-LLAVE', name='B', quantity=1),
                        Tool(code='her-0006', name='C', quantity=1)])
    db.session.commit()
    assert next_code('tool') == 'HER-0007'


def test_folio_series_survive_hand_written_numbers(app):
    from app import db
    from app.blueprints.incidents.models import Incident
    from app.utils.work_order_utils import generate_work_order_number
    from app.models.work_order import WorkOrder
    db.session.add(WorkOrder(number='OT-2099-ABC', work_type='corrective', problem_description='x', status='open',
                             created_by_id=1))
    db.session.add(Incident(number='INC-PROPIO', title='x', status='new', reported_by_id=1))
    db.session.commit()
    assert re.match(r'^OT-\d{4}-\d{4}$', generate_work_order_number())
    assert re.match(r'^INC-\d{4}-\d{4}$', Incident.generate_number())


def test_take_modes(app):
    from app import db
    from app.blueprints.tools.models import Tool
    from app.core.record_codes import take
    t = Tool(code='HER-0001', name='Torquímetro', quantity=1)
    db.session.add(t); db.session.commit()
    # automático: si el que vio la persona ya lo tomó otra PC, se asigna el siguiente libre
    assert take('tool', {'code': 'HER-0001', 'code_mode': 'auto'}) == ('HER-0002', None)
    assert take('tool', {'code': 'HER-0009', 'code_mode': 'auto'}) == ('HER-0009', None)
    # escrito a mano: se respeta, se revisa sin distinguir mayúsculas
    code, error = take('tool', {'code': 'her-0001', 'code_mode': 'manual'})
    assert code is None and 'Ya existe un registro con el código' in error and 'Torquímetro' in error
    assert take('tool', {'code': 'llave 3/8', 'code_mode': 'manual'}) == ('LLAVE-3/8', None)
    assert take('tool', {'code': '', 'code_mode': 'manual'})[1]
    # al editar se conserva el actual salvo que se pida cambiarlo; el automático nunca cambia uno existente
    assert take('tool', {'code': 'OTRO', 'code_mode': 'keep'}, t) == ('HER-0001', None)
    assert take('tool', {'code': 'HER-0004', 'code_mode': 'auto'}, t) == ('HER-0001', None)
    assert take('tool', {'code': 'HER-0100', 'code_mode': 'manual'}, t) == ('HER-0100', None)


def test_live_endpoints(app, admin_client):
    from app import db
    from app.blueprints.tools.models import Tool
    db.session.add(Tool(code='HER-0001', name='Torquímetro', quantity=1)); db.session.commit()
    assert admin_client.get('/codigos/tool/siguiente').get_json()['code'] == 'HER-0002'
    busy = admin_client.get('/codigos/tool/revisar?code=her-0001').get_json()
    assert busy['ok'] is False and 'Torquímetro' in busy['message']
    assert admin_client.get('/codigos/tool/revisar?code=MI-LLAVE').get_json()['ok'] is True
    tid = Tool.query.first().id
    assert admin_client.get(f'/codigos/tool/revisar?code=HER-0001&excluir={tid}').get_json()['ok'] is True
    eq = admin_client.get('/codigos/equipment/siguiente?category=Bomba&location=Linea 1&plant_section=SMT').get_json()
    assert eq['code'] == 'BOM-LINE-SMT-001'
    assert admin_client.get('/codigos/spare_part/siguiente?item_type=consumable').get_json()['code'].startswith('CON')
    assert admin_client.get('/codigos/nada/siguiente').status_code == 403


def test_codes_need_permission_to_see_the_module(app, client):
    from conftest import login
    login(client, 'tecnico1', 'Tec123!')
    resp = client.get('/codigos/purchase_order/siguiente')
    assert resp.status_code in (200, 403)
    if resp.status_code == 200:   # el técnico puede ver compras en el perfil sembrado
        assert resp.get_json()['code'].startswith('OC-')


def test_tool_create_auto_and_manual(app, admin_client):
    from app.blueprints.tools.models import Tool
    admin_client.post('/tools/new', data={'code': 'HER-0001', 'code_mode': 'auto', 'name': 'Llave', 'quantity': '1',
                                          'category': 'Manual', 'status': 'available'})
    assert Tool.query.filter_by(code='HER-0001').count() == 1
    # alguien más vio el mismo código automático: se guarda con el siguiente
    admin_client.post('/tools/new', data={'code': 'HER-0001', 'code_mode': 'auto', 'name': 'Dado', 'quantity': '1',
                                          'category': 'Manual', 'status': 'available'})
    assert Tool.query.filter_by(name='Dado').first().code == 'HER-0002'
    html = admin_client.post('/tools/new', data={'code': 'HER-0002', 'code_mode': 'manual', 'name': 'Pinza', 'quantity': '1',
                                                 'category': 'Manual', 'status': 'available'},
                             follow_redirects=True).get_data(as_text=True)
    assert 'Ya existe un registro con el código' in html and Tool.query.filter_by(name='Pinza').first() is None
    admin_client.post('/tools/new', data={'code': 'TORQ-01', 'code_mode': 'manual', 'name': 'Pinza', 'quantity': '1',
                                          'category': 'Manual', 'status': 'available'})
    assert Tool.query.filter_by(name='Pinza').first().code == 'TORQ-01'


def test_work_order_with_own_folio_and_duplicate(app, admin_client):
    from app.models.work_order import WorkOrder
    base = {'work_type': 'corrective', 'equipment_option': 'new_equipment', 'temporary_location': 'L1',
            'temporary_description': 'Prensa', 'problem_description': 'Fuga de aceite'}
    admin_client.post('/work-orders/create', data=dict(base, number='OT-PLANTA-77', number_mode='manual'))
    assert WorkOrder.query.filter_by(number='OT-PLANTA-77').count() == 1
    html = admin_client.post('/work-orders/create', data=dict(base, number='ot-planta-77', number_mode='manual'),
                             follow_redirects=True).get_data(as_text=True)
    assert 'Ya existe un registro con el código' in html and WorkOrder.query.count() == 1
    admin_client.post('/work-orders/create', data=dict(base, number='', number_mode='auto'))
    assert WorkOrder.query.count() == 2
    assert re.match(r'^OT-\d{4}-0001$', WorkOrder.query.order_by(WorkOrder.id.desc()).first().number)


def test_incident_with_own_folio(app, admin_client):
    from app.blueprints.incidents.models import Incident
    admin_client.post('/incidents/new', data={'title': 'Fuga de aire', 'number': 'AV-001', 'number_mode': 'manual',
                                              'category': 'Otro', 'priority': 'medium'})
    assert Incident.query.filter_by(number='AV-001').count() == 1


def test_equipment_edit_keeps_code_unless_changed(app, admin_client, plant):
    from app import db
    from app.models.equipment import Equipment
    eq = db.session.get(Equipment, plant['a'])
    form = {'name': eq.name, 'category': 'Prensa', 'location': 'Línea 1', 'plant_section': 'SMT', 'status': 'Operativo',
            'code': 'XX-1', 'code_mode': 'keep'}
    admin_client.post(f'/equipment/edit/{eq.id}', data=form)
    db.session.expire_all()
    assert db.session.get(Equipment, plant['a']).code == 'PR-01'
    html = admin_client.post(f'/equipment/edit/{eq.id}', data=dict(form, code='PR-02', code_mode='manual'),
                             follow_redirects=True).get_data(as_text=True)
    assert 'Ya existe un registro con el código' in html
    db.session.expire_all()
    assert db.session.get(Equipment, plant['a']).code == 'PR-01'


def test_preventive_group_name_is_proposed_without_button(app, admin_client, plant):
    html = admin_client.get(_url(app, 'preventive.group_create')).get_data(as_text=True)
    assert 'proposeName' in html and 'suggestName' not in html
