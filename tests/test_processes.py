"""Pruebas de los flujos de proceso interactivos."""
from conftest import login


def _make_incident(app, plant):
    from app.models.user import User
    from app.blueprints.incidents import services
    tech = User.query.filter_by(username='tecnico1').one()
    admin = User.query.filter_by(username='admin').one()

    class Form(dict):
        def get(self, k, d=None):
            return super().get(k, d)

    inc = services.create_incident(Form(title='Ruido en motor', equipment_id=str(plant['a']), priority='high'), [], tech)
    order = services.convert_to_work_order(inc, admin, assigned_to_id=tech.id, notes='Revisar rodamientos')
    return inc, order


def test_all_flows_evaluate_with_real_records(app, plant):
    from flask import url_for  # noqa: F401
    from app.blueprints.processes import flows
    from app.models.equipment import Equipment
    from app.models.preventive_schedule import PreventiveSchedule

    with app.test_request_context('/'):
        inc, order = _make_incident(app, plant)
        records = {
            'incident': inc,
            'work_order': order,
            'equipment': Equipment.query.get(plant['a']),
            'schedule': PreventiveSchedule.query.filter_by(group_id=plant['group'], equipment_id=plant['a']).one(),
            None: None,
        }
        for flow in flows.FLOWS:
            state = flows.evaluate(flow, records[flow.record])
            assert len(state['steps']) == len(flow.steps)
            assert not [s for s in state['steps'] if s['error']], (flow.key, state['steps'])
            assert 0 <= state['progress'] <= 100

        # Incidencia convertida y asignada: 4 primeros pasos completos, el actual es "Iniciar"
        state = flows.evaluate(flows.FLOW_BY_KEY['incident'], inc)
        assert [s['state'] for s in state['steps'][:4]] == ['done'] * 4
        assert state['steps'][4]['state'] == 'current'
        assert 'OT-' in state['steps'][2]['evidence']

        # OT correctiva: creada, equipo, asignada; LOTO no aplica sin procedimientos ligados
        wo_state = flows.evaluate(flows.FLOW_BY_KEY['work_order'], order)
        assert wo_state['steps'][2]['done'] and wo_state['steps'][3]['skipped']

        # Exploración sin registro: nada completo y sin errores
        explore = flows.evaluate(flows.FLOW_BY_KEY['incident'], None)
        assert explore['completed'] == 0 and not explore['finished']


def test_preventive_flow_progresses_after_execution(app, admin_client, plant):
    from app.blueprints.processes import flows
    from app.models.preventive_schedule import PreventiveSchedule
    admin_client.post(f"/preventive/execute-group/{plant['group']}/{plant['a']}", data={
        'completed_activities': [str(plant['activity'])], 'general_notes': 'ok'})
    schedule = PreventiveSchedule.query.filter_by(group_id=plant['group'], equipment_id=plant['a']).one()
    with app.test_request_context('/'):
        state = flows.evaluate(flows.FLOW_BY_KEY['preventive'], schedule)
    by_title = {s['title']: s for s in state['steps']}
    assert by_title['Checklist y consumos']['done']
    assert by_title['OT preventiva y PDF']['done']
    assert by_title['Próxima fecha']['done']
    assert by_title['Bloqueo LOTO']['skipped'] and by_title['Escanear QR del equipo']['skipped']


def test_routes_when_registered(app, admin_client, plant):
    if 'processes' not in app.blueprints:
        import pytest
        pytest.skip('Blueprint processes aún no registrado en create_app')
    assert admin_client.get('/processes/').status_code == 200
    for key in ('incident', 'preventive', 'work_order', 'equipment', 'startup', 'assets'):
        resp = admin_client.get(f'/processes/{key}')
        assert resp.status_code == 200, key
        assert b'stepper' in resp.data
    with app.test_request_context('/'):
        inc, order = _make_incident(app, plant)
    page = admin_client.get(f'/processes/incident?id={inc.id}')
    assert page.status_code == 200 and inc.number.encode() in page.data
    status = admin_client.get(f'/processes/incident/status/{inc.id}').get_json()
    assert status['ok'] and status['completed'] >= 4
    assert admin_client.get('/processes/startup/status').get_json()['ok']
    assert admin_client.get('/processes/nope').status_code == 404


def test_requires_login(app, client):
    if 'processes' not in app.blueprints:
        import pytest
        pytest.skip('Blueprint processes aún no registrado')
    assert client.get('/processes/').status_code == 302
    login(client)
    assert client.get('/processes/').status_code == 200
