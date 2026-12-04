"""2.9: acceso sólo por LDAP, primer administrador, perfil bloqueado, sucesión, entrega y acceso en red."""
import os
import re
from datetime import datetime, timedelta

import pytest

from conftest import login


@pytest.fixture()
def ad(app, monkeypatch):
    """Directorio simulado. La contraseña de todos es 'Red'. Sin acceso local: como el programa instalado."""
    from app.services import ldap_auth

    class Directory:
        people = {}
        states = {}

    directory = Directory()
    directory.people, directory.states = {}, {}

    def fake(raw, password, settings=None, check_accounts=()):
        name = ldap_auth.normalize_username(raw)
        if name not in directory.people or password != 'Red':
            return ldap_auth.LdapResult('invalid', username=name)
        return ldap_auth.LdapResult('ok', username=name, **directory.people[name],
                                    accounts={k: v for k, v in directory.states.items() if k in check_accounts})
    monkeypatch.delenv('SAMI_DEV_LOCAL_LOGIN', raising=False)
    monkeypatch.setenv('LDAP_SERVER', 'ldap://dc.test')
    monkeypatch.setenv('LDAP_UPN_SUFFIX', 'idear.local')
    monkeypatch.setattr(ldap_auth, 'authenticate', fake)
    return directory


def _user(name):
    from app import db
    from app.models.user import User
    db.session.expire_all()
    return User.query.filter_by(username=name).one_or_none()


def _empty(app):
    """Deja la base como una instalación nueva: sin usuarios."""
    from app import db
    from app.core.models import AuditLog, UserProfile
    from app.models.user import User
    for model in (AuditLog, UserProfile):
        db.session.query(model).delete()
    for u in User.query.all():
        u.is_active = False
    db.session.commit()


def _enter(client, name):
    client.get('/auth/logout')
    return login(client, name, 'Red')


# --------------------------------------------------------------------------- acceso
def test_new_installation_has_no_users(app):
    from app import db
    db.drop_all()
    from app.models.user import User
    from app.services.bootstrap import initialize
    initialize(examples=False)
    from app.models.areas import Area
    from app.roadmap.models import RoadmapTask
    assert User.query.count() == 0 and Area.query.count() == 0 and RoadmapTask.query.count() == 0


def test_first_person_becomes_admin_and_second_does_not(app, client, ad):
    _empty(app)
    ad.people.update(ana={'full_name': 'Ana Ruiz', 'email': 'ana@idear.com'}, beto={'full_name': 'Beto'})
    assert 'Primer uso' in client.get('/auth/login').get_data(as_text=True)
    assert _enter(client, 'IDEAR\\Ana').status_code == 302
    assert _user('ana').role == 'admin' and _user('ana').password_hash.startswith('ldap$')
    assert _enter(client, 'beto').status_code == 302
    assert _user('beto').role == 'tecnico'
    from app.core.models import AuditLog
    assert AuditLog.query.filter_by(action='Primer administrador').count() == 1


def test_first_admin_only_from_the_host_computer(app, client, ad, monkeypatch):
    _empty(app)
    ad.people['ana'] = {'full_name': 'Ana'}
    from app.services import netinfo
    monkeypatch.setattr(netinfo, 'local_ips', lambda: ['10.0.0.5'])
    resp = client.post('/auth/login', data={'username': 'ana', 'password': 'Red'}, environ_base={'REMOTE_ADDR': '10.0.0.99'})
    assert resp.status_code == 200 and 'todavía no tiene administrador' in resp.get_data(as_text=True)
    assert _user('ana') is None
    # La propia PC, aunque entre por su dirección de red, sí puede
    resp = client.post('/auth/login', data={'username': 'ana', 'password': 'Red'}, environ_base={'REMOTE_ADDR': '10.0.0.5'})
    assert resp.status_code == 302 and _user('ana').role == 'admin'


def test_local_passwords_never_work(app, client, ad, monkeypatch):
    assert login(client, 'admin', 'Admin123!').status_code == 200
    import config
    from app.services import ldap_auth
    monkeypatch.setenv('SAMI_DEV_LOCAL_LOGIN', '1')
    monkeypatch.setattr(config, 'IS_FROZEN', True)
    assert ldap_auth.local_login_allowed() is False          # el instalado ignora la variable
    assert ldap_auth.LdapSettings.load().enabled is True     # y no se puede apagar LDAP
    monkeypatch.setenv('LDAP_ENABLED', 'false')
    assert ldap_auth.LdapSettings.load().enabled is True


