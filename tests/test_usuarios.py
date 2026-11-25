"""Eliminación controlada de usuarios."""
import pytest

from conftest import login


def _user(name, role='tecnico'):
    from app import db
    from app.models.user import User
    u = User(username=name, email=f'{name}@t.local', role=role, is_active=True)
    u.set_password('Tec123!')
    db.session.add(u)
    db.session.commit()
    return u


def _get(name):
    from app import db
    from app.models.user import User
    db.session.expire_all()
    return User.query.filter_by(username=name).one_or_none()


def test_only_admin_deletes(app, client):
    u = _user('nuevo')
    sup = _user('super1', 'supervisor')
    login(client, 'super1', 'Tec123!')
    assert client.get(f'/config/users/{u.id}/delete').status_code == 403
    assert client.post(f'/config/users/{u.id}/delete', data={'confirm_username': 'nuevo'}).status_code == 403
    assert _get('nuevo') is not None and sup


def test_account_without_history_is_removed(app, admin_client):
    u = _user('nuevo')
    assert 'borra por completo' in admin_client.get(f'/config/users/{u.id}/delete').get_data(as_text=True)
    admin_client.post(f'/config/users/{u.id}/delete', data={'confirm_username': 'otro'})
    assert _get('nuevo') is not None
    admin_client.post(f'/config/users/{u.id}/delete', data={'confirm_username': 'NUEVO'})
    assert _get('nuevo') is None
    from app.core.models import AuditLog
    assert AuditLog.query.filter_by(action='Cuenta borrada').count() == 1


def test_account_with_history_is_kept_and_hidden(app, admin_client, client):
    from app import db
    from app.models.work_order import WorkOrder
    u = _user('viejo')
    db.session.add(WorkOrder(number='H1', problem_description='x', created_by_id=u.id, assigned_to_id=u.id, status='closed'))
    db.session.commit()
    admin_client.post(f'/config/users/{u.id}/delete', data={'confirm_username': 'viejo'})
    v = _get('viejo')
    assert v.deleted_at and not v.is_active
    assert WorkOrder.query.filter_by(number='H1').one().created_by_id == v.id
    assert '<strong>viejo</strong>' not in admin_client.get('/config/users?status=all').get_data(as_text=True)
    assert '<strong>viejo</strong>' in admin_client.get('/config/users?status=deleted').get_data(as_text=True)
    admin_client.post(f'/config/users/{v.id}/update', data={'action': 'toggle'})
    assert not _get('viejo').is_active
    client.get('/auth/logout')
    assert login(client, 'viejo', 'Tec123!').status_code == 200
    login(client)
    client.post(f'/config/users/{v.id}/update', data={'action': 'restore'})
    assert _get('viejo').is_active and _get('viejo').deleted_at is None


def test_open_work_must_be_handed_over_first(app, admin_client):
    from app import db
    from app.models.work_order import WorkOrder
    u, other = _user('conpend'), _user('recibe')
    db.session.add(WorkOrder(number='P1', problem_description='x', assigned_to_id=u.id, status='assigned'))
    db.session.commit()
    assert 'pendiente(s) abierto(s)' in admin_client.get(f'/config/users/{u.id}/delete').get_data(as_text=True)
    admin_client.post(f'/config/users/{u.id}/delete', data={'confirm_username': 'conpend'})
    assert _get('conpend').deleted_at is None
    admin_client.post('/config/handover', data={'from_user': u.id, 'to_user': other.id, 'kinds': ['work_orders']})
    admin_client.post(f'/config/users/{u.id}/delete', data={'confirm_username': 'conpend'})
    assert _get('conpend') is None or _get('conpend').deleted_at


def test_self_and_last_admin_are_protected(app, admin_client):
    admin = _get('admin')
    assert 'propia cuenta' in admin_client.get(f'/config/users/{admin.id}/delete').get_data(as_text=True)
    admin_client.post(f'/config/users/{admin.id}/delete', data={'confirm_username': 'admin'})
    assert _get('admin').deleted_at is None
    from app.services import user_admin
    other = _user('segundo', 'admin')
    assert user_admin.check(admin, other) is None
    admin.is_active, other.is_active = True, False
    from app import db
    db.session.commit()
    assert 'única' in user_admin.check(admin, other)


def test_failed_delete_leaves_everything(app, monkeypatch):
    from app.services import user_admin
    u = _user('intacto')
    actor = _get('admin')
    monkeypatch.setattr(user_admin, 'open_work', lambda x: 3)
    with pytest.raises(user_admin.UserAdminError):
        user_admin.delete(u, actor)
    assert _get('intacto').is_active
