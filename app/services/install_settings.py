"""Datos de la planta capturados por el instalador (v2.21).

El instalador escribe un archivo ``clave=valor`` y ejecuta ``SAMI.exe --init --ajustes "<archivo>"``.
Sólo se aceptan las claves de ``ALLOWED``; cada valor se valida con el esquema del Centro de configuración.
No se sobrescribe lo que ya se haya guardado desde SAMI (a menos que ``force=True``).
"""
import os
import re

# clave del archivo -> clave del Centro de configuración
ALLOWED = {
    'company_name': 'company_name',
    'company.plant': 'company.plant',
    'company.maintenance_email': 'company.maintenance_email',
    'timezone': 'timezone',
    'backup.folder': 'backup.folder',
    'backup.hour': 'backup.hour',
    'backup.retention_days': 'backup.retention_days',
    'line_stops.require_confirmation': 'line_stops.require_confirmation',
    'line_stops.auto_incident': 'line_stops.auto_incident',
    'notifications.digest_hour': 'notifications.digest_hour',
}
EMAIL_RE = re.compile(r'^[^@\s]+@[^@\s]+\.[^@\s]+$')


def read_file(path):
    """{clave: valor} de un archivo clave=valor (UTF-8, con o sin BOM). Ignora comentarios y renglones vacíos."""
    values = {}
    if not path or not os.path.exists(path):
        return values
    with open(path, encoding='utf-8-sig') as fh:
        for line in fh.read().splitlines():
            line = line.strip()
            if not line or line.startswith('#') or '=' not in line:
                continue
            key, value = line.split('=', 1)
            values[key.strip()] = value.strip()
    return values


def _clean(key, raw):
    """Valor listo para guardar, o None si no es válido."""
    from app.core.settings_schema import FIELDS
    field = FIELDS.get(key)
    if field is None:
        return None
    raw = (raw or '').strip()
    if raw == '':
        return None
    if field.type == 'bool':
        return 'true' if raw.lower() in ('1', 'true', 'yes', 'si', 'sí', 'on') else 'false'
    if field.type == 'int':
        try:
            value = int(raw)
        except ValueError:
            return None
        if (field.min is not None and value < field.min) or (field.max is not None and value > field.max):
            return None
        return str(value)
    if field.type == 'select':
        allowed = {str(c[0]) for c in field.choices}
        return raw if raw in allowed else None
    if key == 'company.maintenance_email' and not EMAIL_RE.match(raw):
        return None
    return raw[:200]


def _chosen(key):
    """True si alguien ya eligió un valor distinto del que siembra SAMI por defecto."""
    from app.core.settings_schema import FIELDS
    from app.models.setting import Setting
    from app.services.seed_data import DEFAULT_SETTINGS
    current = Setting.get(key)
    defaults = {'', str(FIELDS[key].default), str(DEFAULT_SETTINGS.get(key, ''))}
    if FIELDS[key].type == 'bool':
        defaults |= {'true' if FIELDS[key].default else 'false'}
    return current is not None and current not in defaults


def apply(path=None, values=None, force=False):
    """Aplica los datos del instalador. Devuelve (aplicados, ignorados) como listas de claves."""
    from app.models.setting import Setting
    data = dict(values or {})
    if path:
        data.update(read_file(path))
    applied, skipped = [], []
    for key, raw in data.items():
        if key == 'currency':
            (applied if _apply_currency(raw, force) else skipped).append(key)
            continue
        target = ALLOWED.get(key)
        value = _clean(target, raw) if target else None
        if value is None or (not force and _chosen(target)):
            skipped.append(key)
            continue
        Setting.set(target, value)
        applied.append(key)
    return applied, skipped


def _apply_currency(code, force=False):
    from app import db
    from app.models.currency import Currency
    from app.models.setting import Setting
    code = (code or '').strip().upper()
    if not re.fullmatch(r'[A-Z]{3}', code):
        return False
    currency = Currency.query.filter_by(code=code).first()
    if currency is None:
        return False
    current = Setting.get('base_currency_id')
    mxn = Currency.query.filter_by(code='MXN').first()
    # en una base nueva la moneda base sembrada es MXN: se puede cambiar; si alguien ya eligió otra, se respeta
    if current and not force and not (mxn and current == str(mxn.id)):
        return current == str(currency.id)
    if not currency.is_active:
        currency.is_active = True
        db.session.commit()
    Setting.set('base_currency_id', str(currency.id))
    return True
