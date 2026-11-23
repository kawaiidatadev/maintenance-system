"""Paros de línea: usuarios y roles propios del módulo, separados de los del sistema."""
from conftest import login


def _user(username, role='tecnico', password='Clave1234'):
    from app import db
    from app.models.user import User
    user = User(username=username, email=f'{username}@test.local', role=role, is_active=True)
    user.set_password(password)
    db.session.add(user)
    db.session.commit()
    return user


def test_system_role_does_not_grant_line_stops(app, client):
    from app.models.areas import Area
    _user('sup_mtto', role='supervisor')
    login(client, 'sup_mtto', 'Clave1234')
    assert client.get('/line-stops/').status_code == 403          # supervisor de mantenimiento ≠ de paros
    assert client.get('/preventive/groups').status_code == 200    # su perfil del sistema sigue intacto
    page = client.get('/', follow_redirects=True).get_data(as_text=True)
    assert 'Paros de línea' not in page


def test_module_membership_and_roles_are_independent(app, admin_client, client):
    from app import db
    from app.blueprints.line_stops.membership import LineStopMember, ls_role, users_with_roles
    tech = _user('lider_turno', role='tecnico')
    viewer = _user('calidad', role='tecnico')
    admin_client.post('/line-stops/members/add', data={'user_ids': [str(tech.id)], 'module_role': 'supervisor'})
    admin_client.post('/line-stops/members/add', data={'user_ids': [str(viewer.id)], 'module_role': 'viewer'})
    assert ls_role(tech) == 'supervisor' and tech.role == 'tecnico'   # el rol del sistema no cambia
    assert {u.username for u in users_with_roles(['supervisor'])} == {'lider_turno'}
    admin_client.get('/auth/logout')

    login(client, 'lider_turno', 'Clave1234')
    assert client.get('/line-stops/').status_code == 200
    assert client.get('/config/users').status_code == 403            # no gana permisos del sistema
    client.get('/auth/logout')

    login(client, 'calidad', 'Clave1234')
    assert client.get('/line-stops/').status_code == 200
    assert client.post('/line-stops/create', data={'area': '1'}).status_code == 403  # consulta: sólo ver
    client.get('/auth/logout')

    # Retirar del módulo quita el acceso sin tocar su cuenta
    member = LineStopMember.query.filter_by(user_id=tech.id).one()
    login(admin_client)
    admin_client.post(f'/line-stops/members/{member.id}/update', data={'action': 'toggle'})
    admin_client.get('/auth/logout')
    from flask import g
    g.pop('_ls_roles', None)
    login(client, 'lider_turno', 'Clave1234')
    assert client.get('/line-stops/').status_code == 403
    assert client.get('/incidents/').status_code == 200


def test_profile_matrix_ignores_line_stops(app, admin_client):
    from app.core.models import Profile
    tech = Profile.query.filter_by(key='tecnico').one()
    page = admin_client.get(f'/config/profiles/{tech.id}').get_data(as_text=True)
    assert 'Se gestiona aparte' in page
    form = {f'p_{p.module}_{p.action}': '1' for p in tech.permissions}
    form['p_line_stops_ver'] = '1'
    admin_client.post(f'/config/profiles/{tech.id}', data=form)
    assert not any(p.module == 'line_stops' for p in Profile.query.filter_by(key='tecnico').one().permissions)


def test_seed_from_area_responsibles_and_area_assignment(app, admin_client):
    from app import db
    from app.models.areas import Area, AreaResponsible
    from app.blueprints.line_stops.membership import LineStopMember, seed_members, ls_role
    LineStopMember.query.delete()
    db.session.commit()
    gerente = _user('gerente_planta', role='tecnico')
    area = Area.query.first()
    db.session.add(AreaResponsible(area_id=area.id, user_id=gerente.id, position='manager'))
    db.session.commit()
    assert seed_members() >= 1
    assert ls_role(gerente) == 'manager'
    # Asignar responsable a alguien que no es miembro lo da de alta en el módulo
    nuevo = _user('lider_nuevo', role='viewer')
    resp = admin_client.post('/admin/area/responsible/add', json={'area_id': area.id, 'user_id': nuevo.id,
                                                                  'position': 'line_leader'})
    assert resp.json['success'] and resp.json['added_member']
    from flask import g
    g.pop('_ls_roles', None)
    assert ls_role(nuevo) == 'line_leader'
    assert admin_client.get('/line-stops/members').status_code == 200
    assert admin_client.get('/admin/areas').status_code == 200


def test_global_alert_recipients_are_module_members(app):
    from app import db
    from app.blueprints.line_stops.models import CustomAlert
    from app.blueprints.line_stops.membership import set_member
    _user('sup_sistema', role='supervisor')
    paros = _user('sup_paros', role='tecnico')
    set_member(paros, 'supervisor')
    db.session.commit()
    alert = CustomAlert(name='x', scope_type='global') if hasattr(CustomAlert, 'name') else CustomAlert(scope_type='global')
    names = {u.username for u in alert.get_recipients_for_scope()}
    assert 'sup_paros' in names and 'sup_sistema' not in names
