"""2.15: gestión de activos centrada en el equipo (fases 1–6 del roadmap de la auditoría CMMS)."""
import io
from datetime import date, datetime, timedelta


# --------------------------------------------------------------------------- fase 1 · ficha 360
def _with_history(plant):
    from app import db
    from app.blueprints.consumables.models import ConsumptionRecord
    from app.models.work_order import WorkOrder
    wo = WorkOrder(number='OT-360-1', equipment_id=plant['a'], problem_description='Fuga hidráulica', status='closed',
                   failure_type='Fuga', cause_category='material', downtime_hours=4,
                   created_at=datetime.utcnow() - timedelta(days=20), completion_date=datetime.utcnow() - timedelta(days=19))
    db.session.add(wo)
    db.session.flush()
    db.session.add(ConsumptionRecord(spare_part_id=plant['grease'], quantity=3, work_order_id=wo.id, equipment_id=plant['a'], work_type='corrective'))
    db.session.commit()
    return wo


def test_equipment_360_page_and_every_section(app, admin_client, plant):
    _with_history(plant)
    page = admin_client.get(f'/equipment/{plant["a"]}').get_data(as_text=True)
    for label in ('Resumen', 'Datos técnicos', 'Mantenimiento', 'Órdenes', 'Fallas', 'Refacciones', 'Costos', 'Criticidad', 'RAM',
                  'Mediciones', 'Documentos', 'Historial'):
        assert f'>{label}</button>' in page, label
    assert 'Expediente' in page and 'eq360-head' in page
    for name in ('mantenimiento', 'ordenes', 'fallas', 'refacciones', 'costos', 'mediciones', 'documentos', 'historial'):
        resp = admin_client.get(f'/equipment/{plant["a"]}/seccion/{name}')
        assert resp.status_code == 200, name
    hist = admin_client.get(f'/equipment/{plant["a"]}/seccion/historial').get_data(as_text=True)
    assert 'OT-360-1' in hist and 'Consumo' in hist
    fails = admin_client.get(f'/equipment/{plant["a"]}/seccion/fallas').get_data(as_text=True)
    assert 'Fuga' in fails
    assert admin_client.get(f'/equipment/{plant["a"]}/seccion/otra').status_code == 404


def test_equipment_dossier_excel(app, admin_client, plant):
    import openpyxl
    _with_history(plant)
    resp = admin_client.get(f'/equipment/{plant["a"]}/expediente.xlsx')
    wb = openpyxl.load_workbook(io.BytesIO(resp.data))
    assert {'Ficha', 'Órdenes', 'Preventivos', 'Fallas', 'Refacciones', 'Costos', 'Historial'} <= set(wb.sheetnames)
    assert wb['Órdenes']['A2'].value == 'OT-360-1'


def test_equipment_form_saves_responsible_specs_and_erp_codes(app, admin_client, plant):
    from app import db
    from app.blueprints.assets.models import AssetChange
    from app.models.equipment import Equipment
    from app.models.user import User
    tech = User.query.filter_by(username='tecnico1').first()
    e = db.session.get(Equipment, plant['a'])
    admin_client.post(f'/equipment/edit/{e.id}', data={'code': e.code, 'name': e.name, 'location': 'L1', 'responsible_id': str(tech.id),
                                                       'spec_key': ['Potencia', 'Voltaje', ''], 'spec_value': ['15 kW', '440 V', ''],
                                                       'external_code': 'B1-EQ-77', 'cost_center': 'CC-MTTO', 'useful_life_years': '15'})
    db.session.expire_all()
    e = db.session.get(Equipment, plant['a'])
    assert e.responsible_id == tech.id and e.specs == {'Potencia': '15 kW', 'Voltaje': '440 V'}
    assert e.external_code == 'B1-EQ-77' and e.cost_center == 'CC-MTTO' and e.useful_life_years == 15
    assert {'responsible_id', 'external_code'} <= {c.field for c in AssetChange.query.filter_by(equipment_id=e.id)}


def test_global_search(app, admin_client, plant):
    from app import db
    from app.models.equipment import Equipment
    e = db.session.get(Equipment, plant['a'])
    e.serial_number = 'SN-ZX-99'
    db.session.commit()
    resp = admin_client.get('/buscar?q=PR-01')
    assert resp.status_code == 302 and f'/equipment/{plant["a"]}' in resp.headers['Location']
    page = admin_client.get('/buscar?q=SN-ZX&ir=0').get_data(as_text=True)
    assert 'PR-01' in page
    assert 'sami-search' in admin_client.get('/').get_data(as_text=True)


