"""Trabajo sin conexión al servidor de archivos.

* **Copia local de consulta** (``espejo``): mientras hay conexión, cada PC guarda periódicamente una copia
  consistente de la base. Si el servidor no responde, SAMI arranca con esa copia en modo consulta.
* **Pendientes** (``pendientes``): sin conexión se pueden reportar avisos y agregar evidencias a órdenes. Cada
  uno se guarda en disco con su identificador único y la huella de sus archivos.
* **Sincronización**: al volver la conexión se registran en la base real. El identificador queda en
  ``sync_operations`` en la misma transacción, así que repetir el envío nunca duplica. Sólo se da por
  sincronizado tras volver a leer el registro y comparar los archivos. Si algo cambió mientras tanto
  (la orden se cerró, el equipo ya no existe) queda en conflicto para que una persona decida.
"""
import hashlib
import json
import os
import shutil
import sqlite3
import threading
import time
import uuid
from datetime import datetime

from flask import current_app

MIRROR_MINUTES = 10
MIRROR_MAX_MB = 500
KEEP_DONE_DAYS = 30
STATES = {'pendiente': ('Pendiente', 'warning'), 'sincronizado': ('Sincronizado', 'success'),
          'conflicto': ('Conflicto', 'danger'), 'error': ('Error, se reintentará', 'danger'),
          'descartado': ('Descartado', 'secondary')}
KINDS = {'incident': 'Aviso', 'order_evidence': 'Evidencia de orden'}

# Lo único que puede enviarse sin conexión (endpoint -> función que lo guarda)
ALLOWED_POST = {'auth.login', 'incidents.create', 'attachments.upload_file', 'config.sync'}


def is_offline():
    return bool(current_app.config.get('DATA_OFFLINE'))


def _local(*parts):
    import config
    return os.path.join(config.LOCAL_DIR, *parts)


def mirror_path():
    return _local('espejo', 'sami.db')


def outbox_dir():
    path = _local('pendientes')
    os.makedirs(path, exist_ok=True)
    return path


# ---------------------------------------------------------------------------
# Copia local
# ---------------------------------------------------------------------------
def mirror_info():
    path = mirror_path()
    try:
        st = os.stat(path)
    except OSError:
        return None
    return {'path': path, 'size': st.st_size, 'at': datetime.fromtimestamp(st.st_mtime),
            'age_minutes': int((time.time() - st.st_mtime) / 60)}


def refresh_mirror(force=False):
    """Actualiza la copia local. Sólo con SQLite en red y en producción."""
    import config
    if current_app.config.get('DATA_OFFLINE') or os.environ.get('SAMI_OFFLINE_MODE', '1') == '0':
        return False
    if config.SAMI_ENV != 'produccion' or not config.DATA_IS_NETWORK:
        return False
    source = os.path.join(config.DATA_DIR, (os.environ.get('SQLITE_NAME') or 'sami') + '.db')
    info = mirror_info()
    if not force and info and info['age_minutes'] < MIRROR_MINUTES:
        return False
    if not os.path.isfile(source) or os.path.getsize(source) > MIRROR_MAX_MB * 1024 * 1024:
        return False
    target = mirror_path()
    os.makedirs(os.path.dirname(target), exist_ok=True)
    tmp = f'{target}.{os.getpid()}.tmp'
    src = dst = None
    try:
        uri = 'file:' + ('//' if source.startswith(('\\\\', '//')) else '') + source.replace('\\', '/') + '?mode=ro'
        src = sqlite3.connect(uri, uri=True, timeout=20)
        dst = sqlite3.connect(tmp)
        src.backup(dst)
        ok = dst.execute('PRAGMA quick_check').fetchone()[0] == 'ok'
        dst.close()
        dst = None
        if not ok:
            raise sqlite3.DatabaseError('la copia no pasó la verificación')
        os.replace(tmp, target)
        # Sin estos archivos no se podrían validar las sesiones ni iniciar sesión sin conexión
        for name in ('sami_shared.env', 'secret.key'):
            origin = os.path.join(config.BASE_DATA_DIR, name)
            if os.path.isfile(origin):
                shutil.copyfile(origin, _local('espejo', name))
        return True
    finally:
        for c in (src, dst):
            if c is not None:
                c.close()
        if os.path.exists(tmp):
            try:
                os.remove(tmp)
            except OSError:
                pass