def test_old_local_account_is_taken_over_by_the_directory(app, client, ad):
    ad.people['tecnico1'] = {'full_name': 'Técnico Uno'}
    ad.people['jefe'] = {'full_name': 'Jefe'}
    _enter(client, 'jefe')       # primera cuenta de red: administradora
    assert _enter(client, 'tecnico1').status_code == 302
    u = _user('tecnico1')
    assert u.password_hash.startswith('ldap$') and u.role == 'tecnico'


def test_directory_down_does_not_lock_accounts(app, client, ad, monkeypatch):
    from app.core.models import LoginAttempt
    from app.services import ldap_auth
    monkeypatch.setattr(ldap_auth, 'authenticate', lambda *a, **k: ldap_auth.LdapResult('unavailable', 'x'))
    for _ in range(6):
        assert 'conectada a la red' in login(client, 'ana', 'Red').get_data(as_text=True)
    assert LoginAttempt.query.filter_by(username='ana').count() == 0


# --------------------------------------------------------------------------- perfil y contraseñas
def test_profile_fields_from_directory_are_locked(app, client, ad):
    _empty(app)
    ad.people['ana'] = {'full_name': 'Ana Ruiz', 'email': 'ana@idear.com', 'department': 'Mtto', 'phone': '101'}
    _enter(client, 'ana')
    client.post('/admin/profile', data={'full_name': 'X', 'email': 'x@x.com', 'department': 'X', 'phone': '999',
                                        'mobile_phone': '555', 'username': 'x', 'new_password': 'Nueva123!',
                                        'confirm_password': 'Nueva123!'})
    u = _user('ana')
    assert (u.full_name, u.email, u.department, u.phone) == ('Ana Ruiz', 'ana@idear.com', 'Mtto', '101')
    assert u.mobile_phone == '555'                          # el directorio no lo tiene: sí se captura
    assert u.password_hash.startswith('ldap$')
    html = client.get('/admin/profile').get_data(as_text=True)
    assert 'name="mobile_phone"' in html and 'name="phone"' not in html and 'name="full_name"' not in html


def test_admin_cannot_change_username_or_password(app, client, ad):
    _empty(app)
    ad.people.update(ana={'full_name': 'Ana'}, beto={'full_name': 'Beto', 'email': 'beto@idear.com'})
    _enter(client, 'ana'); _enter(client, 'beto'); _enter(client, 'ana')
    beto = _user('beto'); before = beto.password_hash
    client.post(f'/admin/users/edit/{beto.id}', data={'username': 'otro', 'full_name': 'Otro', 'email': 'o@o.com',
                                                      'password': 'Nueva123!', 'role': 'supervisor', 'is_active': 'on'})
    client.post(f'/config/users/{beto.id}/update', data={'action': 'password', 'password': 'Nueva123!'})
    b = _user('beto')
    assert b is not None and b.full_name == 'Beto' and b.email == 'beto@idear.com' and b.password_hash == before
    assert b.role == 'supervisor'                           # lo que sí gestiona


def test_no_screen_offers_to_change_a_password(app):
    root = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'app', 'templates')
    allowed = {'login.html', 'auth/ldap_test.html', 'config/backups.html', 'config/reset.html', 'config/zero_point.html'}
    # 2.16: cuentas propias de SAMI para empresas sin LDAP; los campos sólo aparecen si están permitidas
    for f in ('config/users.html', 'admin/edit_user.html'):
        assert 'local_accounts' in open(os.path.join(root, f), encoding='utf-8').read(), f
    allowed |= {'config/users.html', 'admin/edit_user.html'}
    found = set()
    for folder, _, files in os.walk(root):
        for f in files:
            text = open(os.path.join(folder, f), encoding='utf-8').read()
            if f.endswith('.html') and re.search(r'type="password"|new_password|confirm_password', text):
                found.add(os.path.relpath(os.path.join(folder, f), root).replace(os.sep, '/'))
    # config/section.html sólo captura credenciales de servicios (correo)
    assert found - allowed <= {'config/section.html'}, found - allowed


# --------------------------------------------------------------------------- sucesión
def _setup_succession(client, ad):
    ad.people.update(ana={'full_name': 'Ana'}, beto={'full_name': 'Beto'}, caro={'full_name': 'Caro'})
    for n in ('ana', 'beto', 'caro', 'ana'):
        _enter(client, n)
    for n in ('beto', 'caro'):
        client.post('/config/succession', data={'action': 'add', 'successor_id': _user(n).id, 'successor_notes': 'x'})


