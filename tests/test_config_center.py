"""Centro de configuración: perfiles/permisos, ajustes, seguridad de acceso, respaldos y restablecer a cero."""
import io
import os
import re
import zipfile
from datetime import datetime

from conftest import login, png


def _code(html):
    match = re.search(r'font-monospace fs-5">(\d{6})<', html)
    assert match, 'no se encontró el código de un solo uso'
    return match.group(1)


def test_profiles_seeded_and_menu_by_permission(app, client):
    from app.core.models import Profile
    assert {p.key for p in Profile.query} >= {'admin', 'supervisor', 'manager', 'line_leader', 'tecnico', 'viewer'}
    login(client)
    page = client.get('/').get_data(as_text=True) if False else client.get('/dashboard/').get_data(as_text=True) \
        if client.get('/dashboard/').status_code == 200 else client.get('/', follow_redirects=True).get_data(as_text=True)
    assert 'Todas las configuraciones' in page and 'Punto cero' in page and 'samiSidebar' in page
    client.get('/auth/logout')
    login(client, 'tecnico1', 'Tec123!')
    page = client.get('/', follow_redirects=True).get_data(as_text=True)
    assert 'Todas las configuraciones' not in page and 'Punto cero' not in page and 'Reportar un aviso' in page
    assert client.get('/config/users').status_code == 403
    assert client.get('/config/').status_code == 403


def test_permission_matrix_is_enforced(app, admin_client, client):
    from app.core.models import Profile
    tech = Profile.query.filter_by(key='tecnico').one()
    form = {f'p_{p.module}_{p.action}': '1' for p in tech.permissions if not (p.module == 'incidents' and p.action == 'crear')}
    form['name'] = tech.name
    assert admin_client.post(f'/config/profiles/{tech.id}', data=form).status_code == 302
    admin_client.get('/auth/logout')
    login(client, 'tecnico1', 'Tec123!')
    assert client.get('/incidents/').status_code == 200
    assert client.post('/incidents/new', data={'title': 'x'}).status_code == 403
    from app.core.models import AuditLog
    assert AuditLog.query.filter(AuditLog.action.like('Permisos del perfil%')).count() == 1


def test_custom_profile_assignment(app, admin_client):
    from app.models.user import User
    admin_client.post('/config/profiles/new', data={'name': 'Almacenista', 'key': 'almacenista', 'copy_from': 'viewer',
                                                    'base_role': 'viewer'})
    user = User.query.filter_by(username='tecnico1').one()
    admin_client.post(f'/config/users/{user.id}/update', data={'action': 'profile', 'profile': 'almacenista'})
    user = User.query.filter_by(username='tecnico1').one()
    assert user.role == 'viewer' and user.profile.key == 'almacenista'
    resp = admin_client.post('/config/users/new', data={'kind': 'ldap', 'username': 'IDEAR\\MLopez', 'profile': 'supervisor'})
    assert resp.status_code == 302
    new = User.query.filter_by(username='mlopez').one()
    assert new.password_hash.startswith('ldap$') and new.role == 'supervisor'


def test_generic_settings_save_and_apply(app, admin_client, client):
    resp = admin_client.post('/config/section/incidencias', data={
        'incidents.default_priority': 'high', 'incidents.categories': 'Eléctrica\nOtra cosa',
        'incidents.require_photo': '1'})
    assert resp.status_code == 302
    from app.core.settings_schema import cfg
    assert cfg('incidents.default_priority') == 'high' and cfg('incidents.require_photo') is True
    bad = admin_client.post('/config/section/sesiones', data={'security.session_minutes': '1'}, follow_redirects=True)
    assert 'debe estar entre' in bad.get_data(as_text=True)
    page = admin_client.get('/incidents/new').get_data(as_text=True)
    assert 'Otra cosa' in page
    no_photo = admin_client.post('/incidents/new', data={'title': 'Sin foto'}, follow_redirects=True)
    assert 'Adjunta al menos una foto' in no_photo.get_data(as_text=True)
    for key in ('general', 'acceso', 'operacion'):
        assert admin_client.get('/config/').status_code == 200
    for sec in ('empresa', 'regional', 'ldap', 'preventivos', 'calendario', 'pdf_general', 'respaldos', 'loto'):
        assert admin_client.get(f'/config/section/{sec}').status_code == 200, sec


def test_login_lockout_and_unlock(app, client, admin_client):
    from app.models.user import User
    admin_client.get('/auth/logout')
    for _ in range(5):
        client.post('/auth/login', data={'username': 'tecnico1', 'password': 'mal'})
    locked = client.post('/auth/login', data={'username': 'tecnico1', 'password': 'Tec123!'}, follow_redirects=True)
    assert 'bloqueada' in locked.get_data(as_text=True)
    login(client)
    user = User.query.filter_by(username='tecnico1').one()
    client.post(f'/config/users/{user.id}/update', data={'action': 'unlock'})
    client.get('/auth/logout')
    assert login(client, 'tecnico1', 'Tec123!').status_code == 302


