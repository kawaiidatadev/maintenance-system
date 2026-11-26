"""Actualización automática de tasas de cambio, en segundo plano y sin molestar al usuario.

Cuándo corre:
* Al arrancar SAMI (a los pocos segundos, sin retrasar la apertura) y después cada hora revisa si ya toca
  (cada «rates.interval_hours», 12 h por defecto). La última actualización se guarda en la base, así que si
  varias PCs comparten la base sólo una consulta internet por periodo.
* Al terminar la instalación (``SAMI.exe --tasas``, oculto), para que al abrir por primera vez ya haya tasas.
* Con el botón «Actualizar ahora» de Configuración › Monedas y tasas de cambio.

De dónde salen (en este orden, la primera que responda):
1. Banxico, tipo de cambio FIX del dólar (el oficial que publica el DOF). Sólo si se capturó un token gratuito
   del SIE de Banxico y la moneda base es MXN.
2. Frankfurter (tipos de referencia del Banco Central Europeo), gratuito y sin registro.
3. open.er-api.com, gratuito y sin registro (cubre más monedas).

Reglas: nunca reemplaza una tasa capturada a mano para el mismo día; sin internet no pasa nada (se reintenta más
tarde) y el sistema sigue usando la última tasa conocida; las monedas sin fuente (p. ej. BTC) se capturan a mano.
Las consultas sólo piden tasas públicas: no se envía ningún dato de la empresa ni de los usuarios.
"""
import json
import logging
import threading
import urllib.request
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation

log = logging.getLogger(__name__)

TIMEOUT = 8
USER_AGENT = 'SAMI-tasas/1.0'
SOURCES = {'manual': 'Manual', 'banxico': 'Banxico FIX', 'ecb': 'Banco Central Europeo', 'erapi': 'ExchangeRate-API',
           'forex': 'forex-python'}
_lock = threading.Lock()


def _setting(key, default=None):
    from app.models.setting import Setting
    value = Setting.get(key)
    return default if value in (None, '') else value


def enabled():
    return str(_setting('rates.auto', 'true')).lower() in ('true', '1', 'si', 'sí', 'on')


def interval_hours():
    try:
        return max(1, int(_setting('rates.interval_hours', 12)))
    except (TypeError, ValueError):
        return 12


def status():
    """Último intento y resultado, para mostrar en pantalla."""
    def _dt(key):
        try:
            return datetime.fromisoformat(_setting(key)) if _setting(key) else None
        except ValueError:
            return None
    return {'enabled': enabled(), 'interval': interval_hours(), 'last_ok': _dt('rates.last_ok'),
            'last_attempt': _dt('rates.last_attempt'), 'message': _setting('rates.last_message', ''),
            'banxico': bool(_setting('rates.banxico_token'))}


def is_due(now=None):
    if not enabled():
        return False
    now = now or datetime.now()
    st = status()
    if st['last_ok'] and now - st['last_ok'] < timedelta(hours=st['interval']):
        return False
    # Sin internet: no reintentar en cada revisión, sólo cada 30 minutos
    if st['last_attempt'] and now - st['last_attempt'] < timedelta(minutes=30) and \
            (not st['last_ok'] or st['last_attempt'] > st['last_ok']):
        return False
    return True


# ---------------------------------------------------------------------------------------------------------
# Fuentes
# ---------------------------------------------------------------------------------------------------------
def _get_json(url, headers=None):
    req = urllib.request.Request(url, headers={'User-Agent': USER_AGENT, 'Accept': 'application/json', **(headers or {})})
    with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:   # noqa: S310 - URL fija de un proveedor público
        return json.loads(resp.read().decode('utf-8'))


def _banxico(base, codes):
    """FIX del dólar: pesos por 1 USD. Devuelve {código: (tasa a base, fecha)}."""
    token = _setting('rates.banxico_token')
    if not token or base != 'MXN' or 'USD' not in codes:
        return {}
    data = _get_json('https://www.banxico.org.mx/SieAPIRest/service/v1/series/SF43718/datos/oportuno',
                     {'Bmx-Token': token})
    item = data['bmx']['series'][0]['datos'][0]
    day = datetime.strptime(item['fecha'], '%d/%m/%Y').date()
    return {'USD': (Decimal(item['dato'].replace(',', '')), day)}


def _ecb(base, codes):
    """Frankfurter: 1 base = x moneda. Se invierte para guardar «1 moneda = x base»."""
    wanted = ','.join(sorted(codes))
    data = None
    for host in ('https://api.frankfurter.dev/v1', 'https://api.frankfurter.app'):
        try:
            data = _get_json(f'{host}/latest?base={base}&symbols={wanted}')
            break
        except Exception:   # noqa: BLE001 - se prueba el otro dominio
            continue
    if not data:
        return {}
    day = datetime.strptime(data['date'], '%Y-%m-%d').date()
    return {code: (Decimal('1') / Decimal(str(value)), day) for code, value in data.get('rates', {}).items()
            if code in codes and value}


