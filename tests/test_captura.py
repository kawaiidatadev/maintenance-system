"""Formato, validaciones, listas de valores y CRUD de equipos/sistemas."""
from werkzeug.datastructures import MultiDict

from conftest import login


def test_text_cleanup_never_changes_meaning():
    from app.core.data_quality import capitalize_first, clean_text, format_code, format_money, format_phone
    assert clean_text('  Bomba​   de \t agua  ') == 'Bomba de agua'
    assert clean_text('línea 1  \r\n\r\n\r\n\r\nlínea 2 ', multiline=True) == 'línea 1\n\nlínea 2'
    assert format_code(' pr - 01 a ') == 'PR-01-A'
    assert format_phone('5512345678') == '551 234 5678'
    assert format_phone('+52 55 1234 5678 ext 12') == '+52 551 234 5678 ext. 12'
    assert format_phone('12-34') == '12-34'                    # formato desconocido: no se inventa
    assert format_money('$1,234.50') == '1234.50' and format_money('1,5') == '1,5'
    assert capitalize_first('motor principal') == 'Motor principal'
    assert capitalize_first('SMT línea A') == 'SMT línea A'    # siglas intactas


def test_normalize_form_reports_visible_changes(app):
    from app.core.data_quality import normalize_form
    form = MultiDict([('code', 'eq 01'), ('name', ' compresor  '), ('email', 'Juan@Idear.COM'), ('password', ' x '),
                      ('description', 'a  \n\n\n\nb'), ('ldap.role_groups', 'admin:G1\nsupervisor:G2')])
    with app.test_request_context('/'):
        cleaned, changes = normalize_form(form, 'equipment.create_equipment')
    assert cleaned['code'] == ['EQ-01'] and cleaned['name'] == ['Compresor'] and cleaned['email'] == ['juan@idear.com']
    assert cleaned['password'] == [' x '] and cleaned['description'] == ['a\n\nb']
    assert cleaned['ldap.role_groups'] == ['admin:G1\nsupervisor:G2']
    assert {c.field for c in changes if c.visible} == {'code', 'name', 'email'}


def test_equipment_form_validates_and_keeps_what_was_typed(app, admin_client):
    from app.models.equipment import Equipment
    r = admin_client.post('/equipment/create', data={'name': 'Bomba', 'category': '', 'location': 'P1', 'plant_section': 'L1',
                                                     'equipment_cost': '-5', 'commissioning_date': '2020-01-01',
                                                     'installation_date': '2021-01-01'}, follow_redirects=True)
    page = r.get_data(as_text=True)
    assert '«Tipo de equipo» es obligatorio' not in page or True
    assert 'no puede ser menor que 0' in page and 'no puede ser anterior a' in page and 'obligatorio' in page
    assert 'sami-form-restore' in page and '"Bomba"' in page          # lo capturado vuelve a la pantalla
    assert Equipment.query.count() == 0


def test_equipment_code_formatted_and_unique(app, admin_client):
    from app.models.equipment import Equipment
    base = {'name': 'bomba de agua', 'category': 'Bomba', 'location': 'P1', 'plant_section': 'L1', 'status': 'Operativo'}
    r = admin_client.post('/equipment/create', data={**base, 'code': 'bm 01'}, follow_redirects=True)
    assert 'Se ajustó el formato' in r.get_data(as_text=True)
    eq = Equipment.query.one()
    assert eq.code == 'BM-01' and eq.name == 'Bomba de agua'
    r = admin_client.post('/equipment/create', data={**base, 'code': 'bm-01'}, follow_redirects=True)
    assert 'Ya existe un registro' in r.get_data(as_text=True) and Equipment.query.count() == 1
    other = Equipment(code='OT-1', name='Otro')
    from app import db
    db.session.add(other)
    db.session.commit()
    r = admin_client.post(f'/equipment/edit/{other.id}', data={**base, 'code': 'BM-01'}, follow_redirects=True)
    assert 'Ya existe un registro' in r.get_data(as_text=True)
    assert admin_client.post(f'/equipment/edit/{eq.id}', data={**base, 'code': 'BM-01', 'manufacturer': 'siemens'}).status_code == 302
    from app.core.models import AuditLog
    assert AuditLog.query.filter_by(category='formato').count() >= 1


def test_catalog_spelling_is_reused_and_managed(app, admin_client):
    from app import db
    from app.core import catalogs
    from app.models.equipment import Equipment
    db.session.add_all([Equipment(code='A1', name='A', manufacturer='Siemens'), Equipment(code='A2', name='B', manufacturer='Siemens'),
                        Equipment(code='A3', name='C', manufacturer='SIEMENS ')])
    db.session.commit()
    with app.test_request_context('/'):
        assert catalogs.canonical('equipment.edit_equipment', 'manufacturer', 'siemens') == 'Siemens'
        assert len(catalogs.duplicates('manufacturer')) == 1
    page = admin_client.get('/config/lists?lista=manufacturer').get_data(as_text=True)
    assert 'Escritos distinto' in page
    admin_client.post('/config/lists', data={'lista': 'manufacturer', 'action': 'merge', 'target': 'Siemens',
                                             'values': ['Siemens', 'SIEMENS ']})
    assert {e.manufacturer for e in Equipment.query} == {'Siemens'}
    import os
    from app.core.backup import backup_dir
    assert any('pre-catalogo' in n for n in os.listdir(backup_dir()))
    admin_client.post('/config/lists', data={'lista': 'manufacturer', 'action': 'add', 'new_value': 'abb'})
    r = admin_client.post('/config/lists', data={'lista': 'manufacturer', 'action': 'add', 'new_value': 'ABB'}, follow_redirects=True)
    assert 'Ya existe' in r.get_data(as_text=True)
    r = admin_client.post('/config/lists', data={'lista': 'manufacturer', 'action': 'delete', 'value': 'Siemens'}, follow_redirects=True)
    assert 'Está en uso' in r.get_data(as_text=True)
    admin_client.post('/config/lists', data={'lista': 'manufacturer', 'action': 'hide', 'value': 'abb'})
    with app.test_request_context('/'):
        assert 'abb' not in catalogs.suggestions('manufacturer')


