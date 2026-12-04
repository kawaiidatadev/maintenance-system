"""2.20: todo documento con código y ligado a su origen; flujo de documentos y mapa del proceso; OT correctiva por
hallazgo en un preventivo; costo por tipo de OT."""
import re
from datetime import datetime

import pytest

YEAR = datetime.now().year


def _wo(number, work_type='corrective', status='open', equipment_id=None, **kw):
    from app import db
    from app.models.work_order import WorkOrder
    o = WorkOrder(number=number, work_type=work_type, status=status, problem_description=kw.pop('desc', 'Falla'),
                  created_by_id=1, equipment_id=equipment_id, **kw)
    db.session.add(o)
    db.session.commit()
    return o


def _stop(status='CONFIRMED', **kw):
    from app import db
    from app.blueprints.line_stops.models import LineStop, LineStopStatus
    s = LineStop(area='Línea 3', started_by_id=1, initial_comment='Se detuvo la banda', status=LineStopStatus[status], **kw)
    db.session.add(s)
    db.session.commit()
    return s


def test_documents_get_automatic_numbers(app, plant):
    from app import db
    from app.blueprints.safety.models import SafetyLockout
    from app.blueprints.spare_parts.models import SparePartMovement
    from app.blueprints.spare_parts.reservations import MaterialReservation
    stop = _stop()
    assert stop.number == f'PL-{YEAR}-0001'
    assert _stop().number == f'PL-{YEAR}-0002'
    wo = _wo('OT-X-1')
    lk = SafetyLockout(context_type='work_order', context_key=str(wo.id), user_id=1, work_order_id=wo.id)
    res = MaterialReservation(spare_part_id=plant['grease'], work_order_id=wo.id, quantity=1)
    m1 = SparePartMovement(spare_part_id=plant['grease'], movement_type='out', quantity=1, work_order_id=wo.id)
    m2 = SparePartMovement(spare_part_id=plant['grease'], movement_type='out', quantity=2, work_order_id=wo.id)
    db.session.add_all([lk, res, m1, m2])
    db.session.commit()
    assert lk.number == f'BLQ-{YEAR}-0001' and res.number == f'RES-{YEAR}-0001'
    assert {m1.number, m2.number} == {f'MOV-{YEAR}-00001', f'MOV-{YEAR}-00002'}   # mismo guardado, folios distintos


def test_purchase_receipt_is_linked_to_its_order(app, plant):
    from app import db
    from app.blueprints.spare_parts.models import SparePartMovement
    from app.models.purchasing import PurchaseOrder
    po = PurchaseOrder(number=f'OC-{YEAR}-0001', status='ordenada')
    db.session.add(po)
    db.session.commit()
    mv = SparePartMovement(spare_part_id=plant['grease'], movement_type='in', quantity=4, reference_number=po.number)
    db.session.add(mv)
    db.session.commit()
    assert mv.purchase_order_id == po.id


def test_backfill_numbers_old_records_by_their_year(app, plant):
    from app import db
    from app.blueprints.line_stops.models import LineStop
    from app.core.doc_numbers import backfill
    old = _stop(started_at=datetime(2024, 5, 1))
    new = _stop()
    db.session.execute(db.text('UPDATE line_stops SET number = NULL'))
    db.session.commit()
    done = backfill(make_backup=False)
    assert done.get('line_stop') == 2
    db.session.expire_all()
    assert db.session.get(LineStop, old.id).number == 'PL-2024-0001'
    assert db.session.get(LineStop, new.id).number == f'PL-{YEAR}-0001'
    assert backfill(make_backup=False) == {}          # idempotente: nunca cambia un folio asignado


