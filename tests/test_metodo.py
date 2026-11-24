"""Gestión integral: diagramas de decisión, prioridad asignada, análisis de fallos, ventanas e indicadores."""
from datetime import datetime, timedelta

import pytest


def _admin():
    from app.models.user import User
    return User.query.filter_by(username='admin').first()


def _order(equipment_id, number, **kw):
    from app import db
    from app.models.work_order import WorkOrder
    data = dict(number=number, equipment_id=equipment_id, problem_description='No arranca el motor', status='open',
                work_type='corrective', created_by_id=_admin().id, created_at=datetime.utcnow() - timedelta(days=2))
    data.update(kw)
    order = WorkOrder(**data)
    db.session.add(order)
    db.session.commit()
    return order


def test_every_tree_is_consistent():
    from app.blueprints.metodo.trees import TREES
    for tree in TREES:
        ids = set(tree['by_id'])
        assert tree['start'] in ids
        for node in tree['nodes']:
            targets = []
            if node['type'] == 'question':
                targets = [node['yes'], node['no']]
            elif node['type'] == 'choice':
                targets = [o['next'] for o in node['options']]
            elif node['type'] == 'switch_max':
                targets = list(node['cases'].values())
            elif node.get('next'):
                targets = [node['next']]
            for t in targets:
                assert t in ids, (tree['key'], node['id'], t)
        assert any(n['type'] == 'end' for n in tree['nodes']), tree['key']


def test_walk_priority_levels():
    from app.blueprints.metodo.trees import TREE_BY_KEY, walk
    tree = TREE_BY_KEY['prioridad']
    assert walk(tree, {'q_seg': 'yes', 'q_inm': 'yes'})['assign']['priority_level'] == 'P0'
    assert walk(tree, {'q_seg': 'no', 'q_prod': 'yes'})['assign']['priority_level'] == 'P1'
    r = walk(tree, {'q_seg': 'no', 'q_prod': 'no', 'q_reserva': 'no', 'q_parar': 'yes', 'q_fecha': 'no'})
    assert r['assign']['priority_level'] == 'P4'
    r = walk(tree, {'q_seg': 'no', 'q_prod': 'no', 'q_reserva': 'no', 'q_parar': 'no', 'q_seguir': 'yes'})
    assert r['assign']['priority_level'] == 'SEG'
    pending = walk(tree, {'q_seg': 'no'})
    assert pending['end'] is None and pending['pending'] == 'q_prod'


def test_equipment_analysis_applies_criticality_and_model(app, admin_client, plant):
    from app import db
    from app.models.equipment import Equipment
    answers = {'seg': 'C', 'prod': 'B', 'cal': 'C', 'mto': 'C', 'q_parada': 'no', 'q_repar': 'yes',
               'prog': 'media', 'q_legal': 'yes', 'q_sub': 'no'}
    resp = admin_client.post('/metodo/diagrama/analisis_equipo/aplicar',
                             json={'answers': answers, 'record_type': 'equipment', 'record_id': plant['a']})
    assert resp.status_code == 200 and resp.get_json()['ok'], resp.get_data(as_text=True)
    eq = db.session.get(Equipment, plant['a'])
    assert eq.criticality == 'B' and eq.maintenance_model == 'sistematico'
    assert eq.has_legal_maintenance is True and eq.has_subcontracted is False
    assert eq.production_score == 3 and eq.repair_cost_level == 'Alto' and eq.availability_level == 'Media'
    assert 'Diagrama de decisión' in eq.model_justification
    page = admin_client.get(f'/equipment/{plant["a"]}').get_data(as_text=True)
    assert 'Gestión integral' in page and 'Sistemático' in page


def test_incomplete_answers_rejected(app, admin_client, plant):
    resp = admin_client.post('/metodo/diagrama/analisis_equipo/aplicar',
                             json={'answers': {'seg': 'A'}, 'record_type': 'equipment', 'record_id': plant['a']})
    assert resp.status_code == 400


