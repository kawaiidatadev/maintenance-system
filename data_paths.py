r"""Administrador de rutas de datos: encuentra el servidor disponible y nunca impide arrancar.

La carpeta de datos puede alcanzarse por más de una dirección del MISMO servidor, por ejemplo
``\\servidor\Mantenimiento\SAMI`` y ``\\192.168.1.20\Mantenimiento\SAMI``. Aquí se prueba cada una, en orden, sin
colgarse si no responde, y se comprueba que de verdad sea la misma carpeta (archivo ``sami_id``) para
no acabar escribiendo en dos bases distintas.

Configuración en sami.env:

    SAMI_DATA_DIR=\\servidor\Mantenimiento\SAMI         la principal
    SAMI_DATA_ALTERNATES=\\192.168.1.20\Mantenimiento\SAMI  otras, en orden, separadas por ';'
    SAMI_SERVER_ALIASES=servidor=192.168.1.20            equivalencias de servidor (opcional)

Sin configurar nada, la primera vez que el servidor responde por su nombre se aprende su dirección IP y se
guarda en esta PC: si después el nombre deja de resolverse, se prueba la IP (genérico, sin servidores fijos).
    SAMI_OFFLINE_MODE=1                              0 = no guardar copia local de consulta

No depende de Flask ni de la base: lo usa config.py antes que nada.
"""
import json
import os
import socket
import threading
import time
import uuid

DEFAULT_ALIASES = ''          # sin servidores fijos: las equivalencias se configuran o se aprenden
IDENTITY_FILE = 'sami_id'
CACHE_FILE = 'ruta_de_datos.json'


def is_unc(path):
    return bool(path) and path.replace('/', '\\').startswith('\\\\')


def unc_host(path):
    return path.replace('/', '\\').lstrip('\\').split('\\', 1)[0]


def share_root(path):
    parts = path.replace('/', '\\').lstrip('\\').split('\\')
    return '\\\\' + '\\'.join(parts[:2])


def aliases(env=None):
    env = os.environ if env is None else env
    raw = env.get('SAMI_SERVER_ALIASES', DEFAULT_ALIASES)
    pairs = []
    for chunk in (raw or '').replace(',', ';').split(';'):
        if '=' in chunk:
            a, b = (x.strip() for x in chunk.split('=', 1))
            if a and b:
                pairs.append((a.lower(), b))
    return pairs


def with_learned(env, cache):
    """Agrega a las equivalencias las IP aprendidas de los servidores (guardadas en esta PC)."""
    learned = (cache or {}).get('learned_aliases') or {}
    if not learned:
        return env
    env = dict(os.environ if env is None else env)
    extra = ';'.join(f'{host}={ip}' for host, ip in learned.items() if host and ip)
    current = env.get('SAMI_SERVER_ALIASES', DEFAULT_ALIASES) or ''
    env['SAMI_SERVER_ALIASES'] = ';'.join(x for x in (current, extra) if x)
    return env


def learn_address(host, timeout=3):
    """IP del servidor si su nombre resuelve ahora (para usarla de respaldo después)."""
    if not host or host.replace('.', '').isdigit():
        return None
    ip, _ = _timed(lambda: socket.gethostbyname(host), timeout, None)
    return ip if ip and ip != host else None


def candidates(primary, env=None):
    """Direcciones a probar, en orden y sin repetir."""
    env = os.environ if env is None else env
    result = [primary]
    result += [p.strip() for p in (env.get('SAMI_DATA_ALTERNATES') or '').split(';') if p.strip()]
    for path in list(result):
        if not is_unc(path):
            continue
        host = unc_host(path)
        for a, b in aliases(env):
            other = b if host.lower() == a else a if host.lower() == b.lower() else None
            if other:
                rest = path.replace('/', '\\').lstrip('\\').split('\\', 1)
                result.append('\\\\' + other + ('\\' + rest[1] if len(rest) > 1 else ''))
    seen, unique = set(), []
    for p in result:
        key = p.replace('/', '\\').rstrip('\\').lower()
        if key and key not in seen:
            seen.add(key)
            unique.append(p)
    return unique


def _timed(func, timeout, default=None):
    """Ejecuta ``func`` sin esperar más de ``timeout`` (Windows puede tardar minutos con un servidor caído)."""
    box = {}

    def run():
        try:
            box['value'] = func()
        except Exception as exc:  # noqa: BLE001 - cualquier fallo significa «no disponible»
            box['error'] = exc
    worker = threading.Thread(target=run, daemon=True)
    worker.start()
    worker.join(timeout)
    if worker.is_alive():
        return default, 'sin respuesta'
    if 'error' in box:
        return default, str(box['error'])
    return box.get('value'), ''


def host_responds(host, timeout=2.5, port=445):
    def connect():
        with socket.create_connection((host, port), timeout):
            return True
    ok, _ = _timed(connect, timeout + 1.5, False)
    return bool(ok)


def read_identity(path):
    with open(os.path.join(path, IDENTITY_FILE), encoding='ascii') as fh:
        return fh.read().strip()


