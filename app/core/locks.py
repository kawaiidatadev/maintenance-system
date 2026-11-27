"""Coordinación entre varias PCs que comparten la misma carpeta de datos.

Modo "equipo de producción": cada PC ejecuta su propia instancia de SAMI contra la base de datos
compartida (p. ej. \\\\servidor\\Mantenimiento\\SAMI). Para evitar trabajo duplicado:

* ``file_lock(nombre)``  candado exclusivo (archivo creado con O_EXCL) para tareas cortas,
                         como crear/verificar el esquema al arrancar.
* ``is_leader()``        elección de líder con latido: sólo una instancia ejecuta las tareas
                         programadas (alertas, respaldos). Si el líder se apaga, otra toma su lugar
                         cuando el latido caduca.
"""
import json
import os
import socket
import time
import uuid
from contextlib import contextmanager

from flask import current_app

INSTANCE_ID = f'{socket.gethostname()}:{os.getpid()}:{uuid.uuid4().hex[:6]}'
LEADER_TTL_SECONDS = 600


def lock_dir():
    path = os.path.join(current_app.config['DATA_DIR'], 'locks')
    os.makedirs(path, exist_ok=True)
    return path


@contextmanager
def file_lock(name, timeout=120, stale=300):
    """Candado exclusivo. Si no se obtiene en ``timeout`` segundos continúa sin él (no bloquea el arranque)."""
    try:
        path = os.path.join(lock_dir(), f'{name}.lock')
    except OSError:
        yield False
        return
    start = time.time()
    acquired = False
    while True:
        try:
            fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            os.write(fd, INSTANCE_ID.encode())
            os.close(fd)
            acquired = True
            break
        except FileExistsError:
            try:
                age = time.time() - os.path.getmtime(path)
            except OSError:
                continue
            if age > stale:  # candado huérfano (PC apagada a la mitad)
                try:
                    os.remove(path)
                except OSError:
                    pass
                continue
            if time.time() - start > timeout:
                break
            time.sleep(0.5)
        except OSError:
            break
    try:
        yield acquired
    finally:
        if acquired:
            try:
                os.remove(path)
            except OSError:
                pass


def _read(path):
    try:
        with open(path, encoding='utf-8') as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return {}


def is_leader(name='scheduler', ttl=LEADER_TTL_SECONDS):
    """True si esta instancia es (o acaba de convertirse en) la líder de ``name``."""
    try:
        path = os.path.join(lock_dir(), f'{name}.leader')
    except OSError:
        return True
    now = time.time()
    data = _read(path)
    owner, stamp = data.get('owner'), data.get('ts', 0)
    if owner and owner != INSTANCE_ID and now - stamp < ttl:
        return False
    tmp = f'{path}.{os.getpid()}.{uuid.uuid4().hex[:4]}.tmp'
    try:
        with open(tmp, 'w', encoding='utf-8') as fh:
            json.dump({'owner': INSTANCE_ID, 'host': socket.gethostname(), 'ts': now}, fh)
        os.replace(tmp, path)
    except OSError:
        try:
            os.remove(tmp)
        except OSError:
            pass
        return False
    time.sleep(0.2)  # si dos PCs escribieron a la vez, gana la última; ambas lo verifican
    return _read(path).get('owner') == INSTANCE_ID


def leader_info(name='scheduler'):
    try:
        data = _read(os.path.join(lock_dir(), f'{name}.leader'))
    except OSError:
        return None
    if not data:
        return None
    data['age_seconds'] = int(time.time() - data.get('ts', 0))
    data['active'] = data['age_seconds'] < LEADER_TTL_SECONDS
    data['is_me'] = data.get('owner') == INSTANCE_ID
    return data
