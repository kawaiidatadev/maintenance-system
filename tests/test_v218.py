"""2.18 (diseño): catálogo único de estados, tarjeta común, recorridos con carriles, permisos efectivos,
comparación de perfiles, preventivos en lista, aprobaciones con turno y préstamos con fecha límite."""
from datetime import datetime, timedelta


def _wo(app, status='in_progress', **kw):
    from app import db
    from app.models.equipment import Equipment
    from app.models.work_order import WorkOrder
    eq = Equipment.query.filter_by(code='DS-01').first() or Equipment(code='DS-01', name='Banda 1', location='L1')
    db.session.add(eq); db.session.flush()
    o = WorkOrder(number=f'OT-D{WorkOrder.query.count() + 1:03d}', equipment_id=eq.id, work_type='corrective',
                  problem_description='Ruido en rodamiento', status=status, created_by_id=1, **kw)
    db.session.add(o); db.session.commit()
    return o


# --------------------------------------------------------------------------- catálogo de estados
def test_status_chip_has_text_icon_and_meaning(app):
    from app.core.status_catalog import info, status_chip, priority_chip
    with app.app_context():
        html = str(status_chip('work_order', 'open'))
        assert 'Por asignar' in html and 's-pendiente' in html and 'fa-' in html
        assert info('work_order', 'completed')[3] == 'Validar y cerrar OT'
        assert 'Sin prioridad' in str(priority_chip(None))
        # estados desconocidos no rompen la pantalla
        assert info('work_order', 'raro')[1] == 'pendiente'


def test_line_stop_enum_is_understood(app):
    from app.blueprints.line_stops.models import LineStopStatus
    from app.core.status_catalog import info
    assert info('line_stop', LineStopStatus.PENDING)[0].startswith('Pendiente')


# --------------------------------------------------------------------------- recorridos
def test_flow_marks_done_current_and_skipped(app):
    from app.core.flows import build
    with app.app_context():
        o = _wo(app, 'completed')
        f = build('work_order', o)
        states = {n['id']: n['state'] for lane in f['lanes'] for n in lane['nodes']}
        assert states['ejecutar'] == 'done' and states['validar'] == 'current' and states['cancelada'] == 'skipped'
        assert f['next'] == 'Validar y cerrar OT' and f['current']
        closed = _wo(app, 'closed')
        f2 = build('work_order', closed)
        assert f2['current'] is None and f2['result'] == 'OT cerrada'
        taken = [o2 for lane in f2['lanes'] for n in lane['nodes'] for o2 in n['outs'] if o2[2]]
        assert taken and taken[0][0].startswith('Sí')


def test_work_order_view_shows_swimlanes(admin_client, app):
    with app.app_context():
        oid = _wo(app, 'in_progress').id
    html = admin_client.get(f'/work-orders/{oid}').get_data(as_text=True)
    assert 'Recorrido de la orden de trabajo' in html and 'Paso actual' in html and 'Volver al paso actual' in html


def test_work_order_cards_view(admin_client, app):
    with app.app_context():
        _wo(app, 'open')
    html = admin_client.get('/work-orders/?vista=tarjetas').get_data(as_text=True)
    assert 'sami-card' in html and 'Sin responsable' in html


def test_incident_list_cards(admin_client, app):
    from app import db
    from app.blueprints.incidents.models import Incident
    with app.app_context():
        db.session.add(Incident(number='INC-D1', title='Fuga de aire', status='new', priority='high', reported_by_id=1))
        db.session.commit()
    html = admin_client.get('/incidents/?status=all&vista=tarjetas').get_data(as_text=True)
    assert 'INC-D1' in html and 'sami-card' in html
    assert 'Sigue:' in admin_client.get('/incidents/?status=all').get_data(as_text=True)