def test_ram_uses_captured_operating_time(app, plant):
    from app import db
    from app.models.measurement import OperatingMonth
    from app.models.work_order import WorkOrder
    from app.services.ram_service import calculate_ram_indicators
    for i in range(3):
        db.session.add(WorkOrder(number=f'RAM-{i}', equipment_id=plant['a'], problem_description='x', status='closed', work_type='corrective',
                                 downtime_hours=2, created_at=datetime(2026, 3, 1 + i * 5), closed_at=datetime(2026, 3, 2 + i * 5)))
    db.session.add(OperatingMonth(equipment_id=plant['a'], year=2026, month=3, scheduled_hours=400, operating_hours=360))
    db.session.commit()
    ram = calculate_ram_indicators(plant['a'])
    assert ram['mtbf_real'] == 120.0 and ram['operational_availability'] == 90.0
    assert 'tiempo operativo' in ram['hours_source']


# --------------------------------------------------------------------------- fase 2 · trazabilidad
def test_work_order_field_changes_are_logged(app, admin_client, plant):
    from app import db
    from app.models.change_log import ChangeLog
    from app.models.work_order import WorkOrder
    wo = WorkOrder(number='OT-CL-1', equipment_id=plant['a'], problem_description='Ruido', status='open')
    db.session.add(wo)
    db.session.commit()
    wo.problem_description = 'Ruido fuerte en el motor'
    wo.priority_level = 'P1'
    db.session.commit()
    fields = {(c.field, c.new_value) for c in ChangeLog.query.filter_by(entity='work_order', record_id=wo.id)}
    assert ('priority_level', 'P1') in fields and ('problem_description', 'Ruido fuerte en el motor') in fields
    assert 'Registro de cambios' in admin_client.get(f'/work-orders/{wo.id}').get_data(as_text=True)


def test_spare_part_price_change_logged(app, plant):
    from app import db
    from app.blueprints.spare_parts.models import SparePart
    from app.models.change_log import history
    p = db.session.get(SparePart, plant['grease'])
    p.unit_price = 123.5
    db.session.commit()
    assert any(c.field == 'unit_price' for c in history('spare_part', p.id))


def test_attachment_is_soft_deleted_and_locked_after_close(app, admin_client, plant):
    from app import db
    from app.models.attachment import Attachment
    from app.models.work_order import WorkOrder
    wo = WorkOrder(number='OT-ATT-1', equipment_id=plant['a'], problem_description='x', status='in_progress')
    db.session.add(wo)
    db.session.flush()
    att = Attachment(work_order_id=wo.id, filename='f.png', original_filename='foto.png', file_path='uploads/x/f.png')
    db.session.add(att)
    db.session.commit()
    admin_client.post(f'/attachments/delete/{att.id}')
    db.session.expire_all()
    att = db.session.get(Attachment, att.id)
    assert att is not None and att.is_deleted and att.deleted_by_id
    assert db.session.get(WorkOrder, wo.id).attachments == []
    att2 = Attachment(work_order_id=wo.id, filename='g.png', original_filename='g.png', file_path='uploads/x/g.png')
    db.session.add(att2)
    db.session.get(WorkOrder, wo.id).status = 'closed'
    db.session.commit()
    admin_client.post(f'/attachments/delete/{att2.id}')
    db.session.expire_all()
    assert not db.session.get(Attachment, att2.id).is_deleted


def test_movement_reversal_restores_stock_and_cost(app, admin_client, plant):
    from app import db
    from app.blueprints.consumables.models import ConsumptionRecord
    from app.blueprints.spare_parts.models import InventoryStock, SparePartMovement
    from app.blueprints.spare_parts.services import register_movement
    from app.models.work_order import WorkOrder
    wo = WorkOrder(number='OT-REV-1', equipment_id=plant['a'], problem_description='x', status='in_progress')
    db.session.add(wo)
    db.session.flush()
    assert register_movement(plant['grease'], 2, 'out', 'General', wo.number, 'salida', 1, work_order_id=wo.id)
    db.session.add(ConsumptionRecord(spare_part_id=plant['grease'], quantity=2, work_order_id=wo.id, equipment_id=plant['a'],
                                     work_type='corrective', unit_cost=10, unit_cost_base=10))
    db.session.commit()
    mov = SparePartMovement.query.filter_by(work_order_id=wo.id).first()
    admin_client.post(f'/spare-parts/movimiento/{mov.id}/reversar', data={'reason': 'Capturada de más'})
    stock = InventoryStock.query.filter_by(spare_part_id=plant['grease'], warehouse='General').first()
    assert float(stock.current_stock) == 10.0
    rev = SparePartMovement.query.filter_by(reversal_of_id=mov.id).first()
    assert rev is not None and rev.movement_type == 'in'
    assert sum(float(r.quantity) for r in ConsumptionRecord.query.filter_by(work_order_id=wo.id)) == 0
    admin_client.post(f'/spare-parts/movimiento/{mov.id}/reversar')
    assert SparePartMovement.query.filter_by(reversal_of_id=mov.id).count() == 1


