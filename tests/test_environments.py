"""Entornos: Producción, Pruebas y Capacitación (carpeta, puerto, cookies, copia y selector)."""
import json
import os
import sqlite3
import subprocess
import sys
import zipfile

import pytest

from conftest import login

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def test_environment_derivation_and_overrides(monkeypatch):
    import config
    envs = {e['key']: e for e in config.environment_list(base_data_dir='\\\\mercury\\Mtto_Prod\\SAMI', base_port=5000,
                                                          explicit_data_dir='\\\\mercury\\Mtto_Prod\\SAMI')}
    assert list(envs) == ['produccion', 'pruebas', 'capacitacion']
    assert envs['produccion']['data_dir'] == '\\\\mercury\\Mtto_Prod\\SAMI' and envs['produccion']['port'] == 5000
    assert envs['pruebas']['data_dir'] == '\\\\mercury\\Mtto_Prod\\SAMI_Pruebas' and envs['pruebas']['port'] == 5001
    assert envs['capacitacion']['data_dir'] == '\\\\mercury\\Mtto_Prod\\SAMI_Capacitacion'
    assert envs['capacitacion']['port'] == 5002
    assert envs['pruebas']['uploads'].endswith(os.path.join('SAMI_Pruebas', 'uploads'))
    monkeypatch.setenv('SAMI_ENV_PRUEBAS_PORT', '6100')
    monkeypatch.setenv('SAMI_ENV_CAPACITACION_LABEL', 'Entrenamiento')
    envs = {e['key']: e for e in config.environment_list(base_data_dir='D:\\Datos', base_port=5000, explicit_data_dir='D:\\Datos')}
    assert envs['pruebas']['port'] == 6100 and envs['capacitacion']['label'] == 'Entrenamiento'
    assert config.normalize_env('TEST') == 'pruebas' and config.normalize_env('training') == 'capacitacion'
    assert config.normalize_env('cualquiera') == 'produccion'


def _config_in(env_name, data_dir):
    code = ('import config; c = config.Config; '
            'print(c.SAMI_ENV, c.ENV_PORT, c.SESSION_COOKIE_NAME, c.REMEMBER_COOKIE_NAME, c.DATA_DIR, '
            'c.SQLALCHEMY_DATABASE_URI.endswith("sami.db"), sep="|")')
    env = dict(os.environ, SAMI_ENV=env_name, SAMI_DATA_DIR=data_dir, PORT='5100', DB_ENGINE='sqlite',
               SAMI_LOCAL_DIR=data_dir, PYTHONPATH=ROOT)
    out = subprocess.run([sys.executable, '-X', 'utf8', '-c', code], env=env, cwd=ROOT, capture_output=True,
                         text=True, timeout=120)
    assert out.returncode == 0, out.stderr[-600:]
    return out.stdout.strip().splitlines()[-1].split('|')


def test_each_environment_has_own_port_folder_and_cookies(tmp_path):
    base = str(tmp_path / 'SAMI')
    prod = _config_in('produccion', base)
    test = _config_in('pruebas', base)
    train = _config_in('capacitacion', base)
    assert prod[:4] == ['produccion', '5100', 'session', 'remember_token'] and prod[4] == base
    assert test[:4] == ['pruebas', '5101', 'sami_session_pruebas', 'sami_remember_pruebas']
    assert test[4] == base + '_Pruebas' and test[5] == 'True'
    assert train[:3] == ['capacitacion', '5102', 'sami_session_capacitacion'] and train[4] == base + '_Capacitacion'


@pytest.fixture()
def two_envs(app, tmp_path, monkeypatch):
    """Producción y Pruebas en carpetas temporales."""
    import config
    from app.core import environments as envs
    prod_dir, test_dir = tmp_path / 'SAMI', tmp_path / 'SAMI_Pruebas'
    prod_dir.mkdir()
    (prod_dir / 'uploads' / 'equipment').mkdir(parents=True)
    (prod_dir / 'uploads' / 'equipment' / 'foto.jpg').write_bytes(b'jpg')
    con = sqlite3.connect(prod_dir / 'sami.db')
    con.executescript('CREATE TABLE users (id INTEGER); CREATE TABLE work_orders (id INTEGER); '
                      'CREATE TABLE equipment (id INTEGER); INSERT INTO users VALUES (1),(2); '
                      'INSERT INTO work_orders VALUES (1),(2),(3); INSERT INTO equipment VALUES (1);')
    con.commit()
    con.close()
    fake = [
        {'key': 'produccion', 'label': 'Producción', 'color': 'success', 'port': 5900, 'data_dir': str(prod_dir),
         'uploads': str(prod_dir / 'uploads'), 'description': '', 'is_production': True},
        {'key': 'pruebas', 'label': 'Pruebas', 'color': 'warning', 'port': 5901, 'data_dir': str(test_dir),
         'uploads': str(test_dir / 'uploads'), 'description': '', 'is_production': False},
        {'key': 'capacitacion', 'label': 'Capacitación', 'color': 'info', 'port': 5902,
         'data_dir': str(tmp_path / 'SAMI_Capacitacion'), 'uploads': str(tmp_path / 'SAMI_Capacitacion' / 'uploads'),
         'description': '', 'is_production': False},
    ]
    monkeypatch.setattr(config, 'ENVIRONMENTS', fake)
    monkeypatch.setattr(envs, 'uses_sqlite', lambda: True)
    monkeypatch.setattr(envs, 'is_running', lambda key, timeout=2.0: False)
    return prod_dir, test_dir


