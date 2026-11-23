"""Flujos de trabajo tipo SAP: estrategias de liberación, aprobación por niveles y estatus."""
from datetime import date, datetime
from decimal import Decimal

from conftest import login


def _user(username, role, password='Clave1234'):
    from app import db
    from app.models.user import User
    user = User(username=username, email=f'{username}@test.local', role=role, is_active=True)
    user.set_password(password)
    db.session.add(user)
    db.session.commit()
    return user


def _definition(doc_type):
    from app.blueprints.workflows import engine
    from app.blueprints.workflows.models import WorkflowDefinition
    engine.seed_examples()
    return WorkflowDefinition.query.filter_by(doc_type=doc_type).one()


def _switch(client, username, password):
    from flask import g
    client.get('/auth/logout')
    g.pop('_sami_profiles', None)
    g.pop('_sami_perms', None)
    assert login(client, username, password).status_code == 302


def test_external_service_release_strategy(app, admin_client):
    from app import db
    from app.blueprints.external_services.models import ExternalService
    from app.blueprints.external_services.services import set_exchange_rate
    from app.blueprints.workflows import engine
    from app.blueprints.workflows.models import WorkflowInstance
    from app.models.currency import Currency, ExchangeRate
    from app.models.user import User

    usd = Currency.query.filter_by(code='USD').one()
    mxn = Currency.query.filter_by(code='MXN').one()
    db.session.add(ExchangeRate(from_currency_id=usd.id, to_currency_id=mxn.id, rate=Decimal('18.5'),
                                date=date(2026, 11, 1)))
    db.session.commit()
    _user('sup1', 'supervisor')

    defn = _definition('external_service')
    assert not defn.is_active and len(defn.steps) == 2
    assert admin_client.post(f'/workflows/definitions/{defn.id}/toggle').status_code == 302

    admin = User.query.filter_by(username='admin').one()
    small = ExternalService(title='Calibración', provider_name='Prov', cost=Decimal('500'), currency_code='USD',
                            start_date=date(2026, 11, 2), created_by_id=admin.id, status='en_proceso', is_deleted=False)
    small.code = small.generate_code()
    set_exchange_rate(small, small.start_date)
    db.session.add(small)
    db.session.commit()
    assert engine.start_if_required('external_service', small, admin) is None   # US$500 = $9,250 < $20,000

    service = ExternalService(title='Reparación mayor', provider_name='Prov', cost=Decimal('2000'), currency_code='USD',
                              start_date=date(2026, 11, 2), created_by_id=admin.id, status='en_proceso', is_deleted=False)
    service.code = service.generate_code()
    set_exchange_rate(service, service.start_date)
    db.session.add(service)
    db.session.commit()
    inst = engine.start_if_required('external_service', service, admin)       # US$2,000 = $37,000
    assert inst and inst.state == 'pending' and inst.amount_base == Decimal('37000.00')
    assert engine.system_status('external_service', service) == (['CRTD'], ['PEND.APROB'])

    # Finalizar bloqueado mientras esté pendiente
    resp = admin_client.get(f'/external-services/{service.id}/finalize')
    assert resp.status_code == 302 and f'/external-services/{service.id}' in resp.headers['Location']
    assert admin_client.post(f'/external-services/{service.id}/work-order/convert').status_code == 302
    assert db.session.get(ExternalService, service.id).work_order_id is None

    # Técnico: sin permiso de aprobar
    _switch(admin_client, 'tecnico1', 'Tec123!')
    assert admin_client.post(f'/workflows/{inst.id}/decision', data={'decision': 'approve'}).status_code == 403
    assert db.session.get(WorkflowInstance, inst.id).current_level == 1

    # Supervisor: nivel 1 → pasa a nivel 2; rechazar sin motivo no procede
    _switch(admin_client, 'sup1', 'Clave1234')
    page = admin_client.get('/workflows/inbox').get_data(as_text=True)
    assert 'Reparación mayor' in page
    admin_client.post(f'/workflows/{inst.id}/decision', data={'decision': 'reject', 'comment': ''})
    assert db.session.get(WorkflowInstance, inst.id).state == 'pending'
    admin_client.post(f'/workflows/{inst.id}/decision', data={'decision': 'approve', 'comment': 'OK'})
    inst = db.session.get(WorkflowInstance, inst.id)
    assert inst.state == 'pending' and inst.current_level == 2
    admin_client.post(f'/workflows/{inst.id}/decision', data={'decision': 'approve'})   # no es nivel 2
    assert db.session.get(WorkflowInstance, inst.id).current_level == 2

    # Admin: nivel 2 → aprobado; ya puede finalizar
    _switch(admin_client, 'admin', 'Admin123!')
    admin_client.post(f'/workflows/{inst.id}/decision', data={'decision': 'approve'})
    inst = db.session.get(WorkflowInstance, inst.id)
    assert inst.state == 'approved'
    service = db.session.get(ExternalService, service.id)
    system, user = engine.system_status('external_service', service)
    assert 'APRB' in system and user == ['APROB']
    assert admin_client.get(f'/external-services/{service.id}/finalize').status_code == 200
    assert [a.action for a in inst.actions] == ['start', 'approve', 'approve']

    # Aumento de monto tras la aprobación: se exige liberar de nuevo
    service.cost = Decimal('3000')
    set_exchange_rate(service, service.start_date)
    db.session.commit()
    again = engine.start_if_required('external_service', service, admin)
    assert again and again.id != inst.id and again.state == 'pending'

    for url in ('/workflows/inbox', '/workflows/documents', '/workflows/definitions',
                f'/workflows/definitions/{defn.id}', f'/workflows/instance/{inst.id}',
                f'/external-services/{service.id}'):
        assert admin_client.get(url).status_code == 200, url