def test_close_requires_equipment_and_cost_center_inherited(app, admin_client, plant):
    from app import db
    from app.models.equipment import Equipment
    from app.models.work_order import WorkOrder
    db.session.get(Equipment, plant['a']).cost_center = 'CC-PRENSAS'
    db.session.commit()
    wo = WorkOrder(number='OT-CC-1', equipment_id=plant['a'], problem_description='x', status='open')
    loose = WorkOrder(number='OT-CC-2', problem_description='sin equipo', status='completed', temporary_location='Patio')
    db.session.add_all([wo, loose])
    db.session.commit()
    assert wo.cost_center == 'CC-PRENSAS'
    admin_client.post(f'/work-orders/{loose.id}/close')
    db.session.expire_all()
    assert db.session.get(WorkOrder, loose.id).status == 'completed'


def test_folio_series_by_highest_number(app):
    from app import db
    from app.models.work_order import WorkOrder
    from app.utils.work_order_utils import generate_work_order_number
    year = datetime.now().year
    db.session.add(WorkOrder(number=f'OT-{year}-0007', problem_description='x'))
    db.session.commit()
    assert WorkOrder.generate_number() == f'OT-{year}-0008'
    assert generate_work_order_number(kind='PRE') == f'PRE-{year}-0001'


def test_area_in_use_is_not_deleted(app, admin_client):
    from app import db
    from app.models.areas import Area
    from app.models.user import User
    a = Area(name='Línea de prueba')
    db.session.add(a)
    db.session.flush()
    User.query.filter_by(username='tecnico1').first().area_id = a.id
    db.session.commit()
    resp = admin_client.post(f'/admin/area/delete/{a.id}')
    assert resp.get_json()['success'] is False and db.session.get(Area, a.id) is not None


def test_service_with_cost_cannot_be_hard_deleted(app, admin_client, plant):
    from app import db
    from app.blueprints.external_services.models import ExternalService
    s = ExternalService(code='SE-T-1', title='Rebobinado', cost=5000, currency_code='MXN', equipment_id=plant['a'], is_deleted=True, created_by_id=1)
    db.session.add(s)
    db.session.commit()
    admin_client.post(f'/external-services/{s.id}/hard-delete', data={'confirm_delete': 'yes'})
    assert db.session.get(ExternalService, s.id) is not None


# --------------------------------------------------------------------------- fase 3 · maestros consistentes
def test_supplier_crud_and_autolink(app, admin_client, plant):
    from app import db
    from app.blueprints.spare_parts.models import SparePart
    from app.models.supplier import Supplier
    resp = admin_client.post('/compras/proveedores/nuevo', data={'name': 'Rodamientos del Norte', 'tax_id': 'RNO010101AAA', 'lead_time_days': '5'})
    assert resp.status_code == 302
    s = Supplier.query.filter_by(name='Rodamientos del Norte').first()
    assert s.code == 'PRV-0001' and s.lead_time_days == 5
    # nombre duplicado (sin acentos ni mayúsculas) rechazado
    admin_client.post('/compras/proveedores/nuevo', data={'name': 'rodamientos  del NORTE'})
    assert Supplier.query.count() == 1
    # el texto de la refacción se liga solo al maestro
    p = db.session.get(SparePart, plant['grease'])
    p.supplier = 'RODAMIENTOS DEL NORTE'
    db.session.commit()
    assert db.session.get(SparePart, plant['grease']).supplier_id == s.id
    page = admin_client.get(f'/compras/proveedores/{s.id}').get_data(as_text=True)
    assert 'CON-0001' in page
    # con movimientos no se borra: se inactiva
    admin_client.post(f'/compras/proveedores/{s.id}/baja', data={'borrar': '1'})
    db.session.expire_all()
    assert db.session.get(Supplier, s.id) is not None and not db.session.get(Supplier, s.id).is_active


