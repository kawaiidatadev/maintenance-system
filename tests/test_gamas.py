"""Preventivo claro: gamas (no grupos por equipo), sin nombres repetidos, unión de repetidas y mediciones sólo donde aplican."""
from datetime import datetime, timedelta


def _gama(client, **data):
    base = {'name': 'Gama mensual mecánica de prensas', 'freq_preset': 'months:1', 'specialty': 'mecanica',
            'tolerance_days': '3', 'responsible_role': 'specialized', 'equipment_field': '1'}
    base.update(data)
    return client.post('/preventive/groups/create', data=base, follow_redirects=True)


def test_one_gama_for_many_equipment(app, admin_client, plant):
    from app.models.frequency_group import FrequencyGroup
    from app.models.preventive_schedule import PreventiveSchedule
    _gama(admin_client, equipment_ids=[plant['a'], plant['b']])
    g = FrequencyGroup.query.filter_by(name='Gama mensual mecánica de prensas').one()
    assert len(g.equipments) == 2 and g.specialty == 'mecanica' and g.frequency_label == 'Mensual'
    assert PreventiveSchedule.query.filter_by(group_id=g.id).filter(PreventiveSchedule.equipment_id.isnot(None)).count() == 2


def test_same_name_is_rejected(app, admin_client, plant):
    from app.models.frequency_group import FrequencyGroup
    _gama(admin_client, equipment_ids=[plant['a']])
    page = _gama(admin_client, name='GAMA MENSUAL MECANICA  de prensas', equipment_ids=[plant['b']]).get_data(as_text=True)
    assert 'Ya existe la gama' in page
    assert FrequencyGroup.query.filter(FrequencyGroup.name.ilike('gama mensual%')).count() == 1


def test_copy_to_another_equipment_adds_instead_of_cloning(app, admin_client, plant):
    from app.models.frequency_group import FrequencyGroup
    source = FrequencyGroup.query.get(plant['group'])
    source.equipments = [source.equipments[0]]
    from app import db
    db.session.commit()
    other = plant['b'] if source.equipments[0].id == plant['a'] else plant['a']
    before = FrequencyGroup.query.count()
    admin_client.post('/preventive/groups/create', data={'name': source.name, 'source_group_id': source.id, 'equipment_id': other,
                                                         'freq_type': source.freq_type, 'freq_value': source.freq_value,
                                                         'responsible_role': 'specialized', 'add_to_existing': '1'})
    db.session.expire_all()
    assert FrequencyGroup.query.count() == before
    assert other in {e.id for e in FrequencyGroup.query.get(source.id).equipments}


def test_copy_as_new_gama_needs_new_name(app, admin_client, plant):
    from app.models.frequency_group import FrequencyGroup
    src = FrequencyGroup.query.get(plant['group'])
    admin_client.post('/preventive/groups/create', data={'name': 'Lubricación mensual — línea 2', 'source_group_id': src.id,
                                                         'equipment_id': plant['b'], 'freq_type': 'months', 'freq_value': 1,
                                                         'responsible_role': 'specialized'})
    new = FrequencyGroup.query.filter_by(name='Lubricación mensual — línea 2').one()
    assert [a.name for a in new.activities] == ['Engrasar guías']


def test_edit_keeps_equipment_unless_list_sent(app, admin_client, plant):
    from app import db
    from app.models.frequency_group import FrequencyGroup
    gid = plant['group']
    admin_client.post(f'/preventive/groups/edit/{gid}', data={'name': 'Lubricación mensual', 'freq_preset': 'months:2',
                                                              'responsible_role': 'specialized'})
    db.session.expire_all()
    g = FrequencyGroup.query.get(gid)
    assert len(g.equipments) == 2 and g.frequency_label == 'Bimestral'         # antes: se vaciaban los equipos
    admin_client.post(f'/preventive/groups/edit/{gid}', data={'name': 'Lubricación mensual', 'freq_preset': 'months:2',
                                                              'responsible_role': 'specialized', 'equipment_field': '1',
                                                              'equipment_ids': [plant['a']]})
    db.session.expire_all()
    assert [e.id for e in FrequencyGroup.query.get(gid).equipments] == [plant['a']]