def prepare_working_copy():
    """Al arrancar sin conexión: copia de trabajo desechable a partir del espejo. None si no hay espejo."""
    source = mirror_path()
    if not os.path.isfile(source):
        return None
    work = _local('espejo', 'consulta.db')
    for suffix in ('', '-wal', '-shm'):
        try:
            os.remove(work + suffix)
        except OSError:
            pass
    try:
        shutil.copyfile(source, work)
    except OSError:
        # Otra ventana la está usando: otra copia
        work = _local('espejo', f'consulta_{os.getpid()}.db')
        shutil.copyfile(source, work)
    return work


# ---------------------------------------------------------------------------
# Pendientes
# ---------------------------------------------------------------------------
def _sha256(path):
    digest = hashlib.sha256()
    with open(path, 'rb') as fh:
        for chunk in iter(lambda: fh.read(1 << 16), b''):
            digest.update(chunk)
    return digest.hexdigest()


def _write_item(folder, item):
    tmp = os.path.join(folder, 'item.json.tmp')
    with open(tmp, 'w', encoding='utf-8') as fh:
        json.dump(item, fh, ensure_ascii=False, indent=1)
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(tmp, os.path.join(folder, 'item.json'))


def queue(kind, data, files, user, context=None):
    """Guarda una operación en disco. Devuelve su identificador."""
    from werkzeug.utils import secure_filename
    import data_paths
    import config
    op_id = uuid.uuid4().hex
    folder = os.path.join(outbox_dir(), op_id)
    staging = folder + '.nuevo'
    os.makedirs(staging)
    stored = []
    for i, f in enumerate(files or []):
        if not f or not f.filename:
            continue
        name = f'{i}_{secure_filename(f.filename) or "archivo"}'
        path = os.path.join(staging, name)
        f.save(path)
        stored.append({'name': name, 'original': f.filename, 'mime': f.mimetype, 'size': os.path.getsize(path),
                       'sha256': _sha256(path)})
    _write_item(staging, {
        'id': op_id, 'kind': kind, 'data': data, 'files': stored, 'username': user.username, 'context': context or {},
        'created_at': datetime.utcnow().isoformat(), 'state': 'pendiente', 'attempts': 0, 'message': '',
        'identity': data_paths.load_cache(config.LOCAL_DIR).get('identity')})
    os.rename(staging, folder)  # aparece completo o no aparece
    return op_id


def load_item(op_id):
    with open(os.path.join(outbox_dir(), os.path.basename(op_id), 'item.json'), encoding='utf-8') as fh:
        return json.load(fh)


def items(states=None):
    result = []
    for name in os.listdir(outbox_dir()):
        if name.endswith('.nuevo'):
            continue
        try:
            item = load_item(name)
        except (OSError, ValueError):
            continue
        if states is None or item['state'] in states:
            result.append(item)
    return sorted(result, key=lambda i: i['created_at'])


def pending_count():
    try:
        return len(items(('pendiente', 'error', 'conflicto')))
    except OSError:
        return 0


def _set(op_id, **changes):
    folder = os.path.join(outbox_dir(), op_id)
    item = load_item(op_id)
    item.update(changes)
    _write_item(folder, item)
    return item


class Conflict(Exception):
    pass


def _file_storages(item):
    from werkzeug.datastructures import FileStorage
    opened = []
    for f in item['files']:
        path = os.path.join(outbox_dir(), item['id'], f['name'])
        if _sha256(path) != f['sha256']:
            raise Conflict(f"El archivo {f['original']} se dañó en esta computadora.")
        opened.append(FileStorage(stream=open(path, 'rb'), filename=f['original'], content_type=f['mime']))
    return opened


def _apply_incident(item, user):
    from app import db
    from app.blueprints.incidents import services
    from app.models.equipment import Equipment
    data = dict(item['data'])
    code = item['context'].get('equipment_code')
    if data.get('equipment_id'):
        eq = db.session.get(Equipment, int(data['equipment_id']))
        if not eq or (code and eq.code != code):
            match = Equipment.query.filter_by(code=code).first() if code else None
            if not match:
                raise Conflict(f'El equipo {code or data["equipment_id"]} ya no existe.')
            data['equipment_id'] = match.id
    files = _file_storages(item)
    try:
        incident = services.create_incident(data, files, user, op_id=item['id'])
    finally:
        for f in files:
            f.close()
    return 'incidents', incident.id, incident.number


