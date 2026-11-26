"""Fases 4, 5 y 10: jerarquía de activos, motor de estados y etiquetas, análisis RCM/FMEA."""
from datetime import date, datetime, timedelta

from conftest import login


def _eq(code, **kw):
    from app import db
    from app.models.equipment import Equipment
    e = Equipment(code=code, name=kw.pop('name', code), **kw)
    db.session.add(e)
    db.session.commit()
    return e


# ---------------------------------------------------------------- fase 4
def test_locations_tree_and_components(app, admin_client):
    from app import db
    from app.blueprints.assets.models import AssetLocation
    from app.models.equipment import Equipment
    admin_client.post('/activos/ubicaciones/guardar', data={'level': 'planta', 'code': 'p1', 'name': 'planta 1'})
    plant = AssetLocation.query.one()
    assert plant.code == 'P1' and plant.name == 'Planta 1'
    admin_client.post('/activos/ubicaciones/guardar', data={'level': 'linea', 'code': 'P1-SMT', 'name': 'Línea SMT', 'parent_id': plant.id})
    line = AssetLocation.query.filter_by(code='P1-SMT').one()
    r = admin_client.post('/activos/ubicaciones/guardar', data={'level': 'area', 'code': 'p1', 'name': 'Otra'}, follow_redirects=True)
    assert 'Ya existe' in r.get_data(as_text=True)
    admin_client.post('/activos/ubicaciones/guardar', data={'location_id': plant.id, 'level': 'planta', 'code': 'P1', 'name': 'Planta 1',
                                                            'parent_id': line.id})
    assert db.session.get(AssetLocation, plant.id).parent_id is None      # no puede quedar dentro de sí misma
    base = {'name': 'Horno', 'category': 'Horno', 'location': 'Planta 1', 'plant_section': 'SMT', 'status': 'Operativo',
            'location_id': line.id, 'asset_level': 'equipo', 'code': 'HOR-01'}
    admin_client.post('/equipment/create', data=base)
    oven = Equipment.query.filter_by(code='HOR-01').one()
    assert oven.location_node.code == 'P1-SMT' and [n.code for n in oven.location_node.path()] == ['P1', 'P1-SMT']
    page = admin_client.get(f'/equipment/create?padre={oven.id}').get_data(as_text=True)
    assert f'value="{oven.id}" selected' in page
    admin_client.post('/equipment/create', data={**base, 'name': 'Ventilador del horno', 'code': 'HOR-01-V1', 'parent_id': oven.id,
                                                 'asset_level': 'componente'})
    fan = Equipment.query.filter_by(code='HOR-01-V1').one()
    assert fan.parent_id == oven.id and fan.ancestors == [oven] and oven.components == [fan]
    admin_client.post(f'/equipment/edit/{oven.id}', data={**base, 'parent_id': fan.id})
    assert db.session.get(Equipment, oven.id).parent_id is None           # no puede pertenecer a su componente
    tree = admin_client.get('/activos/').get_data(as_text=True)
    assert 'HOR-01-V1' in tree and 'Línea SMT' in tree
    view = admin_client.get(f'/equipment/{fan.id}').get_data(as_text=True)
    assert 'Línea SMT' in view and 'HOR-01' in view
    admin_client.post(f'/activos/ubicaciones/{line.id}/borrar')
    assert db.session.get(AssetLocation, line.id) is not None             # tiene equipos: no se borra
    admin_client.post(f'/equipment/delete/{oven.id}')
    assert db.session.get(Equipment, oven.id).status == 'Retirado'        # tiene componentes: se retira


def test_history_of_changes(app, admin_client):
    e = _eq('H-1', category='Bomba', status='Operativo')
    base = {'name': 'Bomba', 'category': 'Bomba', 'location': 'P1', 'plant_section': 'S1', 'code': 'H-1', 'status': 'Mantenimiento'}
    admin_client.post(f'/equipment/edit/{e.id}', data=base)
    page = admin_client.get(f'/activos/equipo/{e.id}/historial').get_data(as_text=True)
    assert 'Operativo' in page and 'Mantenimiento' in page and 'admin' in page


