"""Estado de la infraestructura: servidor, base de datos, carpeta de datos, sincronización, servicios y sesiones.

Cada componente da (estado, detalle) con estado 'ok' | 'aviso' | 'falla' | 'apagado'. Las pruebas que salen a la red
(LDAP) tienen un tiempo de espera corto para no trabar la pantalla.
"""
import os
import shutil
import socket
import time
from datetime import datetime, timedelta

from flask import current_app

from app import db

STARTED_AT = datetime.utcnow()
ONLINE_MINUTES = 15


def _row(key, name, state, detail, link=None):
    return {'key': key, 'name': name, 'state': state, 'detail': detail, 'link': link}


def database():
    t0 = time.perf_counter()
    try:
        db.session.execute(db.text('SELECT 1'))
        ms = (time.perf_counter() - t0) * 1000
    except Exception as exc:   # noqa: BLE001
        db.session.rollback()
        return _row('db', 'Base de datos', 'falla', f'No responde: {exc.__class__.__name__}')
    url = db.engine.url
    kind = url.get_backend_name()
    detail = f'{"SQLite" if kind == "sqlite" else kind.upper()} · responde en {ms:.0f} ms'
    if kind == 'sqlite' and url.database and os.path.exists(url.database):
        detail += f' · {os.path.getsize(url.database) / 1048576:.1f} MB'
    return _row('db', 'Base de datos', 'aviso' if ms > 500 else 'ok', detail)


def data_folder():
    folder = current_app.config.get('DATA_DIR') or current_app.config.get('UPLOAD_FOLDER') or ''
    if not folder:
        return _row('datos', 'Carpeta de datos', 'aviso', 'Sin carpeta configurada')
    if not os.path.isdir(folder):
        return _row('datos', 'Carpeta de datos', 'falla', 'No se alcanza la carpeta de datos')
    try:
        probe = os.path.join(folder, f'.sami_prueba_{os.getpid()}')
        with open(probe, 'w', encoding='utf-8') as f:
            f.write('ok')
        os.remove(probe)
        writable = True
    except OSError:
        writable = False
    try:
        free = shutil.disk_usage(folder).free / 1073741824
    except OSError:
        free = None
    state = 'falla' if not writable else 'aviso' if (free is not None and free < 2) else 'ok'
    return _row('datos', 'Carpeta de datos', state,
                ('Se puede escribir' if writable else 'Sólo lectura') + (f' · {free:.1f} GB libres' if free is not None else ''))


def sync():
    try:
        from app.core import offline
        if offline.is_offline():
            return _row('sync', 'Sincronización', 'aviso', f'Trabajando sin conexión a la carpeta de red · {offline.pending_count()} cambio(s) por sincronizar')
        pending = offline.pending_count()
        return _row('sync', 'Sincronización', 'aviso' if pending else 'ok', f'{pending} cambio(s) pendientes' if pending else 'Al día')
    except Exception:   # noqa: BLE001
        return _row('sync', 'Sincronización', 'ok', 'Al día')


def _tcp(host, port, timeout=1.5):
    try:
        with socket.create_connection((host, int(port)), timeout=timeout):
            return True
    except OSError:
        return False


def ldap_status():
    from app.core.settings_schema import cfg
    if not cfg('ldap.enabled'):
        return _row('ldap', 'Directorio (LDAP)', 'apagado', 'Apagado: se usan cuentas propias de SAMI')
    servers = [s.strip() for s in (cfg('ldap.server') or '').replace(';', ',').split(',') if s.strip()]
    if not servers:
        return _row('ldap', 'Directorio (LDAP)', 'aviso', 'Encendido pero sin servidor configurado', 'config.section')
    port = 636 if cfg('ldap.use_ssl') else 389
    ok = [s for s in servers if _tcp(s.split('://')[-1].split(':')[0], port)]
    return _row('ldap', 'Directorio (LDAP)', 'ok' if ok else 'falla',
                f'{len(ok)} de {len(servers)} servidor(es) responden en el puerto {port}')