def test_finding_in_preventive_opens_linked_corrective(app, admin_client, plant):
    from app.models.work_order import WorkOrder
    pre = _wo(f'PRE-{YEAR}-0001', work_type='preventive', status='in_progress', equipment_id=plant['a'])
    html = admin_client.get(f'/work-orders/{pre.id}').get_data(as_text=True)
    assert 'Abrir OT correctiva' in html and 'name="finding_description"' in html
    resp = admin_client.post(f'/work-orders/{pre.id}/finding', data={'finding_description': 'Rodamiento con ruido',
                                                                      'finding_priority': 'P2'})
    assert resp.status_code == 302
    child = WorkOrder.query.filter(WorkOrder.origin_work_order_id == pre.id).one()
    assert child.work_type == 'corrective' and child.equipment_id == plant['a'] and child.priority_level == 'P2'
    assert pre.number in child.problem_description
    # el flujo de la OT nueva muestra el preventivo como origen y el del preventivo la muestra como derivada
    html = admin_client.get(f'/work-orders/{child.id}').get_data(as_text=True)
    assert 'Flujo de documentos' in html and pre.number in html and 'Aquí se encontró la falla' in html
    html = admin_client.get(f'/work-orders/{pre.id}').get_data(as_text=True)
    assert child.number in html and 'Falla encontrada en esta OT' in html


def test_finding_needs_description(app, admin_client, plant):
    from app.models.work_order import WorkOrder
    pre = _wo('PRE-T-2', work_type='preventive', status='in_progress', equipment_id=plant['a'])
    admin_client.post(f'/work-orders/{pre.id}/finding', data={'finding_description': ''})
    assert WorkOrder.query.count() == 1


def test_line_stop_generates_and_links_work_order(app, admin_client):
    from app import db
    from app.blueprints.line_stops.models import LineStop
    stop = _stop(status='RESOLVED', downtime_hours=1.5)
    html = admin_client.get(f'/line-stops/{stop.id}').get_data(as_text=True)
    assert stop.number in html and 'Generar OT correctiva' in html and 'Flujo de documentos' in html
    admin_client.post(f'/line-stops/{stop.id}/work-order')
    db.session.expire_all()
    stop = db.session.get(LineStop, stop.id)
    assert stop.work_order is not None and stop.work_order.downtime_hours == 1.5
    assert stop.number in stop.work_order.problem_description
    html = admin_client.get(f'/work-orders/{stop.work_order_id}').get_data(as_text=True)
    assert stop.number in html                       # el paro aparece como origen en el flujo de la OT
    # ligar uno que ya tiene OT avisa y no cambia nada
    admin_client.post(f'/line-stops/{stop.id}/work-order')
    assert LineStop.query.get(stop.id).work_order_id == stop.work_order_id


def test_line_stop_links_existing_order_by_folio(app, admin_client):
    stop = _stop()
    wo = _wo('OT-2026-0777')
    admin_client.post(f'/line-stops/{stop.id}/work-order', data={'work_order_number': 'ot-2026-0777'})
    from app import db
    from app.blueprints.line_stops.models import LineStop
    db.session.expire_all()
    assert db.session.get(LineStop, stop.id).work_order_id == wo.id


def test_flow_stages_pending_and_ending(app, plant):
    from app import db
    from app.blueprints.incidents.models import Incident
    from app.blueprints.spare_parts.reservations import MaterialReservation
    from app.core.doc_flow import build
    wo = _wo('OT-F-1', status='assigned', equipment_id=plant['a'])
    inc = Incident(number='INC-F-1', title='Fuga', status='converted', reported_by_id=1, work_order_id=wo.id)
    db.session.add_all([inc, MaterialReservation(spare_part_id=plant['grease'], work_order_id=wo.id, quantity=2)])
    db.session.commit()
    f = build('work_order', wo)
    assert [s.key for s in f.stages] == ['origen', 'ot', 'recursos', 'ejecucion', 'cierre', 'costo']
    assert [d.code for d in f.stage('origen').docs] == ['INC-F-1']
    assert f.stage('recursos').state == 'current' and f.where == 'recursos'
    texts = ' '.join(t for t, _ in f.pending)
    assert 'Iniciar el trabajo' in texts and 'RES-' in texts
    assert 'Terminará' in f.ending and not f.finished
    # desde el aviso se ve la misma cadena con el aviso marcado
    g = build('incident', inc)
    assert g.root.id == wo.id and any(d.focus for d in g.stage('origen').docs)
    wo.status = 'closed'
    db.session.commit()
    h = build('work_order', wo)
    assert h.finished and h.where == 'costo' and h.ending.startswith('Terminó')