# --------------------------------------------------------------------------- permisos
def test_effective_permissions_explain_origin(admin_client, app):
    from app import db
    from app.core.access import seed_profiles
    from app.models.user import User
    with app.app_context():
        seed_profiles()
        u = User(username='tec.d', email='tec.d@x.mx', role='tecnico', is_active=True)
        u.set_password('x') if hasattr(u, 'set_password') else None
        db.session.add(u); db.session.commit()
        uid = u.id
        from app.core.effective import effective
        eff = effective(u)
        assert 'rol base' in eff['profile_source']
        ls = [r for s in eff['segments'] for r in s['rows'] if r['module'].key == 'line_stops'][0]
        assert ls['via'] == 'modulo'
    html = admin_client.get(f'/config/users/{uid}/permisos').get_data(as_text=True)
    assert 'De dónde viene' in html and 'Cuenta propia de SAMI' in html and 'Registros compartidos' in html


def test_profile_compare_and_last_change(admin_client, app):
    from app.core.access import seed_profiles
    from app.core.models import Profile
    with app.app_context():
        seed_profiles()
        a, b = Profile.query.filter_by(key='supervisor').first(), Profile.query.filter_by(key='viewer').first()
        from app.core.effective import diff
        d = diff(a, b)
        assert d['only_a'] > 0 and d['changed_modules'] > 0
        ida, idb = a.id, b.id
    html = admin_client.get(f'/config/profiles/compare?a={ida}&b={idb}').get_data(as_text=True)
    assert 'sólo en' in html
    edit = admin_client.get(f'/config/profiles/{idb}').get_data(as_text=True)
    assert 'Última modificación de permisos' in edit and 'perm-savebar' in edit and 'Buscar módulo' in edit


def test_users_list_separates_account_origin_profile(admin_client):
    html = admin_client.get('/config/users').get_data(as_text=True)
    assert 'Cómo entra' in html and 'Perfil (permisos)' in html and 'Permisos' in html


# --------------------------------------------------------------------------- preventivos, aprobaciones, préstamos
def test_preventive_list_separates_overdue(admin_client, plant):
    html = admin_client.get('/preventive/planner/lista?orden=criticidad').get_data(as_text=True)
    assert 'Vencidos' in html and 'Carga por responsable' in html


def test_soon_is_not_alert_color():
    from app.blueprints.preventive.calendar_routes import COLORS
    assert COLORS['soon'].lower() not in ('#f0a500', '#ffc107', '#dc3545')


def test_workflow_turn_counts_signatures_and_escalation(app):
    from app import db
    from app.blueprints.workflows.models import WorkflowAction, WorkflowDefinition, WorkflowInstance, WorkflowStep
    with app.app_context():
        d = WorkflowDefinition(name='Prueba', doc_type='work_order')
        db.session.add(d); db.session.flush()
        db.session.add(WorkflowStep(definition_id=d.id, level=1, name='Supervisión', approver_profile='supervisor',
                                    required_approvals=2, escalate_days=1))
        start = datetime.utcnow() - timedelta(days=2)
        i = WorkflowInstance(doc_type='work_order', doc_id=1, definition_id=d.id, state='pending', current_level=1,
                             level_started_at=start, created_at=start)
        db.session.add(i); db.session.flush()
        db.session.add(WorkflowAction(instance_id=i.id, level=1, user_id=1, action='approve'))
        db.session.commit()
        t = i.turn
        assert t['signed'] == 1 and t['required'] == 2 and t['overdue'] is True


def test_my_loans_shows_due_date(admin_client, app):
    from app import db
    from app.blueprints.tools.models import Tool, ToolUsage
    with app.app_context():
        tool = Tool(code='HT-1', name='Torquímetro')
        db.session.add(tool); db.session.flush()
        db.session.add(ToolUsage(tool_id=tool.id, user_id=1, usage_type='checkout', quantity=1,
                                 created_at=datetime.utcnow() - timedelta(days=60)))
        db.session.commit()
    html = admin_client.get('/tools/my-loans').get_data(as_text=True)
    assert 'Fecha límite' in html and 'Vencida hace' in html


def test_mail_card_for_work_order(app):
    from app.notifications_helper import _mail_card
    with app.app_context():
        o = _wo(app, 'assigned')
        card = _mail_card('work_order_assigned', o.id, 'http://x/ot')
        assert card['status'] == 'Asignada' and card['link'] == 'http://x/ot' and card['next']