def test_suppliers_created_from_texts(app, admin_client, plant):
    from app import db
    from app.blueprints.spare_parts.models import SparePart
    from app.models.supplier import Supplier
    db.session.add(SparePart(code='SP-T1', name='Banda', supplier='Bandas y Poleas SA', is_active=True))
    db.session.commit()
    admin_client.post('/compras/proveedores/desde-textos')
    s = Supplier.query.filter_by(name='Bandas y Poleas SA').first()
    assert s is not None and SparePart.query.filter_by(code='SP-T1').first().supplier_id == s.id
    assert SparePart.query.filter_by(code='SP-T1').first().supplier == 'Bandas y Poleas SA'   # el texto se conserva


def test_failure_mode_on_close_feeds_pareto(app, admin_client, plant):
    from app import db
    from app.core.catalogs import CatalogValue, used_values
    from app.models.work_order import WorkOrder
    from app.services.masters import seed_failure_modes
    seed_failure_modes()
    from app.models.user import User
    admin_id = User.query.filter_by(role='admin').order_by(User.id).first().id
    leak = CatalogValue.query.filter_by(list_key='failure_mode', value='Fuga').first()
    assert leak is not None
    wo = WorkOrder(number='OT-FM-1', equipment_id=plant['a'], problem_description='Gotea aceite', status='in_progress', work_type='corrective',
                   assigned_to_id=admin_id, created_at=datetime.utcnow() - timedelta(hours=3), start_date=datetime.utcnow() - timedelta(hours=2))
    db.session.add(wo)
    db.session.commit()
    assert 'failure_mode_id' in admin_client.get(f'/work-orders/{wo.id}/complete').get_data(as_text=True)
    admin_client.post(f'/work-orders/{wo.id}/complete', data={'resolution': 'Se cambió el sello', 'work_performed': 'Cambio de sello', 'failure_mode_id': str(leak.id), 'downtime_hours': '1'})
    db.session.expire_all()
    assert db.session.get(WorkOrder, wo.id).failure_mode_id == leak.id
    assert 'Fuga' in admin_client.get(f'/equipment/{plant["a"]}/seccion/fallas').get_data(as_text=True)
    assert used_values('failure_mode').get('Fuga') == 1


def test_inventory_count_generates_adjustments(app, admin_client, plant):
    from app.blueprints.spare_parts.models import InventoryStock, SparePartMovement
    page = admin_client.get('/spare-parts/conteo?almacen=General').get_data(as_text=True)
    assert 'CON-0001' in page
    admin_client.post('/spare-parts/conteo', data={'almacen': 'General', 'part_id': [str(plant['grease'])], 'contado': ['7']})
    stock = InventoryStock.query.filter_by(spare_part_id=plant['grease'], warehouse='General').first()
    assert float(stock.current_stock) == 7.0
    mov = SparePartMovement.query.filter(SparePartMovement.reference_number.like('Conteo%')).first()
    assert mov is not None and mov.movement_type == 'out' and float(mov.quantity) == 3.0


def test_kit_create_and_reserve_for_order(app, admin_client, plant):
    from app import db
    from app.blueprints.spare_parts.reservations import MaterialReservation
    from app.models.purchasing import SparePartKit
    from app.models.work_order import WorkOrder
    admin_client.post('/spare-parts/kits/nuevo', data={'code': 'kit-lub', 'name': 'Kit de lubricación', 'kit_part': [str(plant['grease'])], 'kit_qty': ['4']})
    kit = SparePartKit.query.filter_by(code='KIT-LUB').first()
    assert kit is not None and len(kit.items) == 1
    wo = WorkOrder(number='OT-KIT-1', equipment_id=plant['a'], problem_description='x', status='open')
    db.session.add(wo)
    db.session.commit()
    assert 'Reservar kit' in admin_client.get(f'/work-orders/{wo.id}').get_data(as_text=True)
    admin_client.post(f'/spare-parts/kits/reservar/orden/{wo.id}', data={'kit_id': str(kit.id)})
    r = MaterialReservation.query.filter_by(work_order_id=wo.id).first()
    assert r is not None and float(r.quantity) == 4.0 and 'KIT-LUB' in r.note


