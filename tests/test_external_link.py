"""Servicios externos ↔ órdenes de trabajo y manejo de monedas."""
from datetime import date, datetime
from decimal import Decimal


def _admin():
    from app.models.user import User
    return User.query.filter_by(username='admin').one()


def _service(code_currency='USD', cost='1000', equipment_id=None, start=date(2026, 11, 2), affects_ram=False):
    from app import db
    from app.blueprints.external_services.models import ExternalService
    from app.blueprints.external_services.services import set_exchange_rate
    service = ExternalService(title=f'Reparación {code_currency}', provider_name='Proveedor SA', cost=Decimal(cost),
                              currency_code=code_currency, start_date=start, equipment_id=equipment_id,
                              created_by_id=_admin().id, status='en_proceso', is_deleted=False,
                              affects_ram=affects_ram)
    service.code = service.generate_code()
    set_exchange_rate(service, start)
    db.session.add(service)
    db.session.commit()
    return service


def _usd_rate(rate='18.5', when=date(2026, 11, 1)):
    from app import db
    from app.models.currency import Currency, ExchangeRate
    usd = Currency.query.filter_by(code='USD').one()
    mxn = Currency.query.filter_by(code='MXN').one()
    db.session.add(ExchangeRate(from_currency_id=usd.id, to_currency_id=mxn.id, rate=Decimal(rate), date=when))
    db.session.commit()


def _order(equipment_id, number='OT-2026-0901'):
    from app import db
    from app.models.work_order import WorkOrder
    order = WorkOrder(number=number, equipment_id=equipment_id, problem_description='Falla', status='open',
                      work_type='corrective', created_by_id=_admin().id, created_at=datetime(2026, 11, 1))
    db.session.add(order)
    db.session.commit()
    return order


def test_link_unlink_convert_revert(app, admin_client, plant):
    from app import db
    from app.blueprints.external_services.models import ExternalService, ExternalServiceHistory
    from app.models.work_order import WorkOrder
    _usd_rate()
    service = _service(equipment_id=plant['a'])
    assert service.base_amount == Decimal('18500')  # tasa del 01/11 aplicada al servicio del 02/11
    order = _order(plant['a'])

    # 1) Vincular a OT existente: la OT no cambia de estado
    resp = admin_client.post(f'/external-services/{service.id}/work-order/link', data={'work_order_number': order.number})
    assert resp.status_code == 302
    service = db.session.get(ExternalService, service.id)
    assert service.work_order_id == order.id and not service.work_order_generated
    assert db.session.get(WorkOrder, order.id).status == 'open'
    page = admin_client.get(f'/work-orders/{order.id}').get_data(as_text=True)
    assert service.code in page and 'Servicios externos' in page and '18,500.00' in page

    # Otro equipo: rechazado
    other = _service(equipment_id=plant['b'])
    admin_client.post(f'/external-services/{other.id}/work-order/link', data={'work_order_number': order.number})
    assert db.session.get(ExternalService, other.id).work_order_id is None

    # 2) Desvincular exige motivo y deja la OT intacta
    admin_client.post(f'/external-services/{service.id}/work-order/unlink', data={'reason': ''})
    assert db.session.get(ExternalService, service.id).work_order_id == order.id
    admin_client.post(f'/external-services/{service.id}/work-order/unlink', data={'reason': 'Se vinculó por error'})
    service = db.session.get(ExternalService, service.id)
    assert service.work_order_id is None and db.session.get(WorkOrder, order.id).status == 'open'
    assert ExternalServiceHistory.query.filter(ExternalServiceHistory.new_value.like('%Se vinculó por error%')).count() == 1

    # 3) Convertir en OT nueva
    admin_client.post(f'/external-services/{service.id}/work-order/convert')
    service = db.session.get(ExternalService, service.id)
    generated = service.work_order
    assert generated.number.startswith('OT-') and service.work_order_generated and generated.status == 'open'
    assert 'US$' in generated.problem_description and service.code in generated.problem_description

    # 4) Revertir conversión sin avance: OT cancelada y servicio libre
    admin_client.post(f'/external-services/{service.id}/work-order/revert', data={'reason': 'Duplicada'})
    service = db.session.get(ExternalService, service.id)
    assert service.work_order_id is None and db.session.get(WorkOrder, generated.id).status == 'cancelled'

    # 5) Con avance no se puede revertir (sólo desvincular)
    admin_client.post(f'/external-services/{service.id}/work-order/convert')
    service = db.session.get(ExternalService, service.id)
    progressed = service.work_order
    progressed.status, progressed.start_date = 'in_progress', datetime.utcnow()
    db.session.commit()
    page = admin_client.get(f'/external-services/{service.id}').get_data(as_text=True)
    assert 'Revertir conversión' not in page and 'Desvincular' in page
    admin_client.post(f'/external-services/{service.id}/work-order/revert', data={'reason': 'x'})
    assert db.session.get(ExternalService, service.id).work_order_id == progressed.id
    assert db.session.get(WorkOrder, progressed.id).status == 'in_progress'