def test_locations_from_texts_keeps_texts_and_backs_up(app, admin_client):
    import os
    from app.core.backup import backup_dir
    from app.models.equipment import Equipment
    _eq('T-1', location='Planta 1', plant_section='Línea 2')
    _eq('T-2', location='Planta 1', plant_section='Línea 2')
    _eq('T-3', location='Planta 1', plant_section='Almacén')
    admin_client.post('/activos/ubicaciones/desde-textos')
    eqs = Equipment.query.order_by(Equipment.code).all()
    assert all(e.location_id for e in eqs) and eqs[0].location_id == eqs[1].location_id != eqs[2].location_id
    assert eqs[0].location == 'Planta 1' and eqs[0].plant_section == 'Línea 2'
    assert any('pre-jerarquia' in n for n in os.listdir(backup_dir()))


def test_technician_cannot_edit_hierarchy(app, client):
    login(client, 'tecnico1', 'Tec123!')
    assert client.post('/activos/ubicaciones/guardar', data={'code': 'X', 'name': 'X'}).status_code in (302, 403)
    from app.blueprints.assets.models import AssetLocation
    assert AssetLocation.query.count() == 0


# ---------------------------------------------------------------- fase 5
def test_state_history_and_transitions(app, admin_client):
    from app import db
    from app.core.states import StateChange, can_transition
    from app.models.work_order import WorkOrder
    assert can_transition('work_order', 'open', 'assigned') and not can_transition('work_order', 'closed', 'open')
    order = WorkOrder(number='OT-S1', problem_description='x', status='open')
    db.session.add(order)
    db.session.commit()
    order.status = 'assigned'
    db.session.commit()
    rows = StateChange.query.filter_by(entity='work_order', record_id=order.id).order_by(StateChange.id).all()
    assert [(r.from_state, r.to_state) for r in rows] == [(None, 'open'), ('open', 'assigned')]
    order.status = 'closed'
    db.session.commit()
    assert StateChange.query.filter_by(record_id=order.id, to_state='closed').one().out_of_flow is True


def test_automatic_tags(app, plant):
    from app import db
    from app.core.states import tags_for
    from app.models.equipment import Equipment
    from app.models.work_order import WorkOrder
    eq = db.session.get(Equipment, plant['a'])
    eq.criticality = 'A'
    eq.warranty_until = date.today() + timedelta(days=10)
    o = WorkOrder(number='OT-T1', problem_description='x', status='assigned', equipment_id=eq.id, priority_level='P1',
                  priority_due_at=datetime.utcnow() - timedelta(hours=1), pending_reason='repuesto')
    db.session.add(o)
    db.session.commit()
    with app.test_request_context('/'):
        assert {t['key'] for t in tags_for(o)} >= {'wo_overdue', 'wo_high', 'wo_parts'}
        assert {t['key'] for t in tags_for(eq)} >= {'eq_critical', 'eq_open_wo', 'eq_warranty'}
    o.status = 'closed'
    db.session.commit()
    with app.test_request_context('/'):
        assert tags_for(o) == []


def test_tag_configuration(app, admin_client, plant):
    from app import db
    from app.core.states import TagRule, tags_for
    from app.models.equipment import Equipment
    admin_client.post('/config/etiquetas', data={'key': 'eq_warranty', 'label': 'Garantía', 'color': 'danger', 'icon': 'fa-shield',
                                                  'priority': '5', 'param': '5', 'visible': '1', 'active': '1'})
    eq = db.session.get(Equipment, plant['a'])
    eq.warranty_until = date.today() + timedelta(days=10)
    db.session.commit()
    with app.test_request_context('/'):
        assert 'eq_warranty' not in {t['key'] for t in tags_for(eq)}     # ahora avisa sólo 5 días antes
    assert db.session.get(TagRule, 'eq_warranty').label == 'Garantía'
    assert 'Estados y pasos permitidos' in admin_client.get('/config/etiquetas').get_data(as_text=True)