def test_copy_production_to_test_with_backup(two_envs):
    from app.core import environments as envs
    prod_dir, test_dir = two_envs
    assert envs.copy_production_to('pruebas') is None          # no había datos: sin respaldo previo
    con = sqlite3.connect(test_dir / 'sami.db')
    assert con.execute('select count(*) from work_orders').fetchone()[0] == 3
    con.execute('insert into work_orders values (99)')
    con.commit()
    con.close()
    assert (test_dir / 'uploads' / 'equipment' / 'foto.jpg').read_bytes() == b'jpg'
    backup = envs.copy_production_to('pruebas')                 # segunda vez: respalda lo que había
    assert backup and os.path.exists(backup)
    with zipfile.ZipFile(backup) as zf:
        assert {'manifest.json', 'database/sami.db'} <= set(zf.namelist())
        assert json.loads(zf.read('manifest.json'))['kind'] == 'pre-copia'
    con = sqlite3.connect(test_dir / 'sami.db')
    assert con.execute('select count(*) from work_orders').fetchone()[0] == 3   # sobrescrito con producción
    con.close()
    stats = envs.stats('pruebas')
    assert stats['users'] == 2 and stats['work_orders'] == 3 and stats['last_backup']


def test_never_copy_into_production(two_envs, admin_client):
    from app.core import environments as envs
    with pytest.raises(envs.EnvironmentError_):
        envs.copy_production_to('produccion')
    with pytest.raises(envs.EnvironmentError_):
        envs.reset_environment('produccion')
    resp = admin_client.post('/environments/produccion/copy', data={'phrase': 'COPIAR PRODUCCION'},
                             follow_redirects=True)
    assert 'Nunca se copian datos hacia Producci' in resp.get_data(as_text=True)


def test_routes_copy_reset_and_page(two_envs, admin_client):
    prod_dir, test_dir = two_envs
    bad = admin_client.post('/environments/pruebas/copy', data={'phrase': 'otra cosa'}, follow_redirects=True)
    assert 'Escribe exactamente' in bad.get_data(as_text=True) and not (test_dir / 'sami.db').exists()
    admin_client.post('/environments/pruebas/copy', data={'phrase': 'copiar produccion'})
    assert (test_dir / 'sami.db').exists()
    page = admin_client.get('/environments/').get_data(as_text=True)
    assert 'Pruebas' in page and 'Capacitación' in page and 'COPIAR PRODUCCION' in page
    admin_client.post('/environments/pruebas/reset', data={'phrase': 'RESTABLECER PRUEBAS'})
    assert not (test_dir / 'sami.db').exists()
    assert any(n.endswith('_pre-restablecer.zip') for n in os.listdir(test_dir / 'respaldos'))


def test_banner_selector_and_switch(app, admin_client, client, monkeypatch):
    import config
    from app.core import environments as envs
    page = admin_client.get('/', follow_redirects=True).get_data(as_text=True)
    assert 'envDropdown' in page and 'Entorno de PRUEBAS' not in page
    monkeypatch.setattr(config, 'SAMI_ENV', 'pruebas')
    page = admin_client.get('/', follow_redirects=True).get_data(as_text=True)
    assert 'Entorno de PRUEBAS' in page
    admin_client.get('/auth/logout')                     # admin_client y client son el mismo cliente
    login_page = client.get('/auth/login').get_data(as_text=True)
    assert 'base aparte' in login_page
    login(admin_client)
    monkeypatch.setattr(config, 'SAMI_ENV', 'produccion')
    monkeypatch.setattr(envs, 'is_running', lambda key, timeout=2.0: True)   # ya encendido: entra directo
    resp = admin_client.get('/env/pruebas')
    assert resp.status_code == 302 and resp.headers['Location'].endswith(f":{envs.get('pruebas')['port']}/")
    assert admin_client.get('/env/produccion').headers['Location'].endswith('/dashboard/') or \
        admin_client.get('/env/produccion').status_code == 302
    admin_client.get('/auth/logout')
    login(client, 'tecnico1', 'Tec123!')
    assert client.get('/env/pruebas').status_code == 302          # cualquier usuario puede cambiar de entorno
    assert client.get('/environments/').status_code == 403         # pero no administrarlos