def test_last_admin_cannot_be_removed(app, client, ad):
    _empty(app)
    _setup_succession(client, ad)
    from app import db
    ana = _user('ana')
    from app.services import succession
    assert succession.is_last_admin(ana)
    beto = _user('beto')
    client.post(f'/config/users/{beto.id}/update', data={'action': 'profile', 'profile': 'admin'})
    assert not succession.is_last_admin(_user('ana'))
    _enter(client, 'beto')
    client.post(f"/config/users/{ana.id}/update", data={'action': 'profile', 'profile': 'tecnico'})
    assert _user('ana').role == 'tecnico'
    client.post(f"/config/users/{beto.id}/update", data={'action': 'toggle'})
    client.post(f"/admin/users/edit/{beto.id}", data={'role': 'tecnico'})
    client.post(f"/admin/users/delete/{beto.id}")
    b = _user('beto')
    assert b.role == 'admin' and b.is_active
    # Ni un cambio de grupos en el directorio
    ad.people['beto']['role'] = 'tecnico'
    _enter(client, 'beto')
    assert _user('beto').role == 'admin'
    db.session.rollback()


def test_successor_cannot_assume_while_admin_is_available(app, client, ad):
    _empty(app)
    _setup_succession(client, ad)
    resp = _enter(client, 'beto')
    assert 'assume' not in resp.headers['Location']
    client.post('/auth/assume', data={'accept': '1'})
    assert _user('beto').role == 'tecnico'


def test_successor_assumes_when_admin_left(app, client, ad):
    _empty(app)
    _setup_succession(client, ad)
    ad.states['ana'] = 'disabled'
    # El segundo de la lista espera su turno
    resp = _enter(client, 'caro')
    assert 'assume' not in resp.headers['Location']
    client.post('/auth/assume', data={'accept': '1'})
    assert _user('caro').role == 'tecnico'
    resp = _enter(client, 'beto')
    assert resp.headers['Location'].endswith('/auth/assume')
    assert 'desactivada en el directorio' in client.get('/auth/assume').get_data(as_text=True)
    client.post('/auth/assume', data={})
    assert _user('beto').role == 'tecnico'                  # falta confirmar
    client.post('/auth/assume', data={'accept': '1'})
    assert _user('beto').role == 'admin' and _user('ana').role == 'admin'
    from app.models.notification import Notification
    assert Notification.query.filter_by(user_id=_user('ana').id).filter(Notification.title.contains('administrador')).count() == 1


def test_successor_assumes_after_inactivity_and_admin_return_stops_it(app, client, ad):
    from app import db
    from app.services import succession
    _empty(app)
    _setup_succession(client, ad)
    ana = _user('ana')
    ana.last_login = datetime.utcnow() - timedelta(days=100)
    db.session.commit()
    assert succession.may_assume(_user('beto'))[0]
    _enter(client, 'ana')
    assert not succession.may_assume(_user('beto'))[0]


def test_outsider_cannot_assume(app, client, ad):
    _empty(app)
    _setup_succession(client, ad)
    ad.people['dany'] = {'full_name': 'Dany'}
    ad.states['ana'] = 'disabled'
    _enter(client, 'dany')
    client.post('/auth/assume', data={'accept': '1'})
    assert _user('dany').role == 'tecnico'
    assert client.get('/config/succession').status_code == 403


def test_inherit_command_is_last_resort(app, client, ad):
    from app.services import succession
    _empty(app)
    _setup_succession(client, ad)
    ok, msg = succession.inherit_by_command('IDEAR\\nuevo')
    assert not ok and 'ana' in msg and _user('nuevo') is None
    succession.save_states({'ana': 'missing'})
    from app import db
    _user('ana').last_login = datetime.utcnow() - timedelta(minutes=5)
    db.session.commit()
    ok, _ = succession.inherit_by_command('IDEAR\\nuevo')
    assert ok and _user('nuevo').role == 'admin'


def test_directory_errors_never_mark_someone_as_gone():
    from app.services.ldap_auth import _account_states

    class Broken:
        entries = []

        def search(self, *a, **k):
            raise RuntimeError('sin permiso')
    assert _account_states(Broken(), 'DC=x', ['ana'], str) == {}


