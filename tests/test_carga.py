"""Carga masiva desde Excel: plantilla, vista previa con errores, relaciones en el mismo archivo y respaldo."""
import io
import re

from openpyxl import Workbook, load_workbook


def _xlsx(header, *rows):
    wb = Workbook()
    ws = wb.active
    ws.append(header)
    for r in rows:
        ws.append(list(r))
    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return buf


def _text(page):
    body = page[page.find('id="previewTable"'):]
    return re.sub(r'\s+', ' ', re.sub('<[^>]+>', ' ', body))


def _upload(client, key, buf):
    resp = client.post(f'/carga/{key}', data={'archivo': (buf, 'datos.xlsx')}, content_type='multipart/form-data')
    assert resp.status_code == 200, resp.get_data(as_text=True)[:400]
    page = resp.get_data(as_text=True)
    token = re.search(r'name="token" value="([0-9a-f]{32})"', page)
    return page, token.group(1) if token else None


def test_templates_for_every_catalog(app, admin_client):
    from app.blueprints.carga.framework import REGISTRY
    assert {'equipos', 'ubicaciones', 'sistemas', 'refacciones', 'equipo-refaccion', 'herramientas',
            'actividades'} <= set(REGISTRY)
    page = admin_client.get('/carga/').get_data(as_text=True)
    assert 'Carga masiva desde Excel' in page
    for key, imp in REGISTRY.items():
        for extra in ('', '?datos=1'):
            resp = admin_client.get(f'/carga/{key}/plantilla.xlsx{extra}')
            assert resp.status_code == 200, key
            wb = load_workbook(io.BytesIO(resp.data))
            headers = [c.value for c in wb.worksheets[0][1]]
            assert headers[0].startswith(imp.columns[0].label), key
            assert 'Instrucciones' in wb.sheetnames
        assert admin_client.get(f'/carga/{key}').status_code == 200
    for url in ('/equipment/', '/spare-parts/', '/equipment/systems', '/activos/', '/tools/', '/preventive/catalog'):
        resp = admin_client.get(url)
        assert resp.status_code == 200 and 'Plantilla vacía' in resp.get_data(as_text=True), url


def test_equipment_load_with_relations_and_errors(app, admin_client):
    from app import db
    from app.blueprints.assets.models import AssetLocation
    from app.models.equipment import Equipment
    db.session.add(AssetLocation(code='P1', name='Planta 1', level='planta'))
    db.session.commit()
    buf = _xlsx(['Código *', 'Nombre', 'Nivel', 'Código del padre', 'Ubicación técnica', 'Estado', 'Criticidad',
                 'Fecha de instalación', 'Costo del equipo', 'Estrategias', 'Columna rara'],
                ['cmp 01', 'compresor principal', 'Equipo', None, 'P1', 'operativo', 'a', '15/03/2021', '$450,000.00',
                 'Predictivo, Basado en condición / inspección', 'x'],
                ['CMP-01-M1', 'Motor del compresor', 'componente', 'CMP-01', 'P1', 'Operativo', 'B', None, None, None, None],
                ['MAL-01', 'Equipo con errores', 'Equipo', 'NO-EXISTE', 'P9', 'Perdido', 'Z', '31/31/2020', 'abc', None, None],
                ['CMP-01', 'Duplicado', None, None, None, None, None, None, None, None, None])
    page, token = _upload(admin_client, 'equipos', buf)
    assert 'Todavía no se ha guardado nada' in page
    text = _text(page)
    assert 'no existe «NO-EXISTE»' in text and 'no existe «P9»' in text and 'Repetido en el archivo' in text, text
    assert 'Columna rara' in page                       # columna desconocida: se avisa y se ignora
    assert Equipment.query.count() == 0                 # la vista previa no guarda
    resp = admin_client.post('/carga/equipos/confirmar', data={'token': token})
    assert resp.status_code == 302
    parent = Equipment.query.filter_by(code='CMP-01').one()   # código con formato corregido
    child = Equipment.query.filter_by(code='CMP-01-M1').one()
    assert parent.name == 'Compresor principal' and parent.criticality == 'A' and parent.status == 'Operativo'
    assert float(parent.equipment_cost) == 450000 and parent.installation_date.year == 2021
    assert parent.strategies == 'predictivo,condicion' and parent.location_id
    assert child.parent_id == parent.id and child.asset_level == 'componente'
    assert Equipment.query.filter_by(code='MAL-01').first() is None
    # Segunda carga: celda vacía no cambia, «-» borra
    buf = _xlsx(['Código', 'Nombre', 'Fabricante', 'Criticidad'], ['CMP-01', None, 'Atlas Copco', '-'])
    page, token = _upload(admin_client, 'equipos', buf)
    assert '1 se actualizan' in page
    admin_client.post('/carga/equipos/confirmar', data={'token': token})
    db.session.expire_all()
    parent = Equipment.query.filter_by(code='CMP-01').one()
    assert parent.name == 'Compresor principal' and parent.manufacturer == 'Atlas Copco' and parent.criticality is None


