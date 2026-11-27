"""Rutas alternas, arranque sin conexión y sincronización de pendientes."""
import os
import sqlite3
import subprocess
import sys

import pytest

import data_paths
from conftest import ROOT, login, png

A, B = r'\\servidor\Mantenimiento\SAMI', r'\\192.168.1.20\Mantenimiento\SAMI'
ALIAS = {'SAMI_SERVER_ALIASES': 'servidor=192.168.1.20'}


@pytest.fixture(autouse=True)
def _alias(monkeypatch):
    # El producto no trae servidores fijos; las pruebas declaran su equivalencia como lo haría sami.env
    monkeypatch.setenv('SAMI_SERVER_ALIASES', ALIAS['SAMI_SERVER_ALIASES'])


def _fake(monkeypatch, states):
    def probe(path, timeout=6):
        base = {'path': path, 'ok': False, 'exists': False, 'share': False, 'identity': None, 'has_db': False, 'reason': 'x'}
        base.update(states.get(path, {}))
        return base
    monkeypatch.setattr(data_paths, 'probe', probe)


OK = {'ok': True, 'exists': True, 'share': True, 'has_db': True, 'reason': ''}


def test_candidates_try_the_name_then_the_ip():
    assert data_paths.candidates(A, ALIAS) == [A, B]
    assert data_paths.candidates(B, ALIAS) == [B, A]
    assert data_paths.candidates(A, {}) == [A]                    # sin equivalencias configuradas ni aprendidas
    assert data_paths.candidates(A, {'SAMI_SERVER_ALIASES': '', 'SAMI_DATA_ALTERNATES': r'\\otro\x\SAMI'}) == [A, r'\\otro\x\SAMI']
    assert data_paths.candidates(r'C:\datos', {}) == [r'C:\datos']


def test_uses_the_ip_when_the_name_fails(monkeypatch, tmp_path):
    _fake(monkeypatch, {B: {**OK, 'identity': 'abc'}})
    data_paths.save_cache(str(tmp_path), {'primary': A, 'identity': 'abc'})
    r = data_paths.resolve(A, str(tmp_path), ALIAS, log=lambda *_: None)
    assert r['online'] and r['path'] == B


def test_prefers_the_primary(monkeypatch, tmp_path):
    _fake(monkeypatch, {A: {**OK, 'identity': 'abc'}, B: {**OK, 'identity': 'abc'}})
    assert data_paths.resolve(A, str(tmp_path), ALIAS, log=lambda *_: None)['path'] == A


def test_never_uses_a_different_folder(monkeypatch, tmp_path):
    _fake(monkeypatch, {B: {**OK, 'identity': 'OTRA'}})
    data_paths.save_cache(str(tmp_path), {'primary': A, 'identity': 'abc'})
    r = data_paths.resolve(A, str(tmp_path), ALIAS, log=lambda *_: None)
    assert r['online'] is False and 'identidad distinta' in r['tried'][1]['reason']
    # Tampoco una carpeta vacía cuando ya se conocían los datos
    _fake(monkeypatch, {B: {**OK, 'has_db': False}})
    assert data_paths.resolve(A, str(tmp_path), ALIAS, log=lambda *_: None)['online'] is False


def test_new_installation_prefers_the_server_that_already_has_data(monkeypatch, tmp_path):
    _fake(monkeypatch, {A: {'ok': True, 'share': True, 'exists': False, 'reason': ''}, B: {**OK}})
    assert data_paths.resolve(A, str(tmp_path), ALIAS, log=lambda *_: None)['path'] == B


def test_nothing_is_created_when_the_server_is_down(tmp_path):
    made = []
    real = os.makedirs
    path = r'\\servidor-que-no-existe.invalid\x\SAMI'
    try:
        os.makedirs = lambda p, *a, **k: (made.append(p), real(p, *a, **k))[1] if not str(p).startswith('\\\\') else made.append(p)
        r = data_paths.resolve(path, str(tmp_path), {}, log=lambda *_: None)
    finally:
        os.makedirs = real
    assert r['online'] is False and not [m for m in made if str(m).startswith('\\\\')]