def _apply_order_evidence(item, user):
    from app import db
    from app.models.attachment import Attachment
    from app.models.work_order import WorkOrder
    from app.services.common import save_upload
    from app.blueprints.attachments import ALLOWED_EXTENSIONS
    order = db.session.get(WorkOrder, int(item['data']['order_id']))
    number = item['context'].get('number')
    if not order or (number and order.number != number):
        raise Conflict(f'La orden {number or item["data"]["order_id"]} ya no existe.')
    if order.status in ('closed', 'cancelled'):
        raise Conflict(f'La orden {order.number} se cerró mientras no había conexión.')
    if user.role not in ('admin', 'supervisor') and order.assigned_to_id != user.id:
        raise Conflict(f'La orden {order.number} ya no está asignada a {user.username}.')
    from app.core.models import SyncOperation
    files = _file_storages(item)
    saved = []
    try:
        for f, meta in zip(files, item['files']):
            info = save_upload(f, f'ot_{order.id}', allowed=ALLOWED_EXTENSIONS)
            saved.append(info)
            db.session.add(Attachment(work_order_id=order.id, filename=info['stored_name'],
                                      original_filename=meta['original'][:200], file_path=info['relative_path'],
                                      file_size=info['size'], file_type=(info['mime'] or '')[:50],
                                      description=(item['data'].get('description') or '')[:200], uploaded_by_id=user.id))
        db.session.add(SyncOperation(op_id=item['id'], kind=item['kind'], target_table='work_orders', target_id=order.id,
                                     username=user.username))
        db.session.commit()
    except Exception:
        db.session.rollback()
        from app.storage import static_path
        for info in saved:
            try:
                os.remove(static_path(info['relative_path']))
            except OSError:
                pass
        raise
    finally:
        for f in files:
            f.close()
    return 'work_orders', order.id, order.number


APPLY = {'incident': _apply_incident, 'order_evidence': _apply_order_evidence}


def _verify(item):
    """Vuelve a leer lo guardado: el registro existe y sus archivos son idénticos."""
    from app import db
    from app.core.models import SyncOperation
    from app.storage import static_path
    db.session.expire_all()
    op = SyncOperation.query.filter_by(op_id=item['id']).first()
    if not op:
        return None
    if op.target_table == 'incidents':
        from app.blueprints.incidents.models import Incident
        record = db.session.get(Incident, op.target_id)
        paths = [a.file_path for a in record.attachments] if record else []
        label = record.number if record else None
    else:
        from app.models.work_order import WorkOrder
        record = db.session.get(WorkOrder, op.target_id)
        paths = [a.file_path for a in record.attachments] if record else []
        label = record.number if record else None
    if not record:
        raise Conflict('El registro se borró después de sincronizarse.')
    hashes = set()
    for rel in paths:
        full = static_path(rel)
        if os.path.isfile(full):
            hashes.add(_sha256(full))
    missing = [f['original'] for f in item['files'] if f['sha256'] not in hashes]
    if missing:
        raise RuntimeError('Faltan archivos en el servidor: ' + ', '.join(missing))
    return op.target_table, op.target_id, label


_sync_lock = threading.Lock()