# --------------------------------------------------------------------------- entrega
def test_handover_moves_open_work_and_keeps_history(app, client, ad, plant):
    from app import db
    from app.models.activity_responsible import ActivityResponsible
    from app.models.frequency_group import FrequencyGroup
    from app.models.work_order import WorkOrder
    _empty(app)
    _setup_succession(client, ad)
    beto, caro = _user('beto').id, _user('caro').id
    db.session.add_all([
        WorkOrder(number='A1', problem_description='x', assigned_to_id=beto, created_by_id=beto, status='assigned'),
        WorkOrder(number='A2', problem_description='x', assigned_to_id=beto, created_by_id=beto, status='closed',
                  closed_at=datetime.utcnow()),
        ActivityResponsible(activity_id=plant['activity'], user_id=beto),
        ActivityResponsible(activity_id=plant['activity'], user_id=caro)])
    db.session.get(FrequencyGroup, plant['group']).assigned_to_id = beto
    db.session.commit()
    page = client.get(f'/config/handover?usuario={beto}').get_data(as_text=True)
    assert 'Órdenes de trabajo abiertas' in page
    resp = client.post('/config/handover', data={'from_user': beto, 'to_user': caro, 'deactivate': '1',
                                                 'kinds': ['work_orders', 'groups', 'activities']})
    assert resp.status_code == 302
    db.session.expire_all()
    assert WorkOrder.query.filter_by(number='A1').one().assigned_to_id == caro
    assert WorkOrder.query.filter_by(number='A1').one().created_by_id == beto
    assert WorkOrder.query.filter_by(number='A2').one().assigned_to_id == beto
    assert db.session.get(FrequencyGroup, plant['group']).assigned_to_id == caro
    assert ActivityResponsible.query.filter_by(activity_id=plant['activity']).count() == 1
    assert _user('beto').is_active is False


# --------------------------------------------------------------------------- red
def test_network_mode_is_saved_keeping_the_rest(app, client, ad, monkeypatch, tmp_path):
    import config
    from app.services import netinfo
    _empty(app)
    ad.people.update(ana={'full_name': 'Ana'}, beto={'full_name': 'Beto'})
    monkeypatch.setenv('HOST', '127.0.0.1'); monkeypatch.delenv('NET_SHARE', raising=False)
    _enter(client, 'ana')
    monkeypatch.setattr(config, 'LOCAL_DIR', str(tmp_path))
    (tmp_path / 'sami.env').write_text('# nota\nPORT=5000\nHOST=0.0.0.0\nSAMI_DATA_DIR=\\\\srv\\x\n', encoding='utf-8')
    assert client.post('/auth/devices', data={'net_mode': 'red'}).status_code == 302
    text = (tmp_path / 'sami.env').read_text(encoding='utf-8')
    assert 'NET_SHARE=https' in text and 'HOST=127.0.0.1' in text and '# nota' in text and 'SAMI_DATA_DIR=\\\\srv\\x' in text
    assert f'BASE_URL=https://{netinfo.hostname()}:5443' in text and text.count('HOST=') == 1
    # Desde otra PC, o sin ser administrador, no se puede cambiar
    assert client.post('/auth/devices', data={'net_mode': 'solo'}, environ_base={'REMOTE_ADDR': '10.9.9.9'}).status_code == 403
    _enter(client, 'beto')
    assert client.post('/auth/devices', data={'net_mode': 'solo'}).status_code == 403
    page = client.get('/auth/devices').get_data(as_text=True)
    assert 'este mismo equipo' in page


def test_https_certificate_and_server(app, monkeypatch, tmp_path):
    import socket
    import ssl
    import urllib.request
    import config
    import sami_server
    from app.services import netinfo
    monkeypatch.setattr(config, 'LOCAL_DIR', str(tmp_path))
    monkeypatch.setattr(netinfo, '_restrict', lambda f: None)
    with socket.socket() as s:
        s.bind(('127.0.0.1', 0))
        free = s.getsockname()[1]
    monkeypatch.setattr(netinfo, 'https_port', lambda: free)
    cert, key = netinfo.certificate()
    first = open(cert, 'rb').read()
    assert netinfo.certificate() == (cert, key) and open(cert, 'rb').read() == first  # no cambia en cada arranque
    server = sami_server._serve_https(app, 10 ** 6)
    try:
        # 2.23: se confía en la autoridad local de SAMI (la que se instala en los celulares), no en el certificado
        ctx = ssl.create_default_context(cafile=netinfo.ca_certificate())   # válido para localhost y 127.0.0.1
        with urllib.request.urlopen(f'https://127.0.0.1:{free}/auth/login', context=ctx, timeout=20) as resp:
            assert resp.status == 200 and 'Iniciar sesión' in resp.read().decode()
    finally:
        server.stop()      # si no, sus hilos dejan la corrida de pruebas colgada al terminar


def test_menu_button_is_not_handled_by_bootstrap_twice():
    root = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'app', 'templates')
    html = open(os.path.join(root, 'base.html'), encoding='utf-8').read()
    button = re.search(r'<button[^>]*id="samiSidebarToggle"[^>]*>', html, re.S).group(0)
    assert 'data-bs-toggle' not in button