def test_work_order_cannot_jump_states(app, admin_client):
    from app import db
    from app.models.work_order import WorkOrder
    o = WorkOrder(number='OT-J1', problem_description='x', status='closed')
    db.session.add(o)
    db.session.commit()
    admin_client.post(f'/work-orders/{o.id}/edit', data={'status': 'open', 'problem_description': 'x'})
    assert db.session.get(WorkOrder, o.id).status == 'closed'


# ---------------------------------------------------------------- fase 10
def test_rcm_analysis_flow(app, admin_client, plant):
    from app import db
    from app.blueprints.reliability.models import AssetFunction, FailureMode
    from app.models.preventive_activity import PreventiveActivity
    eq = plant['a']
    admin_client.post(f'/confiabilidad/equipo/{eq}/guardar', data={'kind': 'function', 'description': 'Prensar a 50 kN', 'standard': '50 kN'})
    f = AssetFunction.query.one()
    admin_client.post(f'/confiabilidad/equipo/{eq}/guardar', data={'kind': 'failure', 'function_id': f.id, 'description': 'No alcanza la fuerza'})
    ff = f.failures[0]
    admin_client.post(f'/confiabilidad/equipo/{eq}/guardar', data={
        'kind': 'mode', 'failure_id': ff.id, 'mode': 'Fuga en sello del cilindro', 'cause': 'Desgaste', 'consequence': 'operacional',
        'severity': '7', 'occurrence': '5', 'detectability': '6', 'task_type': 'condicion', 'task': 'Revisar fugas con ultrasonido'})
    m = FailureMode.query.one()
    assert m.rpn == 210 and m.risk[0] == 'Alto' and m.status == 'borrador'
    admin_client.post(f'/confiabilidad/modo/{m.id}/al-plan', data={'group_id': plant['group']})
    assert db.session.get(FailureMode, m.id).activity_id is None          # sin validar no pasa al plan
    admin_client.post(f'/confiabilidad/modo/{m.id}/estado', data={'status': 'validado'})
    m = db.session.get(FailureMode, m.id)
    assert m.status == 'validado' and m.validated_by_id
    admin_client.post(f'/confiabilidad/modo/{m.id}/al-plan', data={'group_id': plant['group']})
    admin_client.post(f'/confiabilidad/modo/{m.id}/al-plan', data={'group_id': plant['group']})
    assert PreventiveActivity.query.filter(PreventiveActivity.code.like('RCM-%')).count() == 1     # no duplica
    admin_client.post(f'/confiabilidad/equipo/{eq}/guardar', data={'kind': 'mode', 'item_id': m.id, 'failure_id': ff.id,
                                                                    'mode': 'Fuga en sello', 'consequence': 'operacional'})
    assert db.session.get(FailureMode, m.id).status == 'revision'         # editar algo validado lo regresa a revisión
    page = admin_client.get(f'/confiabilidad/equipo/{eq}').get_data(as_text=True)
    assert 'Fuga en sello' in page and 'En el plan' in page
    assert 'PR-01' in admin_client.get('/confiabilidad/').get_data(as_text=True)


def test_rcm_permissions(app, client, plant):
    from app import db
    from app.blueprints.reliability.models import AssetFunction, FailureMode, FunctionalFailure
    f = AssetFunction(equipment_id=plant['a'], description='F')
    db.session.add(f)
    db.session.flush()
    ff = FunctionalFailure(function_id=f.id, description='FF')
    db.session.add(ff)
    db.session.flush()
    m = FailureMode(failure_id=ff.id, mode='M', consequence='operacional', task_type='condicion', task='T')
    db.session.add(m)
    db.session.commit()
    login(client, 'tecnico1', 'Tec123!')
    assert client.get(f'/confiabilidad/equipo/{plant["a"]}').status_code == 200
    client.post(f'/confiabilidad/modo/{m.id}/estado', data={'status': 'validado'})
    assert db.session.get(FailureMode, m.id).status == 'borrador'          # el técnico propone, no valida