def sync_all(only=None):
    """Envía los pendientes de esta PC. Devuelve {estado: cantidad}."""
    from sqlalchemy import func
    from app import db
    from app.core.access import audit
    from app.models.user import User
    import config
    import data_paths
    if current_app.config.get('DATA_OFFLINE') or not _sync_lock.acquire(blocking=False):
        return {}
    summary = {}
    try:
        identity = data_paths.load_cache(config.LOCAL_DIR).get('identity')
        for item in items(('pendiente', 'error')):
            if only and item['id'] != only:
                continue
            state, message, extra = 'error', '', {}
            user = None
            try:
                if item.get('identity') and identity and item['identity'] != identity:
                    raise Conflict('Se capturó para otra carpeta de datos.')
                user = User.query.filter(func.lower(User.username) == item['username'].lower()).first()
                if not user or not user.is_active:
                    raise Conflict(f"La cuenta {item['username']} ya no está activa.")
                if not _verify(item):        # ya enviado en un intento anterior: no se repite
                    APPLY[item['kind']](item, user)
                done = _verify(item)
                if not done:
                    raise RuntimeError('No se pudo comprobar que quedó guardado.')
                state, message = 'sincronizado', f'Registrado como {done[2]}'
                extra = {'target': done[0], 'target_id': done[1], 'synced_at': datetime.utcnow().isoformat()}
            except Conflict as exc:
                db.session.rollback()
                state, message = 'conflicto', str(exc)
            except Exception as exc:  # noqa: BLE001 - se conserva el pendiente y se reintenta
                db.session.rollback()
                current_app.logger.exception('Sincronización de %s', item['id'])
                message = str(exc)[:300]
            _set(item['id'], state=state, message=message, attempts=item['attempts'] + 1, **extra)
            summary[state] = summary.get(state, 0) + 1
            if state in ('sincronizado', 'conflicto'):
                try:
                    audit('sync', f'Pendiente sin conexión: {STATES[state][0].lower()}',
                          f"{KINDS[item['kind']]} {item['id'][:8]} · {message}", user)
                except Exception:
                    db.session.rollback()
        _clean_done()
    finally:
        _sync_lock.release()
    return summary


def discard(op_id, user):
    from app.core.access import audit
    item = load_item(op_id)
    if item['state'] not in ('conflicto', 'error', 'pendiente'):
        return
    _set(op_id, state='descartado', message=f'Descartado por {user.username}', synced_at=datetime.utcnow().isoformat())
    audit('sync', 'Pendiente descartado', f"{KINDS.get(item['kind'])} {op_id[:8]}: {item.get('message')}", user)


def _clean_done():
    limit = time.time() - KEEP_DONE_DAYS * 86400
    for item in items(('sincronizado', 'descartado')):
        folder = os.path.join(outbox_dir(), item['id'])
        try:
            if os.path.getmtime(os.path.join(folder, 'item.json')) < limit:
                shutil.rmtree(folder, ignore_errors=True)
        except OSError:
            pass