def test_incident_without_order_shows_what_is_missing(app):
    from app import db
    from app.blueprints.incidents.models import Incident
    from app.core.doc_flow import build
    inc = Incident(number='INC-F-2', title='Ruido', status='new', reported_by_id=1)
    db.session.add(inc)
    db.session.commit()
    f = build('incident', inc)
    assert f.root is None and f.where == 'ot' and f.stage('ot').state == 'current'
    assert 'convierte en OT' in f.ending


def test_views_show_document_flow(app, admin_client, plant):
    from app import db
    from app.models.purchasing import PurchaseOrder
    wo = _wo('OT-V-1', equipment_id=plant['a'])
    po = PurchaseOrder(number='OC-V-1', status='solicitada', work_order_id=wo.id)
    db.session.add(po)
    db.session.commit()
    for url in (f'/work-orders/{wo.id}', f'/compras/ordenes/{po.id}'):
        resp = admin_client.get(url)
        assert resp.status_code == 200, url
        html = resp.get_data(as_text=True)
        assert 'Flujo de documentos' in html and 'Mapa del proceso' in html, url
        assert 'OC-V-1' in html and 'OT-V-1' in html, url


def test_search_by_code(app, admin_client):
    wo = _wo('OT-S-1')
    resp = admin_client.get('/processes/documentos?codigo=ot-s-1')
    assert resp.status_code == 302 and f'/processes/documentos/work_order/{wo.id}' in resp.headers['Location']
    html = admin_client.get(resp.headers['Location']).get_data(as_text=True)
    assert 'Este documento' in html and 'OT-S-1' in html
    html = admin_client.get('/processes/documentos?codigo=NADA-1', follow_redirects=True).get_data(as_text=True)
    assert 'No hay ningún documento' in html
    html = admin_client.get('/processes/documentos').get_data(as_text=True)
    assert 'PL-' in html and 'BLQ-' in html and 'MOV-' in html
    assert admin_client.get('/processes/documentos/nada/1').status_code == 404


def test_cost_comparison_by_work_type(app, plant):
    from app import db
    from app.models.equipment import Equipment
    from app.services.costs import period_costs, type_comparison
    eq = db.session.get(Equipment, plant['a'])
    eq.downtime_cost = 1000
    db.session.commit()
    _wo('OT-C-1', status='closed', equipment_id=eq.id, downtime_hours=2, labor_hours=3)
    _wo('PRE-C-1', work_type='preventive', status='closed', equipment_id=eq.id, labor_hours=1)
    rows = {r['type']: r for r in type_comparison(period_costs())}
    assert rows['corrective']['orders'] == 1 and rows['preventive']['orders'] == 1
    assert rows['corrective']['downtime'] == 2000 and rows['preventive']['downtime'] == 0
    assert rows['corrective']['avg'] > rows['preventive']['avg']
    assert rows['corrective']['hours'] == 3


def test_codes_for_new_kinds_are_known(app):
    from app.core.record_codes import AUTO_NUMBERED, SPECS
    for kind in AUTO_NUMBERED:
        assert kind in SPECS and SPECS[kind].field == 'number'
        assert re.match(r'^[A-Z]+-\d{4}-$', SPECS[kind].prefix({}))


def test_type_costs_page_and_practice_guide(app, admin_client, plant):
    _wo('OT-P-1', status='closed', equipment_id=plant['a'], downtime_hours=1)
    html = admin_client.get('/processes/preventivo-vs-correctivo?desde=2000-01-01').get_data(as_text=True)
    assert 'Correctivo' in html and 'por OT' in html and 'Cuesta lo mismo' in html
    from flask import url_for
    with app.test_request_context():
        urls = [url_for('preventive.how_it_works'), url_for('metodo.index')]
    for url in urls:
        resp = admin_client.get(url)
        assert resp.status_code == 200, url
        assert 'Es correcto generar OT de mantenimiento preventivo' in resp.get_data(as_text=True), url


def test_guide_does_not_name_external_authors():
    import os
    root = os.path.join(os.path.dirname(__file__), '..', 'app', 'templates')
    text = open(os.path.join(root, '_maintenance_practice.html'), encoding='utf-8').read().lower()
    for word in ('garcía garrido', 'garcia garrido', 'renovetec', 'libro cap'):
        assert word not in text
