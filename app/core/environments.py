"""Entornos de SAMI: Producción, Pruebas y Capacitación.

Cada entorno es una instancia independiente con su propia carpeta de datos (base SQLite +
archivos + respaldos) y su propio puerto. Las definiciones viven en ``config.py``; aquí están
las utilidades para consultar su estado, arrancarlos y copiar datos entre ellos.
"""
import datetime as dt
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
import urllib.request
import zipfile

import config


def all():  # noqa: A001 - nombre corto intencional (environments.all())
    return config.ENVIRONMENTS


def get(key):
    key = config.normalize_env(key)
    return next(e for e in config.ENVIRONMENTS if e['key'] == key)


def current():
    return get(config.SAMI_ENV)


def db_path(key):
    name = (os.environ.get('SQLITE_NAME') or 'sami') + '.db'
    return os.path.join(get(key)['data_dir'], name)


def uses_sqlite():
    return (os.environ.get('DB_ENGINE', 'sqlite' if config.IS_FROZEN else 'mysql').lower() == 'sqlite'
            and not os.environ.get('DATABASE_URL'))


def url_for_env(key, host=None):
    env = get(key)
    if host is None:
        try:
            from flask import request
            host = request.host.rsplit(':', 1)[0]
        except RuntimeError:
            host = 'localhost'
    return f"http://{host or 'localhost'}:{env['port']}/"


def is_running(key, timeout=2.0):
    """¿Hay una instancia de SAMI escuchando en el puerto del entorno?"""
    port = get(key)['port']
    try:
        with urllib.request.urlopen(f'http://127.0.0.1:{port}/auth/login', timeout=timeout) as resp:
            return 'SAMI' in (resp.headers.get('Server') or '')
    except Exception:
        return False


def _launch_command(key):
    if getattr(sys, 'frozen', False):
        return [sys.executable, '--env', key]
    return [sys.executable, os.path.join(config.BASE_DIR, 'sami_server.py'), '--env', key]


def spawn(key):
    """Lanza el entorno en segundo plano sin esperar (la página «Encendiendo…» consulta su estado)."""
    if key == config.SAMI_ENV or is_running(key, timeout=1.0):
        return False
    env = dict(os.environ)
    env['SAMI_ENV'] = key
    env.setdefault('PYTHONPATH', config.BASE_DIR)
    flags = getattr(subprocess, 'DETACHED_PROCESS', 0) | getattr(subprocess, 'CREATE_NO_WINDOW', 0) \
        | getattr(subprocess, 'CREATE_NEW_PROCESS_GROUP', 0)
    subprocess.Popen(_launch_command(key), env=env, cwd=config.BASE_DIR, creationflags=flags, close_fds=True,
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return True


def start(key, wait=180):
    """Arranca el entorno (si no corre) y espera a que responda. La primera vez crea su base, y con
    la carpeta de datos en la red puede tardar más de un minuto."""
    if key == config.SAMI_ENV or is_running(key):
        return True
    spawn(key)
    deadline = time.time() + wait
    while time.time() < deadline:
        if is_running(key, timeout=1.5):
            return True
        time.sleep(1)
    return False


def _listening_pids(port):
    try:
        raw = subprocess.run(['netstat', '-ano', '-p', 'tcp'], capture_output=True, timeout=15,
                             creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0)).stdout or b''
        # Windows en español responde en la página de códigos OEM: nunca fallar por acentos
        out = raw.decode('mbcs' if os.name == 'nt' else 'utf-8', errors='replace')
    except Exception:
        return set()
    pids = set()
    for line in out.splitlines():
        parts = line.split()
        if len(parts) >= 5 and parts[3].upper() in ('LISTENING', 'ESCUCHANDO') and parts[1].endswith(f':{port}'):
            if parts[4].isdigit():
                pids.add(int(parts[4]))
    return pids