def test_identity_is_created_once(monkeypatch, tmp_path):
    monkeypatch.setattr(data_paths, 'is_unc', lambda p: True)
    folder, local = tmp_path / 'datos', tmp_path / 'local'
    folder.mkdir()
    one = data_paths.ensure_identity(str(folder), str(local), A)
    assert one and data_paths.ensure_identity(str(folder), str(local), A) == one
    assert data_paths.load_cache(str(local))['identity'] == one


@pytest.mark.parametrize('with_mirror', [False, True])
def test_starts_without_the_server(tmp_path, with_mirror):
    """El error reportado: WinError 53 al arrancar. Ahora arranca, con o sin copia local."""
    local = tmp_path / 'local'
    local.mkdir()
    if with_mirror:
        (local / 'espejo').mkdir()
        env = {**os.environ, 'SAMI_LOCAL_DIR': str(tmp_path / 'x'), 'SAMI_DATA_DIR': str(tmp_path / 'seed'), 'DB_ENGINE': 'sqlite',
               'SCHEDULER_ENABLED': '0'}
        code = ("from config import config\nfrom app import create_app\napp=create_app(config['production'])\n"
                "with app.app_context():\n from app.services.bootstrap import initialize\n initialize('admin','Admin123!','a@b.c')\n")
        subprocess.run([sys.executable, '-X', 'utf8', '-c', code], cwd=ROOT, env=env, check=True, capture_output=True, timeout=120)
        src = sqlite3.connect(str(tmp_path / 'seed' / 'sami.db'))
        dst = sqlite3.connect(str(local / 'espejo' / 'sami.db'))
        src.backup(dst)
        dst.close(); src.close()
    env = {**os.environ, 'SAMI_LOCAL_DIR': str(local), 'SAMI_DATA_DIR': r'\\servidor-que-no-existe.invalid\Mtto_Prod\SAMI',
           'DB_ENGINE': 'sqlite', 'SAMI_DEV_LOCAL_LOGIN': '1', 'PYTHONIOENCODING': 'utf-8'}
    code = r'''
from config import config
import config as c
from app import create_app
app = create_app(config['production'])
assert c.DATA_OFFLINE and app.config['DATA_OFFLINE']
assert app.config['SCHEDULER_ENABLED'] is False
cl = app.test_client()
r = cl.get('/auth/login')
print('LOGIN', r.status_code)
if app.config['DATA_MIRROR']:
    r = cl.post('/auth/login', data={'username': 'admin', 'password': 'Admin123!'})
    assert r.status_code == 302, r.data[:300]
    page = cl.get('/', follow_redirects=True)
    assert page.status_code == 200 and 'Sin conexión al servidor' in page.get_data(as_text=True)
    r = cl.post('/incidents/new', data={'title': 'Fuga de aire'})
    assert r.headers['Location'].endswith('/config/sync')
    assert 'Fuga de aire' in cl.get('/config/sync').get_data(as_text=True)
    assert cl.post('/equipment/create', data={'code': 'X', 'name': 'X'}).status_code == 302
    from app.models.equipment import Equipment
    with app.app_context():
        assert Equipment.query.count() == 0
        from app.blueprints.incidents.models import Incident
        assert Incident.query.count() == 0
else:
    assert r.status_code == 503 and 'Sin acceso a la carpeta de datos' in r.get_data(as_text=True)
print('BIEN')
'''
    out = subprocess.run([sys.executable, '-X', 'utf8', '-c', code], cwd=ROOT, env=env, capture_output=True, text=True,
                         encoding='utf-8', timeout=180)
    assert out.stdout.strip().endswith('BIEN'), out.stdout[-800:] + out.stderr[-1500:]


# --------------------------------------------------------------------------- pendientes
@pytest.fixture()
def outbox(app, monkeypatch, tmp_path):
    import config
    from app.core import offline
    monkeypatch.setattr(config, 'LOCAL_DIR', str(tmp_path))
    with app.test_request_context('/'):
        yield offline