def mail_status():
    try:
        from app.services import mailer
        prov = mailer.provider()
    except Exception:   # noqa: BLE001
        return _row('correo', 'Correo', 'aviso', 'Sin información')
    if prov == 'disabled':
        return _row('correo', 'Correo', 'apagado', 'Envío de correo desactivado', 'config.email_test')
    if prov == 'smtp':
        s = mailer.smtp_settings()
        if not s['host'] or not s['from_email']:
            return _row('correo', 'Correo', 'aviso', 'SMTP sin servidor o sin remitente', 'config.email_test')
        return _row('correo', 'Correo', 'ok', f'SMTP {s["host"]}:{s["port"]} · prueba el envío desde «Correo electrónico»', 'config.email_test')
    return _row('correo', 'Correo', 'ok', 'Brevo', 'config.email_test')


def services():
    from app.core.settings_schema import cfg
    out = []
    prov = cfg('ai.provider') or 'local'
    out.append(_row('ia', 'Inteligencia artificial', 'apagado' if prov == 'local' else 'ok',
                    {'local': 'Sin IA externa', 'openai': 'GPT (OpenAI)', 'anthropic': 'Claude (Anthropic)'}.get(prov, prov), 'config.assistant'))
    try:
        from app.models.setting import Setting
        mode = (Setting.get('erp.mode') or 'none')
        url = Setting.get('erp.b1_service_layer_url') or ''
        out.append(_row('erp', 'ERP (SAP Business One)', 'apagado' if mode == 'none' else ('ok' if url else 'aviso'),
                        'Sin ERP' if mode == 'none' else ('Service Layer configurado' if url else 'Modo SAP B1 sin dirección del Service Layer'), 'compras.erp'))
    except Exception:   # noqa: BLE001
        pass
    return out


def server():
    import config
    from app.core.backup import APP_VERSION
    up = datetime.utcnow() - STARTED_AT
    try:
        from app.services import netinfo
        net = {'solo': 'sólo esta computadora', 'red': 'red de la empresa (HTTPS)'}.get(netinfo.mode(), netinfo.mode())
        host = netinfo.hostname()
        ips = ', '.join(netinfo.local_ips()[:2])
    except Exception:   # noqa: BLE001
        net, host, ips = '—', socket.gethostname(), ''
    return _row('servidor', 'Servidor SAMI', 'ok',
                f'SAMI {APP_VERSION} · {getattr(config, "SAMI_ENV", "")} · {host} ({ips}) · acceso: {net} · encendido hace {_human(up)}')


def _human(delta):
    mins = int(delta.total_seconds() // 60)
    if mins < 60:
        return f'{mins} min'
    hours = mins // 60
    return f'{hours} h' if hours < 48 else f'{hours // 24} días'


def sessions():
    """Personas con actividad reciente (último minuto que pidieron una pantalla)."""
    from app.models.user import User
    since = datetime.utcnow() - timedelta(minutes=ONLINE_MINUTES)
    try:
        rows = (User.query.filter(User.last_seen_at.isnot(None), User.last_seen_at >= since)
                .order_by(User.last_seen_at.desc()).all())
    except Exception:   # noqa: BLE001
        db.session.rollback()
        rows = []
    return rows


def recent_devices(days=30):
    from app.models.user import User
    since = datetime.utcnow() - timedelta(days=days)
    try:
        return (User.query.filter(User.last_seen_at.isnot(None), User.last_seen_at >= since)
                .order_by(User.last_seen_at.desc()).limit(100).all())
    except Exception:   # noqa: BLE001
        db.session.rollback()
        return []


def overall(quick=True):
    """Estado general para el indicador del encabezado (sólo pruebas locales y rápidas)."""
    parts = [database(), data_folder(), sync()]
    if not quick:
        parts += [ldap_status(), mail_status()] + services()
    worst = 'falla' if any(p['state'] == 'falla' for p in parts) else 'aviso' if any(p['state'] == 'aviso' for p in parts) else 'ok'
    return worst, parts


def device_kind(user_agent):
    ua = (user_agent or '').lower()
    if 'mobile' in ua or 'android' in ua or 'iphone' in ua:
        return 'Celular'
    if 'ipad' in ua or 'tablet' in ua:
        return 'Tableta'
    return 'Computadora'