def stop(key):
    """Detiene la instancia de Pruebas/Capacitación de esta PC (nunca producción ni la actual)."""
    if key == 'produccion' or key == config.SAMI_ENV:
        raise ValueError('No se puede detener producción ni el entorno actual desde aquí.')
    stopped = 0
    for pid in _listening_pids(get(key)['port']):
        if pid == os.getpid():
            continue
        subprocess.run(['taskkill', '/PID', str(pid), '/F'], capture_output=True, timeout=15,
                       creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        stopped += 1
    for _ in range(20):
        if not is_running(key, timeout=1):
            break
        time.sleep(0.5)
    return stopped


# ---------------------------------------------------------------------------
# Estado (lectura directa de la BD del entorno, sin usar la sesión de la app)
# ---------------------------------------------------------------------------
def _folder_size(path):
    total = 0
    for base, _, files in os.walk(path):
        for name in files:
            try:
                total += os.path.getsize(os.path.join(base, name))
            except OSError:
                pass
    return total


def _last_backup(data_dir):
    folder = os.path.join(data_dir, 'respaldos')
    try:
        names = sorted(n for n in os.listdir(folder) if n.startswith('SAMI_respaldo_') and n.endswith('.zip'))
    except OSError:
        return None
    if not names:
        return None
    path = os.path.join(folder, names[-1])
    return {'filename': names[-1], 'modified': dt.datetime.fromtimestamp(os.path.getmtime(path))}


def stats(key):
    env = get(key)
    path = db_path(key)
    info = {'env': env, 'db_path': path, 'exists': os.path.exists(path), 'db_size': None, 'users': None,
            'work_orders': None, 'equipment': None, 'last_backup': _last_backup(env['data_dir']),
            'uploads_size': _folder_size(env['uploads']) if os.path.isdir(env['uploads']) else 0,
            'running': key == config.SAMI_ENV or is_running(key, timeout=1.0), 'current': key == config.SAMI_ENV,
            'error': None}
    if info['exists']:
        info['db_size'] = os.path.getsize(path)
        try:
            con = sqlite3.connect(path, timeout=5)
            con.execute('PRAGMA query_only=ON')
            for table, field in (('users', 'users'), ('work_orders', 'work_orders'), ('equipment', 'equipment')):
                try:
                    info[field] = con.execute(f'SELECT COUNT(*) FROM {table}').fetchone()[0]
                except sqlite3.Error:
                    info[field] = None
            con.close()
        except sqlite3.Error as exc:
            info['error'] = str(exc)
    return info


# ---------------------------------------------------------------------------
# Copiar producción → pruebas/capacitación y restablecer
# ---------------------------------------------------------------------------
class EnvironmentError_(ValueError):
    pass


def _backup_target(key, reason):
    """Respaldo previo del destino, en su carpeta 'respaldos' y con el formato estándar de SAMI."""
    env = get(key)
    path = db_path(key)
    if not os.path.exists(path):
        return None
    folder = os.path.join(env['data_dir'], 'respaldos')
    os.makedirs(folder, exist_ok=True)
    stamp = dt.datetime.now().strftime('%Y%m%d_%H%M%S')
    final = os.path.join(folder, f'SAMI_respaldo_{stamp}_{reason}.zip')
    with tempfile.TemporaryDirectory() as tmp:
        copy = os.path.join(tmp, 'sami.db')
        src = sqlite3.connect(path, timeout=30)
        dst = sqlite3.connect(copy)
        with dst:
            src.backup(dst)
        src.close()
        dst.close()
        with zipfile.ZipFile(final + '.partial', 'w', zipfile.ZIP_DEFLATED, allowZip64=True) as zf:
            zf.write(copy, 'database/sami.db')
            if os.path.isdir(env['uploads']):
                for base, _, files in os.walk(env['uploads']):
                    for name in files:
                        full = os.path.join(base, name)
                        zf.write(full, os.path.join('uploads', os.path.relpath(full, env['uploads'])))
            zf.writestr('manifest.json', json.dumps({
                'app': 'SAMI', 'kind': reason, 'environment': key, 'engine': 'sqlite',
                'created_at': dt.datetime.now().isoformat(), 'includes_files': True,
                'notes': f'Respaldo automático del entorno {env["label"]} ({reason})'}, ensure_ascii=False))
    os.replace(final + '.partial', final)
    return final


def copy_production_to(key):
    """Copia la base y los archivos de Producción al entorno indicado. Devuelve la ruta del respaldo previo."""
    if config.normalize_env(key) == 'produccion':
        raise EnvironmentError_('Nunca se copian datos HACIA producción.')
    if not uses_sqlite():
        raise EnvironmentError_('La copia automática sólo está disponible con base SQLite.')
    source_db = db_path('produccion')
    if not os.path.exists(source_db):
        raise EnvironmentError_('No se encontró la base de producción.')
    target = get(key)
    os.makedirs(target['data_dir'], exist_ok=True)
    backup = _backup_target(key, 'pre-copia')
    src = sqlite3.connect(source_db, timeout=60)
    dst = sqlite3.connect(db_path(key), timeout=60)
    with dst:
        src.backup(dst)
    src.close()
    dst.close()
    source_uploads = get('produccion')['uploads']
    if os.path.normcase(os.path.abspath(source_uploads)) != os.path.normcase(os.path.abspath(target['uploads'])):
        if os.path.isdir(target['uploads']):
            shutil.rmtree(target['uploads'], ignore_errors=True)
        if os.path.isdir(source_uploads):
            shutil.copytree(source_uploads, target['uploads'], dirs_exist_ok=True)
    return backup


def reset_environment(key):
    """Respalda y elimina la base del entorno para que se recree limpia al abrirlo de nuevo."""
    if config.normalize_env(key) == 'produccion':
        raise EnvironmentError_('Producción no se restablece desde aquí (usa Datos › Restablecer a cero).')
    if key == config.SAMI_ENV:
        raise EnvironmentError_('Abre este panel desde otro entorno para restablecer el actual.')
    if is_running(key, timeout=1.0):
        stop(key)
    backup = _backup_target(key, 'pre-restablecer')
    path = db_path(key)
    for suffix in ('', '-journal', '-wal', '-shm'):
        for attempt in range(20):
            try:
                os.remove(path + suffix)
                break
            except FileNotFoundError:
                break
            except PermissionError:      # antivirus o una conexión que aún se está cerrando
                if attempt == 19:
                    raise
                time.sleep(0.25)
    uploads = get(key)['uploads']
    if os.path.isdir(uploads):
        shutil.rmtree(uploads, ignore_errors=True)
    return backup