def _queue_incident(offline, title='Fuga', equipment=None, files=(), user='admin'):
    from app.models.user import User
    u = User.query.filter_by(username=user).one()
    data = {'title': title}
    ctx = {}
    if equipment:
        data['equipment_id'] = str(equipment.id)
        ctx['equipment_code'] = equipment.code
    from werkzeug.datastructures import FileStorage
    fs = [FileStorage(stream=f[0], filename=f[1], content_type='image/png') for f in files]
    return offline.queue('incident', data, fs, u, ctx)


def test_sync_registers_once_and_verifies_files(outbox, plant):
    from app import db
    from app.blueprints.incidents.models import Incident
    from app.core.models import SyncOperation
    from app.models.equipment import Equipment
    eq = db.session.get(Equipment, plant['a'])
    op = _queue_incident(outbox, 'Fuga en prensa', eq, [png('a.png')])
    assert outbox.pending_count() == 1
    assert outbox.sync_all() == {'sincronizado': 1}
    item = outbox.load_item(op)
    assert item['state'] == 'sincronizado' and 'Registrado como' in item['message']
    inc = Incident.query.filter_by(title='Fuga en prensa').one()
    assert len(inc.attachments) == 1 and inc.equipment_id == eq.id
    # Repetir (por ejemplo, se fue la luz justo después de guardar) no duplica
    outbox._set(op, state='pendiente')
    assert outbox.sync_all() == {'sincronizado': 1}
    assert Incident.query.filter_by(title='Fuga en prensa').count() == 1 and SyncOperation.query.count() == 1


def test_not_synchronized_until_files_are_really_there(outbox, monkeypatch):
    from app.blueprints.incidents.models import Incident
    from app.storage import static_path
    op = _queue_incident(outbox, 'Con foto', None, [png('a.png')])
    real = outbox._apply_incident

    def loses_file(item, user):
        r = real(item, user)
        os.remove(static_path(Incident.query.filter_by(title='Con foto').one().attachments[0].file_path))
        return r
    monkeypatch.setitem(outbox.APPLY, 'incident', loses_file)
    assert outbox.sync_all() == {'error': 1}
    item = outbox.load_item(op)
    assert item['state'] == 'error' and 'Faltan archivos' in item['message']
    assert os.path.exists(os.path.join(outbox.outbox_dir(), op, item['files'][0]['name']))   # no se perdió


def test_conflicts_wait_for_a_person(outbox, plant):
    from app import db
    from app.models.equipment import Equipment
    from app.models.work_order import WorkOrder
    from app.models.user import User
    eq = Equipment(code='TMP-1', name='x')
    order = WorkOrder(number='OT-9', problem_description='x', status='in_progress')
    db.session.add_all([eq, order])
    db.session.commit()
    a = _queue_incident(outbox, 'Equipo borrado', eq)
    admin = User.query.filter_by(username='admin').one()
    from werkzeug.datastructures import FileStorage
    f = png('b.png')
    b = outbox.queue('order_evidence', {'order_id': order.id, 'description': 'd'},
                     [FileStorage(stream=f[0], filename=f[1], content_type='image/png')], admin, {'number': 'OT-9'})
    c = _queue_incident(outbox, 'De otra persona', user='tecnico1')
    User.query.filter_by(username='tecnico1').one().is_active = False
    order.status = 'closed'
    db.session.delete(eq)
    db.session.commit()
    assert outbox.sync_all() == {'conflicto': 3}
    assert 'ya no existe' in outbox.load_item(a)['message']
    assert 'se cerró' in outbox.load_item(b)['message']
    assert 'activa' in outbox.load_item(c)['message']
    # Resuelto el motivo, al reintentar se registra
    order.status = 'in_progress'
    db.session.commit()
    outbox._set(b, state='pendiente')
    assert outbox.sync_all(only=b) == {'sincronizado': 1}
    assert len(db.session.get(WorkOrder, order.id).attachments) == 1