# ---------------------------------------------------------------- fase 6
def test_plan_versions_idempotent_and_lifecycle(app, admin_client, plant):
    from app import db
    from app.blueprints.preventive.plan_versions import PlanVersion, save_version
    from app.models.frequency_group import FrequencyGroup
    group = db.session.get(FrequencyGroup, plant['group'])
    with app.test_request_context('/'):
        assert save_version(group).version == 1
        assert save_version(group) is None                          # sin cambios no hay versión nueva
    admin_client.post(f'/preventive/groups/activity/add/{group.id}', data={'name': 'Revisar mangueras'})
    versions = PlanVersion.query.filter_by(group_id=group.id).order_by(PlanVersion.version).all()
    assert len(versions) == 2 and any(a['name'] == 'Revisar mangueras' for a in versions[-1].data['activities'])
    r = admin_client.post(f'/preventive/plan/{group.id}/versiones', data={'action': 'suspendido'}, follow_redirects=True)
    assert 'Escribe el motivo' in r.get_data(as_text=True) and db.session.get(FrequencyGroup, group.id).is_active
    admin_client.post(f'/preventive/plan/{group.id}/versiones', data={'action': 'suspendido', 'reason': 'Equipo en reparación mayor'})
    g = db.session.get(FrequencyGroup, group.id)
    assert g.plan_status == 'suspendido' and not g.is_active
    page = admin_client.get(f'/preventive/plan/{group.id}/versiones').get_data(as_text=True)
    assert '+ Actividad: Revisar mangueras' in page and 'Equipo en reparación mayor' in page
    admin_client.post(f'/preventive/plan/{group.id}/versiones', data={'action': 'activo'})
    assert db.session.get(FrequencyGroup, group.id).is_active


def test_strategy_per_asset(app, admin_client):
    from app.models.equipment import Equipment
    base = {'name': 'Bomba', 'category': 'Bomba', 'location': 'P1', 'plant_section': 'S', 'code': 'B-1', 'status': 'Operativo',
            'asset_level': 'equipo', 'strategies': ['condicion', 'oportunidad', 'inventada']}
    admin_client.post('/equipment/create', data=base)
    e = Equipment.query.filter_by(code='B-1').one()
    assert e.strategies == 'condicion,oportunidad'
    assert 'Basado en condición' in admin_client.get(f'/equipment/{e.id}').get_data(as_text=True)


# ---------------------------------------------------------------- fase 9
def test_reservations_and_shortages(app, admin_client, plant):
    from app import db
    from app.blueprints.spare_parts.models import InventoryStock
    from app.blueprints.spare_parts.reservations import MaterialReservation, available, shortages_for_order
    from app.core.states import tags_for
    from app.models.work_order import WorkOrder
    part = plant['grease']                         # 10 en General + 5 en Almacén 2
    o1 = WorkOrder(number='OT-R1', problem_description='x', status='assigned', equipment_id=plant['a'])
    o2 = WorkOrder(number='OT-R2', problem_description='x', status='assigned', equipment_id=plant['a'])
    db.session.add_all([o1, o2])
    db.session.commit()
    admin_client.post(f'/spare-parts/reservas/orden/{o1.id}', data={'spare_part_id': part, 'quantity': '12'})
    assert available(part) == 3
    r = admin_client.post(f'/spare-parts/reservas/orden/{o2.id}', data={'spare_part_id': part, 'quantity': '5'}, follow_redirects=True)
    assert 'faltan 2' in r.get_data(as_text=True)
    assert not shortages_for_order(o1) and len(shortages_for_order(o2)) == 1   # la reserva más antigua tiene preferencia
    with app.test_request_context('/'):
        assert 'wo_parts' in {t['key'] for t in tags_for(db.session.get(WorkOrder, o2.id))}
    res1 = MaterialReservation.query.filter_by(work_order_id=o1.id).one()
    admin_client.post(f'/spare-parts/reservas/{res1.id}/liberar')
    assert db.session.get(MaterialReservation, res1.id).status == 'liberada' and not shortages_for_order(o2)
    res2 = MaterialReservation.query.filter_by(work_order_id=o2.id).one()
    before = sum(float(s.current_stock) for s in InventoryStock.query.filter_by(spare_part_id=part))
    admin_client.post(f'/spare-parts/reservas/{res2.id}/consumir')
    after = sum(float(s.current_stock) for s in InventoryStock.query.filter_by(spare_part_id=part))
    assert db.session.get(MaterialReservation, res2.id).status == 'consumida' and before - after == 5
    page = admin_client.get('/spare-parts/faltantes?dias=90').get_data(as_text=True)
    assert 'Material que piden los preventivos' in page and 'Grasa EP2' in page
    assert 'Materiales reservados' in admin_client.get(f'/work-orders/{o2.id}').get_data(as_text=True)