def probe(path, timeout=6):
    """Estado de una ruta: {path, ok, exists, share, identity, has_db, reason}. No crea nada."""
    info = {'path': path, 'ok': False, 'exists': False, 'share': False, 'identity': None, 'has_db': False, 'reason': ''}
    if is_unc(path):
        if not host_responds(unc_host(path)):
            info['reason'] = f'El servidor {unc_host(path)} no responde'
            return info
        root = share_root(path)
        shared, why = _timed(lambda: os.path.isdir(root), timeout, False)
        if not shared:
            info['reason'] = f'No se pudo abrir {root}' + (f' ({why})' if why else '')
            return info
        info['share'] = True
    else:
        info['share'] = True
    exists, why = _timed(lambda: os.path.isdir(path), timeout, False)
    if why:
        info['reason'] = f'No se pudo abrir {path} ({why})'
        return info
    info['exists'] = bool(exists)
    if exists:
        info['identity'] = _timed(lambda: read_identity(path), timeout, None)[0] or None
        info['has_db'] = bool(_timed(lambda: os.path.isfile(os.path.join(path, 'sami.db')), timeout, False)[0])
        listed, why = _timed(lambda: bool(os.listdir(path)) or True, timeout, False)
        if not listed:
            info['reason'] = f'Sin permiso para leer {path}' + (f' ({why})' if why else '')
            return info
    info['ok'] = True
    return info


def _cache_path(local_dir):
    return os.path.join(local_dir, CACHE_FILE)


def load_cache(local_dir):
    try:
        with open(_cache_path(local_dir), encoding='utf-8') as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return {}


def save_cache(local_dir, data):
    try:
        os.makedirs(local_dir, exist_ok=True)
        tmp = f'{_cache_path(local_dir)}.{os.getpid()}.tmp'
        with open(tmp, 'w', encoding='utf-8') as fh:
            json.dump(data, fh, indent=1)
        os.replace(tmp, _cache_path(local_dir))
    except OSError:
        pass


def _same_place(a, b, env=None):
    """¿Las dos rutas son la misma carpeta según las equivalencias configuradas?"""
    norm = lambda p: p.replace('/', '\\').rstrip('\\').lower()  # noqa: E731
    return norm(b) in {norm(p) for p in candidates(a, env)}


def resolve(primary, local_dir, env=None, log=print):
    """Elige la ruta que se usará. Devuelve {online, path, primary, identity, tried}.

    ``online=False`` no es un error: la aplicación arranca en modo consulta con la copia local.
    """
    result = {'online': True, 'path': primary, 'primary': primary, 'identity': None, 'tried': [], 'checked_at': time.time()}
    if not is_unc(primary):
        return result
    cache = load_cache(local_dir)
    env = with_learned(env, cache)
    known = cache.get('identity') if cache.get('primary') and _same_place(cache['primary'], primary, env) else None
    fallback_new = None
    for path in candidates(primary, env):
        info = probe(path)
        result['tried'].append(info)
        if not info['ok']:
            continue
        if not info['exists']:
            # Instalación nueva: se podrá crear, pero sólo si ninguna otra ruta ya tiene los datos
            if known is None:
                fallback_new = fallback_new or info
            else:
                info['reason'] = 'La carpeta no existe ahí'
            continue
        if known and info['identity'] and info['identity'] != known:
            info.update(ok=False, reason='Es otra carpeta de SAMI (identidad distinta); no se usa para no mezclar datos')
            log(f"SAMI: {path} tiene otra identidad; se descarta.")
            continue
        if known and not info['identity'] and not info['has_db']:
            info.update(ok=False, reason='No contiene los datos de SAMI')
            continue
        result.update(path=path, identity=info['identity'])
        host = unc_host(path)
        ip = learn_address(host)
        if ip and (cache.get('learned_aliases') or {}).get(host.lower()) != ip:
            cache.setdefault('learned_aliases', {})[host.lower()] = ip
            save_cache(local_dir, cache)
        break
    else:
        if fallback_new:
            result['path'] = fallback_new['path']
        else:
            result['online'] = False
    if result['online'] and result['path'] != primary:
        log(f"SAMI: {primary} no está disponible; se usa {result['path']}.")
    if not result['online']:
        log(f'SAMI: no hay acceso a la carpeta de datos ({primary}). Se inicia en modo consulta.')
    return result


def ensure_identity(path, local_dir, primary):
    """Marca la carpeta con su identidad (una sola vez) y la recuerda en esta PC."""
    if not is_unc(path):
        return None
    target = os.path.join(path, IDENTITY_FILE)
    try:
        with open(target, 'x', encoding='ascii') as fh:
            fh.write(uuid.uuid4().hex)
    except FileExistsError:
        pass
    except OSError:
        return None
    identity = None
    for _ in range(10):  # otra PC pudo crearlo en este instante y estar escribiéndolo
        identity = _timed(lambda: read_identity(path), 5, None)[0]
        if identity:
            break
        time.sleep(0.2)
    if identity:
        learned = load_cache(local_dir).get('learned_aliases') or {}
        save_cache(local_dir, {'primary': primary, 'identity': identity, 'last_path': path, 'at': time.time(),
                               'learned_aliases': learned})
    return identity