def test_high_priority_work_order_needs_release(app, admin_client, plant):
    from app import db
    from app.blueprints.workflows import engine
    from app.blueprints.workflows.models import WorkflowInstance
    from app.models.equipment import Equipment
    from app.models.user import User
    from app.models.work_order import WorkOrder
    _user('sup2', 'supervisor')
    eq = db.session.get(Equipment, plant['a'])
    eq.criticality = 'A'
    db.session.commit()
    defn = _definition('work_order')
    admin_client.post(f'/workflows/definitions/{defn.id}/toggle')

    resp = admin_client.post('/work-orders/create', data={'work_type': 'corrective', 'equipment_option': 'existing',
                                                          'equipment_id': str(plant['a']),
                                                          'problem_description': 'Fuga hidráulica'})
    assert resp.status_code == 302
    order = WorkOrder.query.filter_by(problem_description='Fuga hidráulica').one()
    inst = WorkflowInstance.query.filter_by(doc_type='work_order', doc_id=order.id).one()
    assert inst.state == 'pending'
    assert engine.system_status('work_order', order) == (['CRTD'], ['PEND.APROB'])
    page = admin_client.get(f'/work-orders/{order.id}').get_data(as_text=True)
    assert 'PEND.APROB' in page and 'CRTD' in page

    admin = User.query.filter_by(username='admin').one()
    order.status, order.assigned_to_id = 'assigned', admin.id
    db.session.commit()
    admin_client.post(f'/work-orders/{order.id}/start')
    assert db.session.get(WorkOrder, order.id).status == 'assigned'          # bloqueada: sin liberar

    _switch(admin_client, 'sup2', 'Clave1234')
    admin_client.post(f'/workflows/{inst.id}/decision', data={'decision': 'approve'})
    assert db.session.get(WorkflowInstance, inst.id).state == 'approved'
    order = db.session.get(WorkOrder, order.id)
    assert engine.system_status('work_order', order) == (['REL'], ['APROB'])

    _switch(admin_client, 'admin', 'Admin123!')
    admin_client.post(f'/work-orders/{order.id}/start')
    order = db.session.get(WorkOrder, order.id)
    assert order.status == 'in_progress'
    assert engine.system_status('work_order', order)[0] == ['REL', 'INPR']

    # OT de equipo de criticidad baja: no requiere liberación
    eq_b = db.session.get(Equipment, plant['b'])
    eq_b.criticality = 'C'
    db.session.commit()
    admin_client.post('/work-orders/create', data={'work_type': 'corrective', 'equipment_option': 'existing',
                                                   'equipment_id': str(plant['b']), 'problem_description': 'Ruido leve'})
    low = WorkOrder.query.filter_by(problem_description='Ruido leve').one()
    assert engine.latest_instance('work_order', low.id) is None
    assert engine.system_status('work_order', low) == (['REL'], [])


def test_rejection_and_restart(app, admin_client, plant):
    from app import db
    from app.blueprints.workflows import engine
    from app.blueprints.workflows.models import WorkflowInstance
    from app.models.equipment import Equipment
    from app.models.work_order import WorkOrder
    eq = db.session.get(Equipment, plant['a'])
    eq.criticality = 'A'
    db.session.commit()
    defn = _definition('work_order')
    admin_client.post(f'/workflows/definitions/{defn.id}/toggle')
    admin_client.post('/work-orders/create', data={'work_type': 'corrective', 'equipment_option': 'existing',
                                                   'equipment_id': str(plant['a']), 'problem_description': 'Motor caliente'})
    order = WorkOrder.query.filter_by(problem_description='Motor caliente').one()
    inst = engine.latest_instance('work_order', order.id)
    admin_client.post(f'/workflows/{inst.id}/decision', data={'decision': 'reject', 'comment': 'Falta diagnóstico'})
    inst = db.session.get(WorkflowInstance, inst.id)
    assert inst.state == 'rejected'
    assert engine.system_status('work_order', order) == (['CRTD'], ['RECHAZ'])
    assert not engine.can_proceed('work_order', order)
    admin_client.post(f'/workflows/restart-approve/work_order/{order.id}')
    new = engine.latest_instance('work_order', order.id)
    assert new.id != inst.id and new.state == 'pending'
    assert db.session.get(WorkflowInstance, inst.id).state == 'cancelled'