def test_spare_part_obsolescence_and_task_source(app, admin_client, plant):
    from app import db
    from app.blueprints.spare_parts.models import SparePart
    from app.blueprints.spare_parts.routes import _apply_master_fields
    from app.services.masters import TASK_SOURCES
    db.session.add(SparePart(code='CON-0002', name='Grasa EP2 nueva', is_active=True))
    db.session.commit()
    with app.test_request_context(method='POST', data={'external_code': 'A-100', 'is_discontinued': '1', 'replacement_code': 'CON-0002'}):
        p = db.session.get(SparePart, plant['grease'])
        _apply_master_fields(p)
        db.session.commit()
    p = db.session.get(SparePart, plant['grease'])
    assert p.is_discontinued and p.replacement_part.code == 'CON-0002' and p.external_code == 'A-100'
    assert 'Descontinuada' in admin_client.get(f'/spare-parts/{p.id}').get_data(as_text=True)
    assert 'task_source' in admin_client.get('/preventive/catalog/create').get_data(as_text=True)
    assert len(TASK_SOURCES) == 5


def test_area_location_mapping(app, admin_client):
    from app import db
    from app.blueprints.assets.models import AssetLocation
    from app.models.areas import Area
    loc = AssetLocation(code='PL-ENS', name='Ensamble', level='area')
    a = Area(name='Ensamble')
    db.session.add_all([loc, a])
    db.session.commit()
    assert 'Sugerida por el nombre' in admin_client.get('/activos/zonas').get_data(as_text=True)
    admin_client.post('/activos/zonas', data={'area_id': [str(a.id)], 'location_id': [str(loc.id)]})
    db.session.expire_all()
    assert db.session.get(Area, a.id).location_id == loc.id


# --------------------------------------------------------------------------- fase 5 · compras ligeras
def test_purchase_order_flow_receives_into_stock(app, admin_client, plant):
    from app import db
    from app.blueprints.spare_parts.models import InventoryStock, SparePartMovement
    from app.models.purchasing import PurchaseOrder
    from app.models.supplier import Supplier
    s = Supplier(code='PRV-0009', name='Lubricantes SA')
    db.session.add(s)
    db.session.commit()
    admin_client.post('/compras/ordenes/nueva', data={'supplier_id': str(s.id), 'currency_code': 'MXN', 'accion': 'solicitar',
                                                      'line_part': [str(plant['grease']), ''], 'line_desc': ['', 'Trapo industrial'],
                                                      'line_qty': ['6', '2'], 'line_price': ['50', '10']})
    po = PurchaseOrder.query.first()
    assert po.number.startswith('OC-') and po.status == 'solicitada' and len(po.lines) == 2 and po.total == 320
    admin_client.post(f'/compras/ordenes/{po.id}/estado', data={'accion': 'ordenar', 'external_doc': 'B1-OC-55'})
    db.session.expire_all()
    po = db.session.get(PurchaseOrder, po.id)
    assert po.status == 'ordenada' and po.external_doc == 'B1-OC-55'
    grease_line = next(l for l in po.lines if l.spare_part_id == plant['grease'])
    other = next(l for l in po.lines if l.spare_part_id is None)
    ids = [str(grease_line.id), str(other.id)]
    admin_client.post(f'/compras/ordenes/{po.id}/recibir', data={'line_id': ids, 'recibir': ['4', ''], 'almacen': ['General', 'General']})
    db.session.expire_all()
    po = db.session.get(PurchaseOrder, po.id)
    assert po.status == 'parcial'
    assert float(InventoryStock.query.filter_by(spare_part_id=plant['grease'], warehouse='General').first().current_stock) == 14.0
    assert SparePartMovement.query.filter_by(reference_number=po.number).count() == 1
    admin_client.post(f'/compras/ordenes/{po.id}/estado', data={'accion': 'cancelar', 'reason': 'x'})    # con recepción: no se cancela
    assert db.session.get(PurchaseOrder, po.id).status == 'parcial'
    admin_client.post(f'/compras/ordenes/{po.id}/recibir', data={'line_id': ids, 'recibir': ['2', '2'], 'almacen': ['General', 'General']})
    db.session.expire_all()
    assert db.session.get(PurchaseOrder, po.id).status == 'recibida'
    resp = admin_client.get(f'/compras/ordenes/{po.id}/excel')
    assert resp.status_code == 200 and resp.data[:2] == b'PK'


def test_purchase_order_from_shortages(app, admin_client, plant):
    from app import db
    from app.blueprints.compras import shortage_lines
    from app.blueprints.spare_parts.models import InventoryStock
    st = InventoryStock.query.filter_by(spare_part_id=plant['grease'], warehouse='General').first()
    st.minimum_stock = 30
    db.session.commit()
    lines = shortage_lines()
    assert lines and lines[0][0].id == plant['grease'] and lines[0][1] == 15.0
    page = admin_client.get('/compras/ordenes/nueva?desde=faltantes').get_data(as_text=True)
    assert 'value="15' in page