def test_damaged_file_is_not_sent(outbox):
    op = _queue_incident(outbox, 'Dañado', None, [png('a.png')])
    item = outbox.load_item(op)
    with open(os.path.join(outbox.outbox_dir(), op, item['files'][0]['name']), 'wb') as fh:
        fh.write(b'otra cosa')
    assert outbox.sync_all() == {'conflicto': 1}


def test_half_written_capture_is_ignored(outbox):
    os.makedirs(os.path.join(outbox.outbox_dir(), 'abc.nuevo'))
    assert outbox.items() == []


def test_page_and_permissions(app, admin_client, client, monkeypatch, tmp_path):
    import config
    from app.core import offline
    monkeypatch.setattr(config, 'LOCAL_DIR', str(tmp_path))
    with app.test_request_context('/'):
        op = _queue_incident(offline, 'Del admin')
    assert 'Del admin' in admin_client.get('/config/sync').get_data(as_text=True)
    client.get('/auth/logout')
    login(client, 'tecnico1', 'Tec123!')
    assert 'Del admin' not in client.get('/config/sync').get_data(as_text=True)
    assert client.post('/config/sync', data={'action': 'discard', 'op_id': op}).status_code == 403
    assert client.post('/config/sync', data={'action': 'paths'}).status_code == 403
    client.get('/auth/logout')
    login(client)
    r = client.post('/config/sync', data={'action': 'paths', 'data_alternates': 'C:\\x'}, follow_redirects=True)
    assert 'Revisa el formato' in r.get_data(as_text=True)
    client.post('/config/sync', data={'action': 'paths', 'data_alternates': '', 'server_aliases': 'servidor=192.168.1.20'})
    assert 'SAMI_SERVER_ALIASES=servidor=192.168.1.20' in (tmp_path / 'sami.env').read_text(encoding='utf-8')
    client.post('/config/sync', data={'action': 'send'})
    with app.test_request_context('/'):
        assert offline.load_item(op)['state'] == 'sincronizado'


def test_losing_the_server_shows_a_page_and_switches(app, monkeypatch):
    import config
    from sqlalchemy.exc import OperationalError
    from app.core import offline
    switched = []
    offline._switching.clear()
    app.config['SAMI_RESTART'] = lambda: switched.append(1)
    monkeypatch.setattr(config, 'DATA_IS_NETWORK', True)
    monkeypatch.setattr(data_paths, 'probe', lambda *a, **k: {'ok': False})
    app.config['PROPAGATE_EXCEPTIONS'] = False

    def boom():
        raise OperationalError('select', {}, Exception('unable to open database file'))
    monkeypatch.setitem(app.view_functions, 'auth.login', boom)
    r = app.test_client().get('/auth/login')
    assert r.status_code == 503 and 'Se perdió la conexión' in r.get_data(as_text=True) and switched == [1]
    offline._switching.clear()


def test_learns_the_server_ip_and_uses_it_later(monkeypatch, tmp_path):
    """Genérico: sin servidores fijos, la IP del servidor se aprende cuando el nombre responde."""
    monkeypatch.delenv('SAMI_SERVER_ALIASES', raising=False)
    _fake(monkeypatch, {A: {**OK, 'identity': 'abc'}})
    monkeypatch.setattr(data_paths, 'learn_address', lambda host, timeout=3: '192.168.1.20' if host == 'servidor' else None)
    data_paths.resolve(A, str(tmp_path), env={}, log=lambda *a: None)
    assert data_paths.load_cache(str(tmp_path))['learned_aliases'] == {'servidor': '192.168.1.20'}
    _fake(monkeypatch, {B: {**OK, 'identity': 'abc'}})                 # después el nombre ya no responde
    data_paths.save_cache(str(tmp_path), {**data_paths.load_cache(str(tmp_path)), 'primary': A, 'identity': 'abc'})
    result = data_paths.resolve(A, str(tmp_path), env={}, log=lambda *a: None)
    assert result['online'] and result['path'] == B
