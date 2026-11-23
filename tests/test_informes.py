"""Costos en moneda base y reportes informativos en Excel (sólo lectura)."""
import io
from datetime import date, datetime, timedelta
from decimal import Decimal

import openpyxl


def _setup_money(app, plant):
    """Servicio en USD con tasa, servicio en EUR SIN tasa y una OT con horas de paro."""
    from app import db
    from app.blueprints.external_services.models import ExternalService
    from app.models.currency import Currency, ExchangeRate
    from app.models.equipment import Equipment
    from app.models.user import User
    from app.models.work_order import WorkOrder
    admin = User.query.filter_by(username='admin').one()
    usd = Currency.query.filter_by(code='USD').one()
    mxn = Currency.query.filter_by(code='MXN').one()
    db.session.add(ExchangeRate(from_currency_id=usd.id, to_currency_id=mxn.id, rate=Decimal('18.5'),
                                date=date.today() - timedelta(days=1)))
    eq = db.session.get(Equipment, plant['a'])
    eq.downtime_cost = Decimal('1000')
    eq.currency_code = 'MXN'
    db.session.commit()
    s_usd = ExternalService(title='Rebobinado motor', cost=Decimal('100'), currency_code='USD',
                            start_date=date.today(), equipment_id=plant['a'], created_by_id=admin.id,
                            provider_name='Motores SA', status='finalizado')
    s_usd.code = s_usd.generate_code()
    db.session.add(s_usd)
    db.session.commit()
    s_eur = ExternalService(title='Calibración', cost=Decimal('50'), currency_code='EUR', start_date=date.today(),
                            equipment_id=plant['a'], created_by_id=admin.id, provider_name='Euro Cal',
                            status='finalizado')
    s_eur.code = s_eur.generate_code()
    db.session.add(s_eur)
    order = WorkOrder(number='OT-T-0001', equipment_id=plant['a'], problem_description='Falla de prueba',
                      created_by_id=admin.id, status='closed', work_type='corrective', downtime_hours=2,
                      start_date=datetime.utcnow(), completion_date=datetime.utcnow())
    db.session.add(order)
    db.session.commit()
    return s_usd, s_eur, order


def test_costs_use_rate_and_never_sum_without_rate(app, plant):
    from app.services.costs import order_cost, period_costs, ram_external_services
    from app.services.money import convert
    s_usd, s_eur, order = _setup_money(app, plant)
    conv = convert(100, 'USD', 'MXN')
    assert conv.ok and conv.amount == Decimal('1850.00') and conv.method == 'direct'
    eur = convert(50, 'EUR', 'MXN')
    assert not eur.ok and eur.method == 'missing'  # nunca 1:1
    summary = period_costs(date.today() - timedelta(days=5), date.today())
    assert summary.by_rubro['external'].amount == Decimal('1850.00')
    assert (Decimal('50'), 'EUR') in [(v, c) for v, c, _ in summary.total.missing]
    assert summary.by_rubro['downtime'].amount == Decimal('2000.00')
    assert summary.total.amount == Decimal('3850.00')
    oc = order_cost(order)
    assert oc.totals['downtime'].amount == Decimal('2000.00')
    ram = ram_external_services(plant['a'], 'MXN')
    assert ram['total_cost'] == 1850.0
    assert 'sin convertir' in ram['missing_note'] and '50' in ram['missing_note']


def test_ram_financial_summary_single_currency(app, plant):
    from app.services.ram_ai_context import get_financial_summary_optimized, get_full_equipment_context
    _setup_money(app, plant)
    fin = get_financial_summary_optimized(plant['a'], 'MXN')
    assert fin['grand_total'] == 3850.0 and fin['currency_code'] == 'MXN'
    assert fin['missing_notes']
    assert get_full_equipment_context(plant['a'], 'MXN')


def test_stored_rate_one_for_foreign_currency_is_ignored(app, plant):
    """La tasa 1 histórica (valor ficticio antiguo) no se usa para monedas distintas a la base."""
    from app.services.money import to_base
    s_usd, _, _ = _setup_money(app, plant)
    conv = to_base(100, 'USD', on_date=date.today(), stored_rate=Decimal('1'))
    assert conv.amount == Decimal('1850.00') and conv.method == 'direct'
    stored = to_base(100, 'USD', on_date=date.today(), stored_rate=Decimal('17.25'))
    assert stored.amount == Decimal('1725.00') and stored.method == 'stored'


def test_consumption_records_store_currency_and_base_cost(app, admin_client, plant):
    from app import db
    from app.blueprints.consumables.models import ConsumptionRecord
    from app.blueprints.spare_parts.models import SparePart
    part = db.session.get(SparePart, plant['grease'])
    part.unit_price = Decimal('10')
    part.currency_code = 'USD'
    db.session.commit()
    _setup_money(app, plant)
    admin_client.post(f"/preventive/execute-group/{plant['group']}/{plant['a']}", data={
        'completed_activities': [str(plant['activity'])], f"consumed_qty_{plant['grease']}": '2'})
    rec = ConsumptionRecord.query.one()
    assert rec.currency_code == 'USD' and rec.unit_cost_base == Decimal('185.0000')
    page = admin_client.get('/consumables/report?group_by=part').get_data(as_text=True)
    assert '370' in page


def test_all_reports_download_protected_xlsx(app, admin_client, plant):
    from app.blueprints.informes.reports import REPORTS
    _setup_money(app, plant)
    assert admin_client.get('/informes/').status_code == 200
    for key in REPORTS:
        resp = admin_client.get(f'/informes/{key}.xlsx?preset=year')
        assert resp.status_code == 200, key
        assert resp.data[:2] == b'PK', key
        wb = openpyxl.load_workbook(io.BytesIO(resp.data))
        assert wb.security is not None and wb.security.lockStructure, key
        for ws in wb.worksheets:
            assert ws.protection.sheet, (key, ws.title)
    # el reporte de costos muestra la conversión y la advertencia del monto sin tasa
    resp = admin_client.get('/informes/costos.xlsx?preset=year')
    wb = openpyxl.load_workbook(io.BytesIO(resp.data))
    text = ' '.join(str(c.value) for ws in wb.worksheets for row in ws.iter_rows() for c in row if c.value is not None)
    assert 'SIN tasa' in text and 'EUR' in text and '1850' in text
    assert b'readOnlyRecommended' in __import__('zipfile').ZipFile(io.BytesIO(resp.data)).read('xl/workbook.xml')
