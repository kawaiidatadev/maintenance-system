"""Pruebas del planificador (calendario rediseñado)."""
from datetime import datetime, timedelta


def _schedule(group_id, equipment_id):
    from app.models.preventive_schedule import PreventiveSchedule
    return PreventiveSchedule.query.filter_by(group_id=group_id, equipment_id=equipment_id).first()


def test_calendar_page_renders(app, admin_client, plant):
    resp = admin_client.get('/preventive/calendar')
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)
    assert 'Planificador de mantenimiento' in html
    assert 'fullcalendar.index.global.min.js' in html


def test_feed_returns_preventives_for_both_equipment(app, admin_client, plant):
    today = datetime.utcnow().date()
    resp = admin_client.get(f'/preventive/planner/feed?start={today - timedelta(days=5)}&end={today + timedelta(days=120)}')
    assert resp.status_code == 200
    events = resp.get_json()
    prev = [e for e in events if e['extendedProps']['type'] == 'preventive']
    codes = {e['extendedProps']['equipment_code'] for e in prev}
    assert {'PR-01', 'PR-02'} <= codes
    # Frecuencia mensual: en 4 meses debe haber ocurrencias proyectadas
    assert any(e['extendedProps']['projected'] for e in prev)
    real = [e for e in prev if not e['extendedProps']['projected']]
    assert all(e['editable'] for e in real)  # admin con arrastre habilitado
    only_real = admin_client.get(f'/preventive/planner/feed?start={today}&end={today + timedelta(days=120)}&layers=preventive').get_json()
    assert only_real and not any(e['extendedProps'].get('projected') for e in only_real)


def test_kpis_timeline_and_heatmap(app, admin_client, plant):
    from app import db
    from app.models.preventive_schedule import PreventiveSchedule
    for s in PreventiveSchedule.query.filter_by(group_id=plant['group']):      # sin depender de cuántos días tiene el mes
        s.next_due_date = datetime.utcnow() + timedelta(days=10)
    db.session.commit()
    kpis = admin_client.get('/preventive/planner/kpis').get_json()
    assert {'overdue', 'this_week', 'next_30', 'compliance'} <= set(kpis)
    assert kpis['next_30'] >= 2
    tl = admin_client.get('/preventive/planner/timeline').get_json()
    assert len(tl['columns']) == 12
    assert {r['equipment_code'] for r in tl['rows']} == {'PR-01', 'PR-02'}
    assert sum(c['count'] for c in tl['rows'][0]['cells']) >= 2
    hm = admin_client.get('/preventive/planner/heatmap').get_json()
    assert len(hm['days']) == 90 and hm['capacity'] >= 1 and hm['total'] >= 4


def test_drag_reschedule_changes_date_and_logs_history(app, admin_client, plant):
    sched = _schedule(plant['group'], plant['a'])
    target = (sched.next_due_date + timedelta(days=5)).strftime('%Y-%m-%d')
    missing = admin_client.post('/preventive/planner/reschedule', json={'schedule_id': sched.id, 'new_date': target})
    assert missing.status_code == 400  # motivo obligatorio por defecto
    too_far = admin_client.post('/preventive/planner/reschedule',
                                json={'schedule_id': sched.id, 'reason': 'x',
                                      'new_date': (sched.next_due_date + timedelta(days=400)).strftime('%Y-%m-%d')})
    assert too_far.status_code == 400
    resp = admin_client.post('/preventive/planner/reschedule',
                             json={'schedule_id': sched.id, 'new_date': target, 'reason': 'Paro de línea'})
    assert resp.status_code == 200 and resp.get_json()['changed']
    sched = _schedule(plant['group'], plant['a'])
    assert sched.next_due_date.strftime('%Y-%m-%d') == target
    assert sched.history.count() == 1
    other = _schedule(plant['group'], plant['b'])
    assert other.next_due_date.strftime('%Y-%m-%d') != target


def test_ics_export(app, admin_client, plant):
    resp = admin_client.get('/preventive/planner/preventivos.ics')
    assert resp.status_code == 200
    body = resp.get_data(as_text=True)
    assert body.startswith('BEGIN:VCALENDAR')
    assert 'PR-01' in body and body.count('BEGIN:VEVENT') >= 2
    assert resp.mimetype == 'text/calendar'


def test_technician_cannot_drag(app, client, plant):
    from conftest import login
    login(client, 'tecnico1', 'Tec123!')
    sched = _schedule(plant['group'], plant['a'])
    resp = client.post('/preventive/planner/reschedule',
                       json={'schedule_id': sched.id, 'new_date': '2030-01-01', 'reason': 'x'})
    assert resp.status_code == 403