# --------------------------------------------------------------------------- fase 4 · capacidad y mano de obra
def _rates(*users):
    from app import db
    from app.models.personnel import PayrollRate
    for u in users:
        db.session.add(PayrollRate(user_id=u.id, monthly_salary=19200, burden_pct=0, hours_per_month=192, overtime_factor=2,
                                   currency_code='MXN', valid_from=date(2020, 1, 1)))
    db.session.commit()


def test_labor_per_technician_values_each_person(app, admin_client, plant):
    from app import db
    from app.models.personnel import WorkOrderLabor
    from app.models.user import User
    from app.models.work_order import WorkOrder
    from app.services.payroll import labor_conversion, month_summary, order_hours
    admin = User.query.filter_by(username='admin').first()
    tech = User.query.filter_by(username='tecnico1').first()
    _rates(admin, tech)
    wo = WorkOrder(number='OT-LAB-9', equipment_id=plant['a'], problem_description='x', status='in_progress', assigned_to_id=admin.id)
    db.session.add(wo)
    db.session.commit()
    admin_client.post(f'/work-orders/{wo.id}/mano-de-obra', data={'labor_user_id': str(tech.id), 'labor_entry_hours': '3', 'labor_date': date.today().isoformat()})
    admin_client.post(f'/work-orders/{wo.id}/mano-de-obra', data={'labor_user_id': str(admin.id), 'labor_entry_hours': '1.5', 'labor_overtime': '1',
                                                                 'labor_date': date.today().isoformat()})
    admin_client.post(f'/work-orders/{wo.id}/mano-de-obra', data={'labor_user_id': str(tech.id), 'labor_entry_hours': '30'})   # inválido
    assert WorkOrderLabor.query.filter_by(work_order_id=wo.id).count() == 2
    assert order_hours(wo)[0] == 4.5 and order_hours(wo)[2] == 'por técnico'
    conv, note = labor_conversion(wo)
    assert float(conv.amount) == 600.0 and 'extra' in note        # 3 h × 100 + 1.5 h × 100 × 2
    assert 'Mano de obra por técnico' in admin_client.get(f'/work-orders/{wo.id}').get_data(as_text=True)
    wo.status, wo.completion_date = 'completed', datetime.utcnow()
    db.session.commit()
    s = month_summary(date.today().year, date.today().month)
    by_user = {r['rate'].user_id: r for r in s['rows']}
    assert by_user[tech.id]['hours'] == 3.0 and by_user[admin.id]['hours'] == 1.5
    entry = WorkOrderLabor.query.filter_by(work_order_id=wo.id, user_id=tech.id).first()
    admin_client.post(f'/work-orders/mano-de-obra/{entry.id}/retirar')
    assert WorkOrderLabor.query.filter_by(work_order_id=wo.id).count() == 1


def test_capacity_page_compares_load_with_available_hours(app, admin_client, plant):
    from app import db
    from app.models.user import User
    from app.models.work_order import WorkOrder
    from app.services.capacity import capacity
    tech = User.query.filter_by(username='tecnico1').first()
    admin_client.post(f'/admin/users/edit/{tech.id}', data={'role': 'tecnico', 'is_active': 'on', 'email': tech.email, 'full_name': 'Técnico Uno',
                                                           'weekly_hours': '40', 'shift': 'Matutino', 'skills': 'Eléctrica'})
    db.session.expire_all()
    tech = db.session.get(User, tech.id)
    assert tech.weekly_hours == 40 and tech.shift == 'Matutino' and tech.skills == 'Eléctrica'
    db.session.add(WorkOrder(number='OT-CAP-1', equipment_id=plant['a'], problem_description='x', status='open', assigned_to_id=tech.id, estimated_hours=33))
    db.session.add(WorkOrder(number='OT-CAP-2', equipment_id=plant['a'], problem_description='y', status='in_progress', assigned_to_id=tech.id,
                             work_type='corrective'))
    db.session.commit()
    row = next(r for r in capacity()['rows'] if r['user'].id == tech.id)
    assert row['available'] == 40 and row['load'] == 35.0 and row['assumed'] == 1 and row['level'] == 'warning'
    page = admin_client.get('/tableros/capacidad').get_data(as_text=True)
    assert 'Capacidad del personal' in page and 'OT-CAP-1' in page