def test_backup_and_restore(app, admin_client, plant):
    from app.models.equipment import Equipment
    from app import db
    resp = admin_client.post('/config/backups/create', data={'include_files': '1'})
    assert resp.status_code == 302
    from app.core.backup import list_backups, backup_dir
    backups = list_backups()
    assert backups and backups[0]['manifest']['tables']['equipment'] == 2
    with zipfile.ZipFile(os.path.join(backup_dir(), backups[0]['filename'])) as zf:
        assert {'manifest.json', 'database/sami.db', 'database/data.json'} <= set(zf.namelist())
    db.session.add(Equipment(code='NUEVO', name='Después del respaldo'))
    db.session.commit()
    page = admin_client.get('/config/backups').get_data(as_text=True)
    wrong = admin_client.post('/config/backups/restore', data={'filename': backups[0]['filename'], 'code': '000000',
                                                               'password': 'Admin123!'}, follow_redirects=True)
    assert 'incorrectos' in wrong.get_data(as_text=True)
    page = admin_client.get('/config/backups').get_data(as_text=True)
    resp = admin_client.post('/config/backups/restore', data={'filename': backups[0]['filename'], 'code': _code(page),
                                                              'password': 'Admin123!', 'restore_files': '1'})
    assert resp.status_code == 302 and '/auth/login' in resp.headers['Location']
    db.session.remove()
    assert Equipment.query.filter_by(code='NUEVO').count() == 0
    assert Equipment.query.count() == 2
    kinds = {b['manifest'].get('kind') for b in list_backups()}
    assert 'pre-restore' in kinds


def test_scheduled_backup_runs_once_at_hour(app):
    from app.models.setting import Setting
    from app.core.backup import scheduled_backup_check, list_backups
    Setting.set('backup.hour', str(datetime.now().hour))
    first = scheduled_backup_check()
    second = scheduled_backup_check()
    assert first and second is None
    assert sum(1 for b in list_backups() if b['filename'].endswith('_auto.zip')) >= 1


def test_reset_requires_controls_and_scopes(app, admin_client, plant):
    from app.models.equipment import Equipment
    from app.models.work_order import WorkOrder
    from app.models.setting import Setting
    from app import db
    admin_client.post(f"/preventive/execute-group/{plant['group']}/{plant['a']}",
                      data={'completed_activities': [str(plant['activity'])]})
    assert WorkOrder.query.count() == 1
    page = admin_client.get('/config/reset').get_data(as_text=True)
    resp = admin_client.post('/config/reset', data={'scope': 'transactions', 'code': _code(page), 'phrase': 'RESTABLECER',
                                                    'password': 'Admin123!', 'ack': '1'}, follow_redirects=True)
    assert 'deshabilitada' in resp.get_data(as_text=True) and WorkOrder.query.count() == 1
    Setting.set('reset.enabled', 'true')
    page = admin_client.get('/config/reset').get_data(as_text=True)
    resp = admin_client.post('/config/reset', data={'scope': 'transactions', 'code': _code(page), 'phrase': 'RESTABLECER',
                                                    'password': 'Admin123!', 'ack': '1'})
    assert resp.status_code == 302
    db.session.expire_all()
    from flask import g
    g.pop('_login_user', None)
    assert WorkOrder.query.count() == 0 and Equipment.query.count() == 2
    from app.core.settings_schema import cfg
    assert cfg('reset.enabled') is False  # se deshabilita sola
    Setting.set('reset.enabled', 'true')
    page = admin_client.get('/config/reset').get_data(as_text=True)
    resp = admin_client.post('/config/reset', data={'scope': 'factory', 'code': _code(page), 'phrase': 'BORRAR TODO',
                                                    'password': 'Admin123!', 'ack': '1'})
    assert '/auth/login' in resp.headers['Location']
    db.session.expire_all()
    from flask import g
    g.pop('_login_user', None)
    from app.models.user import User
    from app.core.models import Profile
    assert [u.username for u in User.query] == ['admin'] and Equipment.query.count() == 0
    assert Profile.query.count() >= 6
    assert login(admin_client).status_code == 302


def test_pdfs_follow_settings(app, admin_client, plant):
    from app.models.setting import Setting
    Setting.set('pdf.paper', 'A4')
    Setting.set('pdf.labels_cols', '4')
    inc = admin_client.post('/incidents/new', data={'title': 'Ruido', 'photos': png()}, content_type='multipart/form-data')
    from app.blueprints.incidents.models import Incident
    pdf = admin_client.get(f'/incidents/{Incident.query.one().id}/pdf')
    assert pdf.status_code == 200 and pdf.data[:4] == b'%PDF'
    labels = admin_client.post('/qr/labels', data={'equipment_ids': [str(plant['a'])]})
    assert labels.data[:4] == b'%PDF'
    plan = admin_client.post(f"/documents/plans/generate/{plant['a']}")
    assert plan.status_code == 302
    assert admin_client.get('/config/system').status_code == 200
    assert admin_client.get('/config/audit').status_code == 200


def test_ldap_settings_from_config_center(app, admin_client):
    admin_client.post('/config/section/ldap', data={
        'ldap.enabled': '1', 'ldap.server': 'ldap://dc1, ldap://dc2', 'ldap.base_dn': 'DC=Idear,DC=local',
        'ldap.upn_suffix': 'idear.local', 'ldap.netbios': 'IDEAR', 'ldap.timeout': '7',
        'ldap.role_groups': 'supervisor:SAMI-Supervisores\nalmacen:Almacen-Planta', 'ldap.default_profile': 'viewer',
        'ldap.local_fallback': 'admin', 'ldap.auto_create': '1'})
    from app.services.ldap_auth import LdapSettings, _role_for
    settings = LdapSettings.load()
    assert settings.enabled and settings.servers == ['ldap://dc1', 'ldap://dc2'] and settings.timeout == 7
    assert settings.default_role == 'viewer'
    assert _role_for(['CN=Almacen-Planta,OU=G,DC=Idear,DC=local'], settings) == 'almacen'