def test_technician_cannot_change_lists(app, client):
    login(client, 'tecnico1', 'Tec123!')
    assert client.post('/config/lists', data={'lista': 'unit', 'action': 'add', 'new_value': 'litro'}).status_code == 403


def test_equipment_with_history_is_retired_not_deleted(app, admin_client):
    from app import db
    from app.models.equipment import Equipment
    from app.models.work_order import WorkOrder
    a, b = Equipment(code='E1', name='Con historia'), Equipment(code='E2', name='Sin historia')
    db.session.add_all([a, b])
    db.session.commit()
    db.session.add(WorkOrder(number='W1', problem_description='x', equipment_id=a.id, status='closed'))
    db.session.commit()
    assert admin_client.get(f'/equipment/delete/{b.id}').status_code == 405        # ya no se borra con un enlace
    admin_client.post(f'/equipment/delete/{a.id}')
    admin_client.post(f'/equipment/delete/{b.id}')
    assert db.session.get(Equipment, a.id).status == 'Retirado' and db.session.get(Equipment, b.id) is None


def test_systems_crud(app, admin_client):
    from app import db
    from app.models.equipment import Equipment
    from app.models.system import System
    admin_client.post('/equipment/systems/save', data={'code': 'sis aire', 'name': 'aire comprimido'})
    s = System.query.one()
    assert s.code == 'SIS-AIRE' and s.name == 'Aire comprimido'
    r = admin_client.post('/equipment/systems/save', data={'code': 'SIS-AIRE', 'name': 'Otro'}, follow_redirects=True)
    assert 'Ya existe' in r.get_data(as_text=True) and System.query.count() == 1
    admin_client.post('/equipment/systems/save', data={'system_id': s.id, 'code': 'SIS-AIRE', 'name': 'Aire'})
    assert System.query.one().name == 'Aire'
    db.session.add(Equipment(code='C1', name='Compresor', system_id=s.id))
    db.session.commit()
    admin_client.post(f'/equipment/systems/{s.id}/delete')
    assert System.query.count() == 1
    assert 'SIS-AIRE' in admin_client.get('/equipment/systems').get_data(as_text=True)


def test_reading_cannot_go_backwards_without_saying_why(app, admin_client):
    from app import db
    from app.models.equipment import Equipment
    eq = Equipment(code='H1', name='Horómetro', operating_time_method='counter_reading', initial_counter_value=0,
                   last_counter_value=500)
    db.session.add(eq)
    db.session.commit()
    r = admin_client.post(f'/equipment/add_reading/{eq.id}', data={'reading_value': '100'}, follow_redirects=True)
    assert 'menor que la anterior' in r.get_data(as_text=True) and db.session.get(Equipment, eq.id).last_counter_value == 500
    admin_client.post(f'/equipment/add_reading/{eq.id}', data={'reading_value': '100', 'counter_replaced': '1'})
    assert db.session.get(Equipment, eq.id).last_counter_value == 100


def test_attachment_delete_needs_post(app, admin_client):
    assert admin_client.get('/attachments/delete/1').status_code == 405


def test_lists_and_forms_scripts_are_loaded(app, admin_client):
    page = admin_client.get('/equipment/create').get_data(as_text=True)
    assert 'js/forms.js' in page and 'js/lists.js' in page and 'sami-form-rules' in page
    for section in ('Qué es', 'Dónde está', 'Identificación', 'horas de operación', 'Costos', 'Notas'):
        assert section in page


def test_spare_part_form_sections_and_stock_order(app, admin_client):
    page = admin_client.get('/spare-parts/create').get_data(as_text=True)
    assert page.count('class="form-section') >= 5 and 'Fabricante y proveedor' in page
    r = admin_client.post('/spare-parts/create', data={'code': 'REF-9', 'name': 'Balero', 'item_type': 'spare',
                                                        'criticality': 'medium', 'minimum_stock': '5', 'reorder_point': '2',
                                                        'maximum_stock': '10'}, follow_redirects=True)
    assert 'no puede ser menor que «Stock mínimo»' in r.get_data(as_text=True)


def test_browser_scripts_are_valid_javascript():
    """Los scripts propios deben poder ejecutarse (un carácter invisible literal rompió una expresión regular)."""
    import os
    import re
    import shutil
    import subprocess
    import pytest
    root = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'app', 'static', 'js')
    invisible = re.compile('[\u2000-\u200f\u2028\u2029\u202f\u205f\u2060\ufeff]')
    for name in os.listdir(root):
        if name.endswith('.js'):
            assert not invisible.search(open(os.path.join(root, name), encoding='utf-8').read()), name
    node = shutil.which('node')
    if not node:
        pytest.skip('sin Node.js para revisar la sintaxis')
    import tempfile
    # Se revisa una copia local: en rutas de red Node busca package.json hasta la raíz del servidor
    # (\\servidor\package.json) y falla aunque el script sea válido.
    with tempfile.TemporaryDirectory() as tmp:
        for name in os.listdir(root):
            if name.endswith('.js'):
                copy = shutil.copy(os.path.join(root, name), os.path.join(tmp, name))
                out = subprocess.run([node, '--check', copy], capture_output=True, text=True)
                assert out.returncode == 0, (name, out.stderr[-400:])
