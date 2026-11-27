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