# ---------------------------------------------------------------- fase 12
def test_dashboards_by_level(app, admin_client, plant):
    from app import db
    from app.models.user import User
    from app.models.work_order import WorkOrder
    tech = User.query.filter_by(username='tecnico1').one()
    now = datetime.utcnow()
    db.session.add_all([
        WorkOrder(number='OT-D1', problem_description='Fuga', status='assigned', equipment_id=plant['a'], assigned_to_id=tech.id,
                  created_at=now - timedelta(days=3), priority_due_at=now - timedelta(days=1)),
        WorkOrder(number='OT-D2', problem_description='Ruido', status='open', equipment_id=plant['a'], created_at=now - timedelta(days=1)),
    ])
    db.session.commit()
    page = admin_client.get('/tableros/direccion').get_data(as_text=True)
    assert 'Disponibilidad' in page and 'Reincidencia' in page
    assert 'Sin fallas' not in page or 'falla(s)' in page
    sup = admin_client.get('/tableros/supervision').get_data(as_text=True)
    assert 'OT-D1' in sup and 'OT-D2' in sup and 'Carga por técnico' in sup
    cat = admin_client.get('/tableros/indicadores').get_data(as_text=True)
    assert 'Fórmula' in cat and 'backlog' in cat.lower()
    assert admin_client.get('/tableros/direccion?mes=2020-13').status_code == 200    # mes inválido no truena
    assert admin_client.get('/tableros/').status_code == 302


def test_recurrence_and_limits(app, plant):
    from app import db
    from app.blueprints.tableros import kpis
    from app.models.work_order import WorkOrder
    now = datetime.utcnow()
    start, end = kpis.month_bounds()
    assert kpis.recurrence(start, end)[0] is None                      # sin fallas: no inventa un número
    db.session.add_all([WorkOrder(number=f'OT-F{i}', problem_description='x', status='closed', equipment_id=plant['a'],
                                  created_at=max(start, now - timedelta(days=2)) + timedelta(minutes=i)) for i in range(2)])
    db.session.commit()
    value, failures, _ = kpis.recurrence(start, end)
    assert failures == 2 and value == 50.0


def test_technician_dashboard(app, client, plant):
    from app import db
    from app.models.user import User
    from app.models.work_order import WorkOrder
    tech = User.query.filter_by(username='tecnico1').one()
    db.session.add(WorkOrder(number='OT-T1', problem_description='Cambiar banda', status='in_progress', equipment_id=plant['a'],
                             assigned_to_id=tech.id))
    db.session.commit()
    login(client, 'tecnico1', 'Tec123!')
    page = client.get('/tableros/tecnico').get_data(as_text=True)
    assert 'OT-T1' in page and 'sube fotos' in page
    assert client.get('/tableros/').headers['Location'].endswith('/tableros/tecnico')