def test_missing_rate_is_never_one_to_one(app, admin_client, plant, monkeypatch):
    from app import db
    from app.blueprints.external_services.models import ExternalService
    import app.utils.currency_utils as cu
    monkeypatch.setattr(cu, 'fetch_and_save_rate', lambda *a, **k: None)  # planta sin internet
    service = _service('EUR', '100', equipment_id=plant['a'])
    assert service.exchange_rate_to_base is None and service.base_amount is None
    page = admin_client.get(f'/external-services/{service.id}').get_data(as_text=True)
    assert 'Falta tasa de cambio EUR' in page and 'sin tasa' in page
    order = _order(plant['a'], 'OT-2026-0902')
    admin_client.post(f'/external-services/{service.id}/work-order/link', data={'work_order_number': order.number})
    page = admin_client.get(f'/work-orders/{order.id}').get_data(as_text=True)
    assert 'sin tasa' in page and 'sin convertir' in page
    # Captura manual de la tasa → se recalcula el monto base
    admin_client.post(f'/external-services/{service.id}/exchange-rate', data={'rate': '20.25'})
    service = db.session.get(ExternalService, service.id)
    assert service.base_amount == Decimal('2025.00') and service.exchange_rate_to_base == Decimal('20.25')
    page = admin_client.get(f'/work-orders/{order.id}').get_data(as_text=True)
    assert '2,025.00' in page and 'sin convertir' not in page


def test_finalize_generates_closed_order_with_safe_folio(app, admin_client, plant):
    from app import db
    from app.blueprints.external_services.models import ExternalService
    _usd_rate()
    service = _service(equipment_id=plant['a'], affects_ram=True)
    service.end_date = date(2026, 11, 4)
    db.session.commit()
    resp = admin_client.post(f'/external-services/{service.id}/finalize', data={'order_action': 'generate_new'})
    assert resp.status_code == 302
    service = db.session.get(ExternalService, service.id)
    assert service.status == 'finalizado' and service.work_order_generated
    order = service.work_order
    assert order.number.startswith('OT-') and order.status == 'closed' and order.downtime_hours == 48
    pdf = admin_client.get(f'/external-services/{service.id}/pdf')
    assert pdf.status_code in (200, 302)


def test_technician_cannot_change_links(app, client, plant):
    from conftest import login
    from app import db
    from app.blueprints.external_services.models import ExternalService
    _usd_rate()
    service = _service(equipment_id=plant['a'])
    order = _order(plant['a'], 'OT-2026-0903')
    login(client, 'tecnico1', 'Tec123!')
    client.post(f'/external-services/{service.id}/work-order/link', data={'work_order_number': order.number})
    assert db.session.get(ExternalService, service.id).work_order_id is None