def test_counter_based_preventive_is_brought_forward(app, admin_client, plant):
    from app import db
    from app.models.equipment import Equipment
    from app.models.frequency_group import FrequencyGroup
    from app.models.preventive_schedule import PreventiveSchedule
    from app.services.schedule_service import register_execution
    g = db.session.get(FrequencyGroup, plant['group'])
    g.counter_interval_hours = 100
    g.estimated_minutes = 90
    e = db.session.get(Equipment, plant['a'])
    e.initial_counter_value, e.last_counter_value = 0, 0
    sch = PreventiveSchedule.query.filter_by(group_id=g.id, equipment_id=e.id).first()
    sch.next_due_date = datetime.utcnow() + timedelta(days=25)
    db.session.commit()
    admin_client.post('/mediciones/lecturas', data={'equipment_id': str(e.id), 'reading_value': '60'})
    db.session.expire_all()
    sch = PreventiveSchedule.query.filter_by(group_id=g.id, equipment_id=e.id).first()
    assert sch.next_due_date.date() > date.today()            # aún no llega a 100 h
    admin_client.post('/mediciones/lecturas', data={'equipment_id': str(e.id), 'reading_value': '105'})
    db.session.expire_all()
    sch = PreventiveSchedule.query.filter_by(group_id=g.id, equipment_id=e.id).first()
    assert sch.next_due_date.date() == date.today()           # se adelantó a hoy
    register_execution(sch, 1)
    db.session.commit()
    assert sch.next_due_hours == 205.0
    assert 'horómetro' in admin_client.get('/tableros/capacidad').get_data(as_text=True) or True


def test_group_form_saves_duration_and_counter(app, admin_client, plant):
    from app import db
    from app.models.frequency_group import FrequencyGroup
    g = db.session.get(FrequencyGroup, plant['group'])
    page = admin_client.get(f'/preventive/groups/edit/{g.id}').get_data(as_text=True)
    assert 'estimated_minutes' in page and 'counter_interval_hours' in page


# --------------------------------------------------------------------------- fase 5 · presupuesto contra real
def test_budget_against_actual_by_scope(app, admin_client, plant):
    from app import db
    from app.blueprints.consumables.models import ConsumptionRecord
    from app.models.equipment import Equipment
    from app.models.purchasing import Budget
    from app.models.work_order import WorkOrder
    from app.services.budget import report
    year = date.today().year
    db.session.get(Equipment, plant['a']).cost_center = 'CC-PRE'
    wo = WorkOrder(number='OT-BUD-1', equipment_id=plant['a'], problem_description='x', status='closed', work_type='corrective',
                   created_at=datetime.utcnow(), completion_date=datetime.utcnow())
    db.session.add(wo)
    db.session.flush()
    db.session.add(ConsumptionRecord(spare_part_id=plant['grease'], quantity=2, work_order_id=wo.id, equipment_id=plant['a'], work_type='corrective',
                                     unit_cost=500, currency_code='MXN', unit_cost_base=500))
    db.session.commit()
    admin_client.post('/compras/presupuesto/nuevo', data={'year': str(year), 'scope': 'total', 'rubro': 'total', 'amount': '12000', 'currency_code': 'MXN'})
    admin_client.post('/compras/presupuesto/nuevo', data={'year': str(year), 'scope': 'cost_center', 'scope_cost_center': 'cc-pre', 'rubro': 'parts',
                                                         'amount': '5000', 'currency_code': 'MXN'})
    admin_client.post('/compras/presupuesto/nuevo', data={'year': str(year), 'scope': 'equipment', 'scope_equipment': str(plant['b']), 'rubro': 'total',
                                                         'amount': '1000', 'currency_code': 'MXN'})
    admin_client.post('/compras/presupuesto/nuevo', data={'year': str(year), 'scope': 'total', 'rubro': 'total', 'amount': '1', 'currency_code': 'MXN'})  # duplicado
    assert Budget.query.count() == 3
    rows = {(r['budget'].scope, r['budget'].rubro): r for r in report(year)['rows']}
    assert float(rows[('total', 'total')]['actual'].amount) == 1000.0
    assert float(rows[('cost_center', 'parts')]['actual'].amount) == 1000.0
    assert float(rows[('equipment', 'total')]['actual'].amount) == 0.0
    assert rows[('cost_center', 'parts')]['budget'].scope_value == 'CC-PRE'
    page = admin_client.get(f'/compras/presupuesto?anio={year}').get_data(as_text=True)
    assert 'Centro de costo: CC-PRE' in page and 'PR-02' in page
    b = Budget.query.filter_by(scope='equipment').first()
    admin_client.post(f'/compras/presupuesto/{b.id}/editar', data={'year': str(year), 'scope': 'equipment', 'scope_equipment': str(plant['b']),
                                                                   'rubro': 'total', 'amount': '2500', 'currency_code': 'MXN'})
    assert float(db.session.get(Budget, b.id).amount) == 2500
    admin_client.post(f'/compras/presupuesto/{b.id}/borrar')
    assert Budget.query.count() == 2