# ---------------------------------------------------------------------------
# Integración con Flask
# ---------------------------------------------------------------------------
def install(app):
    from flask import flash, g, jsonify, redirect, render_template, request, url_for
    from flask_login import current_user
    from sqlalchemy.exc import DatabaseError, OperationalError

    @app.context_processor
    def _offline_context():
        if not app.config.get('DATA_OFFLINE'):
            return {'sami_offline': None}
        return {'sami_offline': {'mirror': mirror_info(), 'pending': pending_count(),
                                 'primary': app.config.get('DATA_PRIMARY')}}

    if app.config.get('DATA_OFFLINE'):
        @app.before_request
        def _read_only():
            endpoint = request.endpoint
            if not endpoint or endpoint == 'static':
                return None
            if endpoint == 'dashboard.health':
                return jsonify(status='offline', detail='Sin acceso a la carpeta de datos'), 503
            if not app.config.get('DATA_MIRROR'):
                return render_template('offline_wait.html', tried=app.config.get('DATA_TRIED', [])), 503
            if request.method in ('GET', 'HEAD', 'OPTIONS'):
                return None
            if endpoint not in ALLOWED_POST:
                text = ('Sin conexión al servidor sólo se puede consultar, reportar avisos y agregar evidencias. '
                        'Lo demás se podrá guardar cuando vuelva la conexión.')
                if request.is_json or request.headers.get('X-Requested-With') == 'XMLHttpRequest':
                    return jsonify(ok=False, success=False, message=text), 503
                flash(text, 'warning')
                return redirect(request.referrer or url_for('dashboard.index'))
            if not current_user.is_authenticated:
                return None
            if endpoint == 'incidents.create':
                from app.models.equipment import Equipment
                from app import db
                title = (request.form.get('title') or '').strip()
                if not title:
                    flash('El título es obligatorio.', 'danger')
                    return redirect(url_for('incidents.create'))
                eq_id = request.form.get('equipment_id', type=int)
                eq = db.session.get(Equipment, eq_id) if eq_id else None
                op = queue('incident', request.form.to_dict(), request.files.getlist('photos'), current_user,
                           {'equipment_code': eq.code if eq else None})
                flash(f'Aviso guardado en esta computadora (pendiente {op[:8]}). Se enviará solo cuando vuelva la '
                      'conexión.', 'success')
                return redirect(url_for('config.sync'))
            if endpoint == 'attachments.upload_file':
                from app import db
                from app.blueprints.attachments import allowed_file
                from app.models.work_order import WorkOrder
                order = db.session.get(WorkOrder, request.view_args['order_id'])
                f = request.files.get('file')
                if not order or not f or not f.filename or not allowed_file(f.filename):
                    flash('Elige un archivo permitido.', 'danger')
                elif current_user.role not in ('admin', 'supervisor') and order.assigned_to_id != current_user.id:
                    flash('No tienes permiso para subir archivos a esta OT', 'danger')
                else:
                    queue('order_evidence', {'order_id': order.id, 'description': request.form.get('description', '')}, [f],
                          current_user, {'number': order.number})
                    flash('Evidencia guardada en esta computadora. Se enviará sola cuando vuelva la conexión.', 'success')
                return redirect(request.referrer or url_for('config.sync'))
            return None
        return

    def _lost(exc):
        """¿El error se debe a que se perdió la carpeta de datos?"""
        import config
        import data_paths
        return config.DATA_IS_NETWORK and not data_paths.probe(config.DATA_DIR, timeout=4)['ok']

    @app.errorhandler(OperationalError)
    @app.errorhandler(DatabaseError)
    @app.errorhandler(OSError)
    def _connection_lost(exc):
        if getattr(g, '_sami_lost', False) or not _lost(exc):
            raise exc
        g._sami_lost = True
        app.logger.error('Se perdió la carpeta de datos: %s', exc)
        request_switch(app)
        return render_template('offline_wait.html', tried=[], lost=True), 503


_switching = threading.Event()


def request_switch(app):
    """Reinicia SAMI para que tome otra ruta o el modo consulta (una sola vez)."""
    restart = app.config.get('SAMI_RESTART')
    if restart and not _switching.is_set():
        _switching.set()
        restart()


def watch(app, interval=20):
    """Vigila la conexión: con red, refresca la copia y envía pendientes; sin red, espera a que vuelva."""
    import config
    import data_paths

    def online_loop():
        failures = 0
        tick = 0
        while not _switching.is_set():
            time.sleep(interval)
            tick += 1
            if not data_paths.probe(config.DATA_DIR, timeout=5)['ok']:
                failures += 1
                if failures >= 2:
                    app.logger.error('La carpeta de datos dejó de responder: %s', config.DATA_DIR)
                    return request_switch(app)
                continue
            failures = 0
            if tick % max(1, int(60 / interval)) == 0:
                with app.app_context():
                    try:
                        refresh_mirror()
                        if items(('pendiente', 'error')):
                            with app.test_request_context('/', base_url=app.config.get('BASE_URL')):
                                sync_all()
                    except Exception:
                        app.logger.exception('Copia local o sincronización')

    def offline_loop():
        while not _switching.is_set():
            time.sleep(interval)
            found = data_paths.resolve(config.DATA_PRIMARY, config.LOCAL_DIR, log=lambda *_: None)
            if found['online']:
                app.logger.info('Volvió la conexión con %s', found['path'])
                return request_switch(app)

    if not config.DATA_IS_NETWORK and not app.config.get('DATA_OFFLINE'):
        return
    target = offline_loop if app.config.get('DATA_OFFLINE') else online_loop
    threading.Thread(target=target, daemon=True, name='sami-red').start()


def start(app):
    """Primer paso al arrancar el servidor con red: copia local y pendientes de la vez anterior."""
    if app.config.get('DATA_OFFLINE'):
        return

    def first():
        time.sleep(5)
        with app.test_request_context('/', base_url=app.config.get('BASE_URL')):
            try:
                refresh_mirror()
                sync_all()
            except Exception:
                app.logger.exception('Copia local o sincronización inicial')
    threading.Thread(target=first, daemon=True, name='sami-inicio').start()