def test_cycle_and_relation_tables(app, admin_client):
    from app import db
    from app.blueprints.spare_parts.models import EquipmentSparePart, InventoryStock, SparePart
    from app.models.equipment import Equipment
    page, token = _upload(admin_client, 'ubicaciones', _xlsx(
        ['Código', 'Nombre', 'Nivel', 'Código del padre'],
        ['L2', 'Línea 2', 'Línea', 'P1'], ['P1', 'Planta 1', 'Planta', None], ['Z1', 'Zona', 'Zona', 'Z1']))
    assert 'no puede apuntar a sí mismo' in page
    admin_client.post('/carga/ubicaciones/confirmar', data={'token': token})
    from app.blueprints.assets.models import AssetLocation
    assert AssetLocation.query.filter_by(code='L2').one().parent.code == 'P1'
    _, token = _upload(admin_client, 'refacciones', _xlsx(
        ['Código', 'Nombre', 'Tipo', 'Mínimo', 'Máximo', 'Existencia inicial'],
        ['REF-1', 'Rodamiento 6204', 'Refacción', 2, 10, 5], ['REF-2', 'Banda', 'refaccion', 5, 1, None]))
    admin_client.post('/carga/refacciones/confirmar', data={'token': token})
    part = SparePart.query.filter_by(code='REF-1').one()
    assert float(InventoryStock.query.filter_by(spare_part_id=part.id).one().current_stock) == 5
    assert SparePart.query.filter_by(code='REF-2').first() is None      # máximo < mínimo
    db.session.add(Equipment(code='EQ-1', name='Prensa'))
    db.session.commit()
    _, token = _upload(admin_client, 'equipo-refaccion', _xlsx(
        ['Código del equipo', 'Código de la refacción', 'Cantidad requerida'], ['EQ-1', 'REF-1', 2], ['EQ-1', 'REF-X', 1]))
    admin_client.post('/carga/equipo-refaccion/confirmar', data={'token': token})
    link = EquipmentSparePart.query.one()
    assert float(link.quantity_required) == 2


def test_technician_cannot_load(app, client):
    from conftest import login
    login(client, 'tecnico1', 'Tec123!')
    assert client.get('/carga/equipos').status_code == 403


def test_pages_inside_a_window_have_no_chrome(app, admin_client):
    """Ventanas emergentes: dentro del iframe la página se dibuja sin encabezado ni menú lateral."""
    normal = admin_client.get('/equipment/').get_data(as_text=True)
    assert 'id="samiTop"' in normal and 'js/windows.js' in normal and 'samiWinToggle' in normal
    inside = admin_client.get('/equipment/', headers={'Sec-Fetch-Dest': 'iframe'}).get_data(as_text=True)
    assert 'id="samiTop"' not in inside and 'id="samiSidebar"' not in inside and 'class="sami-window"' in inside
    assert 'Equipos' in inside
    fallback = admin_client.get('/equipment/?_ventana=1').get_data(as_text=True)
    assert 'id="samiTop"' not in fallback
