import io
import os
import sys
import tempfile

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

_TMP = tempfile.mkdtemp(prefix='sami_test_')
os.environ['SAMI_DATA_DIR'] = _TMP
os.environ['SCHEDULER_ENABLED'] = '0'
os.environ.pop('LDAP_ENABLED', None)
os.environ['SAMI_DEV_LOCAL_LOGIN'] = '1'  # sólo pruebas: el programa instalado ignora esta variable

# ---------------------------------------------------------------------------------------------------------
# Una sola corrida de pruebas a la vez en esta PC. Dos o más suites simultáneas (p. ej. una que se quedó en
# segundo plano) compiten por disco, red y candados de la base y producen cientos de errores falsos.
# SAMI_TEST_PARALLEL=1 lo desactiva a propósito.
# ---------------------------------------------------------------------------------------------------------
_LOCK = os.path.join(tempfile.gettempdir(), 'sami_pytest.lock')


def _pid_alive(pid):
    if pid <= 0:
        return False
    if os.name == 'nt':
        import ctypes
        kernel32 = ctypes.windll.kernel32
        handle = kernel32.OpenProcess(0x1000, False, pid)        # PROCESS_QUERY_LIMITED_INFORMATION
        if not handle:
            return False
        code = ctypes.c_ulong()
        kernel32.GetExitCodeProcess(handle, ctypes.byref(code))
        kernel32.CloseHandle(handle)
        return code.value == 259                                  # STILL_ACTIVE
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def pytest_configure(config):
    if os.environ.get('SAMI_TEST_PARALLEL') == '1' or hasattr(config, 'workerinput'):
        return
    for _ in range(2):
        try:
            fd = os.open(_LOCK, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            os.write(fd, f'{os.getpid()}\n{ROOT}'.encode())
            os.close(fd)
            config._sami_lock = True
            return
        except FileExistsError:
            try:
                owner = int(open(_LOCK, encoding='utf-8').read().split()[0])
            except (OSError, ValueError, IndexError):
                owner = 0
            if _pid_alive(owner) and owner != os.getpid():
                pytest.exit(f'Ya hay otra corrida de pruebas de SAMI en esta PC (proceso {owner}). Espera a que termine '
                            f'o deténla; dos corridas a la vez dan errores falsos. (SAMI_TEST_PARALLEL=1 para omitir)',
                            returncode=4)
            try:
                os.remove(_LOCK)                                  # candado viejo de una corrida que ya murió
            except OSError:
                pass


def pytest_unconfigure(config):
    if getattr(config, '_sami_lock', False):
        try:
            os.remove(_LOCK)
        except OSError:
            pass


PNG = (b'\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x06\x00\x00\x00\x1f\x15\xc4\x89'
       b'\x00\x00\x00\rIDATx\x9cc\xf8\xff\xff?\x00\x05\xfe\x02\xfe\xa7\x35\x81\x84\x00\x00\x00\x00IEND\xaeB`\x82')


def png(name='foto.png'):
    return (io.BytesIO(PNG), name)


@pytest.fixture()
def app():
    from config import TestingConfig

    import uuid
    db_file = os.path.join(_TMP, f'test_{uuid.uuid4().hex[:8]}.db').replace(os.sep, '/')

    class Cfg(TestingConfig):
        SQLALCHEMY_DATABASE_URI = 'sqlite:///' + db_file
        UPLOAD_FOLDER = os.path.join(_TMP, 'uploads')
        LOG_FOLDER = os.path.join(_TMP, 'logs')
        WTF_CSRF_ENABLED = False

    from app import create_app, db
    application = create_app(Cfg)
    with application.app_context():
        from app.services.bootstrap import initialize
        initialize('admin', 'Admin123!', 'admin@test.local')
        from app.models.user import User
        tech = User(username='tecnico1', email='t1@test.local', role='tecnico', is_active=True)
        tech.set_password('Tec123!')
        db.session.add(tech)
        db.session.commit()
        yield application
        db.session.remove()
        db.drop_all()


@pytest.fixture()
def client(app):
    return app.test_client()


def login(client, username='admin', password='Admin123!'):
    return client.post('/auth/login', data={'username': username, 'password': password}, follow_redirects=False)


@pytest.fixture()
def admin_client(client):
    resp = login(client)
    assert resp.status_code == 302, resp.data[:500]
    return client


@pytest.fixture()
def plant(app):
    """Dos equipos en un grupo preventivo mensual con una actividad y una refacción."""
    from app import db
    from app.models.equipment import Equipment
    from app.models.frequency_group import FrequencyGroup
    from app.models.preventive_activity import PreventiveActivity
    from app.services import schedule_service
    from app.blueprints.spare_parts.models import ActivitySparePart, InventoryStock, SparePart

    eq_a = Equipment(code='PR-01', name='Prensa 1', location='Línea 1')
    eq_b = Equipment(code='PR-02', name='Prensa 2', location='Línea 1')
    db.session.add_all([eq_a, eq_b])
    group = FrequencyGroup(name='Lubricación mensual', freq_type='months', freq_value=1, tolerance_days=2,
                           responsible_role='specialized', is_active=True)
    group.equipments = [eq_a, eq_b]
    db.session.add(group)
    db.session.flush()
    act = PreventiveActivity(name='Engrasar guías', group_id=group.id, is_active=True)
    db.session.add(act)
    grease = SparePart(code='CON-0001', name='Grasa EP2', item_type='consumable', unit='pieza', is_active=True)
    db.session.add(grease)
    db.session.flush()
    db.session.add(InventoryStock(spare_part_id=grease.id, warehouse='General', current_stock=10))
    db.session.add(InventoryStock(spare_part_id=grease.id, warehouse='Almacén 2', current_stock=5))
    db.session.add(ActivitySparePart(preventive_activity_id=act.id, spare_part_id=grease.id, quantity_required=2))
    db.session.commit()
    schedule_service.sync_group_schedules(group)
    return {'a': eq_a.id, 'b': eq_b.id, 'group': group.id, 'activity': act.id, 'grease': grease.id}