def _erapi(base, codes):
    data = _get_json(f'https://open.er-api.com/v6/latest/{base}')
    if data.get('result') != 'success':
        return {}
    try:
        day = datetime.utcfromtimestamp(int(data['time_last_update_unix'])).date()
    except (KeyError, ValueError, TypeError):
        day = date.today()
    return {code: (Decimal('1') / Decimal(str(value)), day) for code, value in data.get('rates', {}).items()
            if code in codes and value}


PROVIDERS = (('banxico', _banxico), ('ecb', _ecb), ('erapi', _erapi))


def fetch(base, codes):
    """Consulta las fuentes en orden. Devuelve ({código: (tasa, fecha, fuente)}, [errores])."""
    found, errors = {}, []
    pending = set(codes)
    for name, provider in PROVIDERS:
        if not pending:
            break
        try:
            for code, (rate, day) in provider(base, pending).items():
                if rate and rate > 0:
                    found[code] = (rate, day, name)
                    pending.discard(code)
        except Exception as exc:   # noqa: BLE001 - sin internet, proxy, proveedor caído: se prueba el siguiente
            errors.append(f'{SOURCES[name]}: {exc.__class__.__name__}')
    return found, errors


# ---------------------------------------------------------------------------------------------------------
# Guardado
# ---------------------------------------------------------------------------------------------------------
def update_now(force=True):
    """Actualiza las tasas de todas las monedas activas contra la moneda base. Nunca lanza excepciones."""
    from app import db
    from app.models.currency import Currency, ExchangeRate
    from app.models.setting import Setting
    from app.services.money import base_code
    if not _lock.acquire(blocking=False):
        return {'ok': False, 'message': 'Ya hay una actualización en curso.', 'saved': 0}
    try:
        if not force and not is_due():
            return {'ok': True, 'message': 'Las tasas están al día.', 'saved': 0, 'skipped': True}
        now = datetime.now()
        Setting.set('rates.last_attempt', now.isoformat(timespec='seconds'))
        base = base_code()
        currencies = {c.code: c for c in Currency.query.filter_by(is_active=True)}
        codes = {code for code in currencies if code != base}
        if base not in currencies:
            currencies.update({c.code: c for c in Currency.query.filter_by(code=base)})
        if not codes:
            Setting.set('rates.last_ok', now.isoformat(timespec='seconds'))
            Setting.set('rates.last_message', 'Sólo está activa la moneda base: no se necesitan tasas.')
            return {'ok': True, 'message': 'Sólo está activa la moneda base.', 'saved': 0}
        found, errors = fetch(base, codes)
        saved, kept = 0, 0
        for code, (rate, day, source) in found.items():
            entry = ExchangeRate.query.filter_by(from_currency_id=currencies[code].id,
                                                 to_currency_id=currencies[base].id, date=day).first()
            if entry is not None and (getattr(entry, 'source', None) or 'manual') == 'manual':
                kept += 1          # lo capturado a mano manda
                continue
            if entry is None:
                entry = ExchangeRate(from_currency_id=currencies[code].id, to_currency_id=currencies[base].id, date=day)
                db.session.add(entry)
            try:
                entry.rate = rate.quantize(Decimal('0.0000000001'))
            except InvalidOperation:
                entry.rate = rate
            entry.source = source
            saved += 1
        db.session.commit()
        missing = sorted(codes - set(found))
        if found:
            Setting.set('rates.last_ok', now.isoformat(timespec='seconds'))
        parts = []
        if saved:
            parts.append(f'{saved} tasa(s) actualizada(s)')
        if kept:
            parts.append(f'{kept} se dejaron como las capturaste a mano')
        if missing:
            parts.append('sin fuente automática: ' + ', '.join(missing) + ' (captúralas a mano)')
        if not found:
            parts.append('no hubo conexión con las fuentes; se reintentará más tarde')
        message = '; '.join(parts).capitalize() + '.'
        Setting.set('rates.last_message', message[:300])
        if errors and not found:
            log.info('Tasas: sin conexión (%s)', '; '.join(errors))
        return {'ok': bool(found) or not codes, 'message': message, 'saved': saved, 'missing': missing, 'errors': errors}
    except Exception as exc:   # noqa: BLE001 - nunca debe tumbar al servidor ni al instalador
        try:
            db.session.rollback()
        except Exception:   # noqa: BLE001
            pass
        log.exception('Actualización de tasas')
        return {'ok': False, 'message': f'No se pudo actualizar: {exc}', 'saved': 0}
    finally:
        _lock.release()


def scheduled_check():
    """Tarea del programador (cada hora): actualiza sólo si ya toca."""
    if is_due():
        update_now(force=False)