def test_merge_repeated_gamas_keeps_dates_and_history(app, admin_client, plant):
    from app import db
    from app.models.equipment import Equipment
    from app.models.frequency_group import FrequencyGroup
    from app.models.preventive_activity import PreventiveActivity
    from app.models.preventive_schedule import PreventiveSchedule
    from app.services import schedule_service
    eq3 = Equipment(code='PR-03', name='Prensa 3', status='Operativo', currency_code='MXN')
    db.session.add(eq3)
    keeper = FrequencyGroup.query.get(plant['group'])
    dup = FrequencyGroup(name='lubricacion  MENSUAL', freq_type='months', freq_value=1, responsible_role='specialized', is_active=True)
    dup.equipments = [eq3]
    db.session.add(dup)
    db.session.flush()
    db.session.add(PreventiveActivity(name='Revisar nivel de grasa', group_id=dup.id, is_active=True))
    db.session.commit()
    schedule_service.sync_group_schedules(dup)
    sched = PreventiveSchedule.query.filter_by(group_id=dup.id, equipment_id=eq3.id).first()
    when = datetime.utcnow() + timedelta(days=11)
    sched.next_due_date = when
    db.session.commit()
    assert 'Gamas repetidas' in admin_client.get('/preventive/groups').get_data(as_text=True)
    admin_client.post('/preventive/groups/merge', data={'group_ids': [keeper.id, dup.id], 'keeper_id': keeper.id})
    db.session.expire_all()
    keeper = FrequencyGroup.query.get(plant['group'])
    dup = FrequencyGroup.query.get(dup.id)
    assert eq3 in keeper.equipments and not dup.is_active and dup.plan_status == 'obsoleto'
    moved = PreventiveSchedule.query.filter_by(group_id=keeper.id, equipment_id=eq3.id).one()
    assert abs((moved.next_due_date - when).total_seconds()) < 2                # conserva su fecha
    assert {'Engrasar guías', 'Revisar nivel de grasa'} <= {a.name for a in keeper.activities if a.is_active}
    assert 'Gamas repetidas' not in admin_client.get('/preventive/groups').get_data(as_text=True)


def test_frequency_names_are_honest(app):
    from app.models.frequency_group import FrequencyGroup
    label = lambda t, v: FrequencyGroup(freq_type=t, freq_value=v).frequency_label
    assert label('months', 6) == 'Semestral' and label('years', 1) == 'Anual' and label('months', 2) == 'Bimestral'
    assert 'Anual' not in label('months', 5) and '5' in label('months', 5)


def test_checklist_shows_measurement_only_where_it_applies(app, admin_client, plant):
    from app import db
    from app.models.preventive_activity import PreventiveActivity
    from app.services import units
    url = f"/preventive/execute-group/{plant['group']}/{plant['a']}"
    act = db.session.get(PreventiveActivity, plant['activity'])
    page = admin_client.get(url).get_data(as_text=True)
    assert f'measurement_{act.id}' not in page and f'unit_{act.id}' not in page
    act.measure_unit_id = units.find('bar').id
    db.session.commit()
    page = admin_client.get(url).get_data(as_text=True)
    assert f'measurement_{act.id}' in page and 'Lectura en' in page


def test_how_it_works_and_program_by_gama(app, admin_client, plant):
    page = admin_client.get('/preventive/como-funciona').get_data(as_text=True)
    assert 'Gama' in page and 'Tareas' in page and 'de 2 equipos' in page or 'equipos tienen preventivo' in page
    program = admin_client.get('/preventive/').get_data(as_text=True)
    assert program.count('data-gama=') == 1 and 'Lubricación mensual' in program