def test_bad_ldap_server_is_warned(app, admin_client):
    page = admin_client.post('/config/section/ldap', data={
        'ldap.enabled': '1', 'ldap.server': 'ldap://127.0.0.1:1', 'ldap.timeout': '5', 'ldap.default_profile': 'tecnico',
        'ldap.auto_create': '1'}, follow_redirects=True).get_data(as_text=True)
    assert 'restaurar-acceso' in page
    from app.services import ldap_auth
    assert ldap_auth.restore_access() > 0


@pytest.mark.parametrize('code,text', [('52e', 'incorrectos'), ('775', 'bloqueada'), ('532', 'venció'), ('773', 'cambiar')])
def test_wrong_password_is_not_server_down(code, text, monkeypatch):
    """Active Directory rechaza con un resultado 49: es contraseña equivocada, no «servidor caído»."""
    import ldap3
    from ldap3.core.exceptions import LDAPInvalidCredentialsResult
    from app.services import ldap_auth

    class Conn:
        def __init__(self, *a, **k):
            pass

        def bind(self):
            raise LDAPInvalidCredentialsResult(result=49, description='invalidCredentials',
                                               message=f'80090308: LdapErr: comment: AcceptSecurityContext error, data {code}, v3839')
    monkeypatch.setattr(ldap3, 'Connection', Conn)
    res = ldap_auth.authenticate('ana', 'x', ldap_auth.LdapSettings(enabled=True, servers=['ldap://dc.test']))
    assert res.status == 'invalid' and text in res.message


def test_failed_passwords_lock_the_account(app, client, ad):
    ad.people['ana'] = {'full_name': 'Ana'}
    for _ in range(5):
        client.post('/auth/login', data={'username': 'ana', 'password': 'mala'})
    assert 'bloqueada temporalmente' in login(client, 'ana', 'Red').get_data(as_text=True)


def test_busy_port_is_replaced_on_install(app, monkeypatch, tmp_path):
    import socket
    import config
    from app.services import netinfo
    monkeypatch.setattr(config, 'LOCAL_DIR', str(tmp_path))
    monkeypatch.setenv('HOST', '127.0.0.1')
    monkeypatch.setenv('NET_SHARE', 'https')
    with socket.socket() as s:
        s.bind(('127.0.0.1', 0))
        s.listen()
        busy = s.getsockname()[1]
        monkeypatch.setenv('PORT', str(busy))
        web, tls = netinfo.choose_ports()
    assert web != busy
    text = (tmp_path / 'sami.env').read_text(encoding='utf-8')
    assert f'PORT={web}' in text and f'BASE_URL=https://{netinfo.hostname()}:{tls}' in text


def test_first_person_may_be_an_inactive_account_from_before(app, client, ad):
    """Base con cuentas de versiones anteriores desactivadas: la primera cuenta de red se reactiva como administradora."""
    _empty(app)
    ad.people['tecnico1'] = {'full_name': 'Técnico Uno'}
    assert _enter(client, 'tecnico1').status_code == 302
    u = _user('tecnico1')
    assert u.is_active and u.role == 'admin' and u.password_hash.startswith('ldap$')


def test_package_never_includes_uploaded_files():
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    spec = open(os.path.join(root, 'sami.spec'), encoding='utf-8').read()
    assert "('app/static', 'app/static')" not in spec and "('app/static/uploads'" not in spec


def test_server_log_never_blocks_startup(tmp_path, monkeypatch):
    """Instalado «para todos», el log de C:\ProgramData\SAMI lo crea el administrador; si el usuario no puede
    escribirlo, SAMI debe usar otro log y arrancar (antes: PermissionError y ventana de error)."""
    import builtins
    import sys
    import sami_server
    blocked = str(tmp_path / 'data' / 'logs' / 'servidor.log')
    real_open = builtins.open

    def fake_open(path, *a, **k):
        if str(path) == blocked:
            raise PermissionError(13, 'Permission denied', path)
        return real_open(path, *a, **k)

    monkeypatch.setattr(builtins, 'open', fake_open)
    monkeypatch.setenv('USERNAME', 'operador1')
    monkeypatch.setattr(sys, 'stdout', None)
    monkeypatch.setattr(sys, 'stderr', None)
    sami_server._redirect_output(str(tmp_path / 'data'))
    assert sys.stdout is not None and sys.stderr is not None
    assert sys.stdout.name.endswith('servidor_operador1.log')
    sys.stdout.close()


def test_installer_grants_users_on_programdata():
    import os
    iss = open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'installer', 'sami.iss'),
               encoding='utf-8').read()
    assert '*S-1-5-32-545:(OI)(CI)M' in iss and 'GrantUsers();' in iss