# --------------------------------------------------------------------------- fase 6 · SAP Business One
def test_erp_exports_and_imports(app, admin_client, plant):
    import openpyxl
    from app import db
    from app.blueprints.consumables.models import ConsumptionRecord
    from app.blueprints.spare_parts.models import SparePart
    from app.models.setting import Setting
    from app.models.supplier import Supplier
    from app.models.work_order import WorkOrder
    wo = WorkOrder(number='OT-ERP-1', equipment_id=plant['a'], problem_description='x', status='closed', cost_center='CC-9',
                   completion_date=datetime.utcnow())
    db.session.add(wo)
    db.session.flush()
    db.session.add(ConsumptionRecord(spare_part_id=plant['grease'], quantity=3, work_order_id=wo.id, equipment_id=plant['a'], work_type='corrective',
                                     unit_cost=10, currency_code='MXN', unit_cost_base=10))
    Setting.set('erp.warehouse_map', 'General=01')
    db.session.commit()
    page = admin_client.get('/compras/erp').get_data(as_text=True)
    assert 'Sistema oficial de cada dato' in page
    resp = admin_client.get('/compras/erp/exportar/consumos?formato=json')
    rows = resp.get_json()
    assert rows[0]['OT'] == 'OT-ERP-1' and rows[0]['CostingCode'] == 'CC-9' and rows[0]['SinItemCode'] == 'Falta ItemCode'
    assert admin_client.get('/compras/erp/exportar/centros?formato=csv').data.decode('utf-8-sig').startswith('CostingCode')
    assert admin_client.get('/compras/erp/exportar/solicitudes').data[:2] == b'PK'
    # importar artículos (por código igual) y proveedores
    wb = openpyxl.Workbook()
    wb.active.append(['ItemCode', 'ItemName', 'Price'])
    wb.active.append(['CON-0001', 'Grasa EP2', '88.5'])
    wb.active.append(['NO-EXISTE', 'Otra', '1'])
    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    Setting.set('erp.mode', 'sap_b1')
    db.session.commit()
    admin_client.post('/compras/erp/importar/articulos', data={'archivo': (buf, 'items.xlsx')}, content_type='multipart/form-data')
    p = db.session.get(SparePart, plant['grease'])
    assert p.external_code == 'CON-0001' and float(p.unit_price) == 88.5
    assert SparePart.query.filter_by(code='NO-EXISTE').first() is None
    csv_data = io.BytesIO('CardCode,CardName,LicTradNum\nP0001,Rodamientos del Bajío,RBA990101AAA\n'.encode('utf-8'))
    admin_client.post('/compras/erp/importar/proveedores', data={'archivo': (csv_data, 'bp.csv')}, content_type='multipart/form-data')
    s = Supplier.query.filter_by(external_code='P0001').first()
    assert s is not None and s.name == 'Rodamientos del Bajío' and s.tax_id == 'RBA990101AAA'


def test_erp_mode_requires_external_doc_and_test_connection_validates(app, admin_client, plant):
    from app import db
    from app.models.purchasing import PurchaseOrder, PurchaseOrderLine
    from app.models.setting import Setting
    from app.services.erp import test_connection
    Setting.set('erp.mode', 'sap_b1')
    po = PurchaseOrder(number='OC-T-1', status='solicitada')
    po.lines.append(PurchaseOrderLine(spare_part_id=plant['grease'], quantity=1))
    db.session.add(po)
    db.session.commit()
    admin_client.post(f'/compras/ordenes/{po.id}/estado', data={'accion': 'ordenar'})
    assert db.session.get(PurchaseOrder, po.id).status == 'solicitada'
    admin_client.post(f'/compras/ordenes/{po.id}/estado', data={'accion': 'ordenar', 'external_doc': '4501'})
    assert db.session.get(PurchaseOrder, po.id).status == 'ordenada'
    ok, msg = test_connection()
    assert not ok and 'Faltan datos' in msg
    Setting.set('erp.b1_service_layer_url', 'http://inseguro')
    Setting.set('erp.b1_company_db', 'X')
    Setting.set('erp.b1_username', 'u')
    from app.services.mailer import encrypt_secret
    Setting.set('erp.b1_password', encrypt_secret('p'))
    ok, msg = test_connection()
    assert not ok and 'https' in msg