def test_priority_on_incident_propagates_and_sets_due(app, admin_client, plant):
    from app import db
    from app.blueprints.incidents.models import Incident
    order = _order(plant['a'], 'OT-2026-0700')
    inc = Incident(number='INC-2026-0700', title='Fuga', priority='critical', reported_by_id=_admin().id,
                   equipment_id=plant['a'], work_order_id=order.id, status='converted', safety_risk=False,
                   affects_production=True)
    db.session.add(inc)
    db.session.commit()
    page = admin_client.get(f'/metodo/diagrama/prioridad?tipo=incident&id={inc.id}').get_data(as_text=True)
    assert 'Sugerido por el sistema' not in page or 'q_prod' in page  # sugerencias viajan en JSON
    assert '"q_prod": ["yes"' in page
    resp = admin_client.post('/metodo/diagrama/prioridad/aplicar',
                             json={'answers': {'q_seg': 'no', 'q_prod': 'yes'}, 'record_type': 'incident',
                                   'record_id': inc.id})
    assert resp.get_json()['ok']
    db.session.refresh(order)
    db.session.refresh(inc)
    assert inc.priority_level == 'P1' and order.priority_level == 'P1'
    assert order.priority_estimated == 'critical'          # la estimación del solicitante se conserva aparte
    assert order.priority_due_at is not None
    board = admin_client.get('/metodo/prioridades').get_data(as_text=True)
    assert 'OT-2026-0700' in board
    view = admin_client.get(f'/work-orders/{order.id}').get_data(as_text=True)
    assert 'P1 · Urgente' in view


def test_failure_analysis_flow(app, admin_client, plant):
    from app import db
    from app.blueprints.metodo.models import DiagnosticEntry, FailureAnalysis
    for i in range(3):
        _order(plant['a'], f'OT-2026-071{i}', status='closed', completion_date=datetime.utcnow(), downtime_hours=1)
    target = _order(plant['a'], 'OT-2026-0719', status='closed', completion_date=datetime.utcnow(),
                    downtime_hours=6, work_performed='Cambio de rodamiento')
    from app.blueprints.metodo.services import analysis_suggested
    reasons = analysis_suggested(target)
    assert reasons and any('correctivos' in r for r in reasons) and any('paro' in r for r in reasons)
    resp = admin_client.post('/metodo/diagrama/necesidad_analisis/aplicar',
                             json={'answers': {'q_seg': 'no', 'q_rep': 'yes'}, 'record_type': 'work_order',
                                   'record_id': target.id})
    data = resp.get_json()
    assert data['ok'] and data['redirect'].endswith(f'/metodo/analisis/ot/{target.id}')
    analysis = FailureAnalysis.query.filter_by(work_order_id=target.id).one()
    assert 'OT-2026-0710' in analysis.failure_history
    # Diagrama de causa agrega causa y medida
    admin_client.post('/metodo/diagrama/causa_fallo/aplicar',
                      json={'answers': {'q_ext': 'no', 'q_op': 'no', 'q_mto': 'no', 'mat': 'desgaste'},
                            'record_type': 'work_order', 'record_id': target.id})
    db.session.refresh(analysis)
    db.session.refresh(target)
    assert target.cause_category == 'material' and target.failure_mechanism == 'desgaste'
    assert 'material' in analysis.causes and analysis.measures
    # No se cierra sin medidas... ya tiene una: cerrar y pasar a ayuda al diagnóstico
    resp = admin_client.post(f'/metodo/analisis/ot/{target.id}/cerrar', data={'to_diagnostics': '1'})
    assert resp.status_code == 302
    db.session.refresh(analysis)
    assert analysis.status == 'closed'
    entry = DiagnosticEntry.query.filter_by(source_work_order_id=target.id).one()
    assert entry.solution == 'Cambio de rodamiento'
    assert 'No arranca' in admin_client.get('/metodo/ayuda-diagnostico').get_data(as_text=True)


def test_spare_part_classification(app, admin_client, plant):
    from app import db
    from app.blueprints.spare_parts.models import SparePart
    answers = {'rol': 'desgaste', 'apr': 'fabricante', 'q_crit': 'yes', 'q_hist': 'no', 'q_prev': 'no',
               'q_prov': 'no', 'q_igual': 'no'}
    resp = admin_client.post('/metodo/diagrama/repuesto/aplicar',
                             json={'answers': answers, 'record_type': 'spare_part', 'record_id': plant['grease']})
    assert resp.get_json()['ok']
    part = db.session.get(SparePart, plant['grease'])
    assert part.stock_class == 'A' and part.part_role == 'desgaste' and part.supply_type == 'fabricante'


def test_windows_flow_and_map_state(app, admin_client, plant):
    from app import db
    from app.models.work_order import WorkOrder
    order = _order(plant['b'], 'OT-2026-0730', priority_level='P4', pending_reason='parada')
    admin_client.post('/metodo/ventanas/nueva', data={'title': 'Parada prensa', 'starts_at': '2026-12-05T08:00',
                                                      'equipment_id': plant['b']})
    page = admin_client.get('/metodo/ventanas').get_data(as_text=True)
    assert 'Parada prensa' in page and 'OT-2026-0730' in page
    from app.blueprints.metodo.models import MaintenanceWindow
    window = MaintenanceWindow.query.one()
    admin_client.post(f'/metodo/ventanas/{window.id}/agregar', data={'order_ids': [order.id]})
    db.session.refresh(order)
    assert order.maintenance_window_id == window.id and order.priority_due_at == window.starts_at
    map_page = admin_client.get(f'/metodo/diagrama/flujo_ot?tipo=work_order&id={order.id}').get_data(as_text=True)
    assert '"current": "plan"' in map_page and '"ventana"' in map_page


