"""Modo "equipo de producción": varias PCs sobre la misma carpeta de datos."""
import json
import os
import time


def test_network_path_detection_and_engine_options():
    import config
    assert config.is_network_path('\\\\mercury\\Mtto_Prod\\SAMI')
    assert config.is_network_path('//mercury/Mtto_Prod')
    assert not config.is_network_path('C:\\ProgramData\\SAMI')
    original = config.DATA_DIR
    try:
        config.DATA_DIR = '\\\\mercury\\Mtto_Prod\\SAMI'
        opts = config.build_engine_options('sqlite:///x.db')
        from sqlalchemy.pool import NullPool
        assert opts['poolclass'] is NullPool and opts['connect_args']['timeout'] == 30
        config.DATA_DIR = 'C:\\datos'
        assert 'poolclass' not in config.build_engine_options('sqlite:///x.db')
    finally:
        config.DATA_DIR = original


def test_file_lock_is_exclusive_and_recovers_stale(app):
    from app.core import locks
    with locks.file_lock('prueba', timeout=1) as first:
        assert first
        with locks.file_lock('prueba', timeout=1) as second:
            assert not second  # otra "PC" no lo obtiene
    with locks.file_lock('prueba', timeout=1) as again:
        assert again
    # candado huérfano (PC apagada a la mitad) se recupera
    path = os.path.join(locks.lock_dir(), 'huerfano.lock')
    open(path, 'w').close()
    old = time.time() - 1000
    os.utime(path, (old, old))
    with locks.file_lock('huerfano', timeout=2, stale=300) as got:
        assert got


def test_leader_election_between_two_pcs(app, monkeypatch):
    from app.core import locks
    monkeypatch.setattr(locks, 'INSTANCE_ID', 'PC-A:1:aaaa')
    assert locks.is_leader('tareas')
    monkeypatch.setattr(locks, 'INSTANCE_ID', 'PC-B:2:bbbb')
    assert not locks.is_leader('tareas')          # A sigue viva
    # A deja de latir: B toma el relevo
    path = os.path.join(locks.lock_dir(), 'tareas.leader')
    data = json.load(open(path, encoding='utf-8'))
    data['ts'] -= locks.LEADER_TTL_SECONDS + 5
    json.dump(data, open(path, 'w', encoding='utf-8'))
    assert locks.is_leader('tareas')
    info = locks.leader_info('tareas')
    assert info['is_me'] and info['active']


def test_scheduled_jobs_only_run_on_leader(app, monkeypatch):
    from app.core import locks
    from app.scheduler import run_with_context
    calls = []
    monkeypatch.setattr(locks, 'INSTANCE_ID', 'PC-A:1:aaaa')
    run_with_context(app, lambda: calls.append('A'))
    monkeypatch.setattr(locks, 'INSTANCE_ID', 'PC-B:2:bbbb')
    run_with_context(app, lambda: calls.append('B'))
    assert calls == ['A']


def test_system_info_shows_leader_and_integrity(app, admin_client):
    page = admin_client.get('/config/system?check=1').get_data(as_text=True)
    assert 'PC que ejecuta tareas' in page and '>ok<' in page
