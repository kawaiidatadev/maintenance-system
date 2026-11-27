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