@pytest.mark.parametrize('url', ['/metodo/', '/metodo/diagramas', '/metodo/indicadores', '/metodo/analisis',
                                 '/metodo/diagrama/estrategia_fallo', '/metodo/diagrama/flujo_ot',
                                 '/metodo/indicadores?mes=2026-01'])
def test_pages_render(app, admin_client, plant, url):
    _order(plant['a'], 'OT-2026-0790', status='closed', completion_date=datetime.utcnow(), downtime_hours=2,
           start_date=datetime.utcnow() - timedelta(hours=3), priority_level='P0')
    resp = admin_client.get(url)
    assert resp.status_code == 200, resp.get_data(as_text=True)[:800]


def test_kpis_math(app, plant):
    from app.blueprints.metodo.services import kpis, month_range
    from app.models.equipment import Equipment
    from app import db
    for eq_id in (plant['a'], plant['b']):
        db.session.get(Equipment, eq_id).criticality = 'A'
    db.session.commit()
    start = datetime(2026, 1, 1)
    _order(plant['a'], 'OT-2026-0801', created_at=datetime(2026, 1, 10), status='closed',
           start_date=datetime(2026, 1, 10, 8), completion_date=datetime(2026, 1, 10, 12), downtime_hours=4,
           priority_level='P0', priority_due_at=datetime(2026, 1, 10, 9))
    _order(plant['b'], 'OT-2026-0802', created_at=datetime(2026, 1, 20), status='closed',
           start_date=datetime(2026, 1, 20, 8), completion_date=datetime(2026, 1, 20, 10), downtime_hours=2,
           priority_level='P2', priority_due_at=datetime(2026, 1, 23))
    k = kpis(*month_range(2026, 1))
    assert k['failures'] == 2 and k['mttr'] == 3.0
    hours = 31 * 24
    assert k['mtbf'] == round(hours * 2 / 2, 1)
    assert k['availability'] == round(100 * ((hours - 4) / hours + (hours - 2) / hours) / 2, 2)
    assert k['compliance'] == 50.0          # una a tiempo (P2), una tarde (P0)
    assert k['ime'] == round(100 * 4 / 6, 1) and k['imc'] == 100.0
    assert k['emergencies'] == 1


def test_spare_part_tree_every_branch():
    """Contraste de todas las salidas del diagrama de repuesto."""
    from app.blueprints.metodo.trees import TREE_BY_KEY, walk
    tree, base = TREE_BY_KEY['repuesto'], {'rol': 'movil', 'apr': 'estandar'}
    cases = [({'q_crit': 'no', 'q_frec': 'yes'}, 'A'), ({'q_crit': 'no', 'q_frec': 'no'}, 'C'),
             ({'q_crit': 'yes', 'q_hist': 'yes'}, 'A'),
             ({'q_crit': 'yes', 'q_hist': 'no', 'q_prev': 'yes', 'q_tiempo': 'yes'}, 'B'),
             ({'q_crit': 'yes', 'q_hist': 'no', 'q_prev': 'yes', 'q_tiempo': 'no', 'q_prov': 'yes'}, 'B'),
             ({'q_crit': 'yes', 'q_hist': 'no', 'q_prev': 'no', 'q_prov': 'no', 'q_igual': 'yes'}, 'B'),
             ({'q_crit': 'yes', 'q_hist': 'no', 'q_prev': 'no', 'q_prov': 'no', 'q_igual': 'no'}, 'A')]
    for answers, expected in cases:
        assert walk(tree, {**base, **answers})['assign']['stock_class'] == expected, answers


def test_emergency_never_skips_work_permit():
    from app.blueprints.metodo.trees import TREE_BY_KEY
    nodes = TREE_BY_KEY['flujo_ot']['by_id']
    assert nodes['q_pers']['yes'] == 'prep' and nodes['reten']['next'] == 'permiso'
    assert [n['id'] for n in nodes.values() if n.get('next') == 'ejec'] == ['permiso']


def test_no_bibliographic_mentions_in_ui():
    import os
    root = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'app')
    for base, dirs, files in os.walk(root):
        dirs[:] = [d for d in dirs if d not in ('__pycache__', 'uploads', 'vendor')]
        for f in files:
            if f.endswith(('.py', '.html', '.js')):
                text = open(os.path.join(base, f), encoding='utf-8', errors='ignore').read()
                for bad in ('Libro cap', 'libro cap', 'García Garrido', 'RENOVETEC'):
                    assert bad not in text, (f, bad)
