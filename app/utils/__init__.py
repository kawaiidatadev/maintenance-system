# app/utils/__init__.py

from datetime import datetime, date
import pytz


def _setting(key, default=None):
    # Importación diferida: importar app.models aquí causaba un ciclo
    # app.utils -> app.models -> app.blueprints -> ... -> email_dispatcher -> app.utils
    from app.models.setting import Setting
    return Setting.get(key, default)


def get_timezone():
    """Retorna la zona horaria configurada en el sistema."""
    tz_str = _setting('timezone', 'America/Mexico_City')
    try:
        return pytz.timezone(tz_str)
    except:
        return pytz.timezone('America/Mexico_City')


def localize_datetime(dt):
    """
    Convierte un datetime UTC a la zona horaria configurada.
    Retorna un datetime con zona horaria local.
    Soporta objetos date y datetime.
    """
    if dt is None:
        return None

    # Si es date (sin hora), convertirlo a datetime
    if isinstance(dt, date) and not isinstance(dt, datetime):
        dt = datetime.combine(dt, datetime.min.time())

    tz = get_timezone()
    # Si dt es naive, asumimos que está en UTC
    if dt.tzinfo is None:
        dt = pytz.UTC.localize(dt)
    return dt.astimezone(tz)


def parse_local_datetime(value):
    """
    Parsea un string de datetime-local (YYYY-MM-DDTHH:MM) y lo convierte a UTC.
    Retorna un datetime naive en UTC para guardar en BD.
    """
    if not value:
        return None
    try:
        # Parsear como datetime local (sin zona horaria)
        dt = datetime.strptime(value, '%Y-%m-%dT%H:%M')
        # Asignar zona horaria local
        tz = get_timezone()
        local_dt = tz.localize(dt)
        # Convertir a UTC y eliminar zona horaria para guardar en BD
        utc_dt = local_dt.astimezone(pytz.UTC)
        return utc_dt.replace(tzinfo=None)
    except ValueError:
        return None


def format_date(dt, format_str=None):
    """
    Formatea una fecha según la configuración, aplicando zona horaria.
    Soporta objetos date y datetime.
    """
    if dt is None:
        return ''

    # Si es date (sin hora), formatear sin zona horaria
    if isinstance(dt, date) and not isinstance(dt, datetime):
        if format_str is None:
            format_str = _setting('date_format')
            if not format_str:
                format_str = '%d/%m/%Y'
        return dt.strftime(format_str)

    # Es datetime, aplicar zona horaria
    if format_str is None:
        format_str = _setting('date_format')
        if not format_str:
            format_str = '%d/%m/%Y'

    if dt.tzinfo is None:
        dt = pytz.UTC.localize(dt)
    tz = get_timezone()
    local_dt = dt.astimezone(tz)
    return local_dt.strftime(format_str)


def format_datetime(dt, format_str=None):
    """
    Formatea una fecha y hora según la configuración, aplicando zona horaria.
    Soporta objetos date y datetime.
    """
    if dt is None:
        return ''

    # Si es date (sin hora), convertirlo a datetime
    if isinstance(dt, date) and not isinstance(dt, datetime):
        dt = datetime.combine(dt, datetime.min.time())

    if format_str is None:
        format_str = _setting('datetime_format')
        if not format_str:
            format_str = '%d/%m/%Y %H:%M'

    if dt.tzinfo is None:
        dt = pytz.UTC.localize(dt)
    tz = get_timezone()
    local_dt = dt.astimezone(tz)
    return local_dt.strftime(format_str)


def time_ago(dt):
    """
    Devuelve tiempo relativo (hace X minutos/horas/días).
    Soporta objetos date y datetime.
    """
    if dt is None:
        return ''

    # Si es date (sin hora), convertirlo a datetime
    if isinstance(dt, date) and not isinstance(dt, datetime):
        dt = datetime.combine(dt, datetime.min.time())

    # Asegurar que dt es timezone-aware en UTC
    if dt.tzinfo is None:
        dt = pytz.UTC.localize(dt)

    now = datetime.utcnow()
    now = pytz.UTC.localize(now)

    diff = now - dt
    seconds = diff.total_seconds()

    if seconds < 60:
        return 'hace unos segundos'

    minutes = int(seconds // 60)
    if minutes < 60:
        return f'hace {minutes} min' if minutes > 1 else 'hace 1 min'

    hours = int(minutes // 60)
    if hours < 24:
        return f'hace {hours} h' if hours > 1 else 'hace 1 h'

    days = int(hours // 24)
    if days < 7:
        return f'hace {days} días' if days > 1 else 'hace 1 día'

    # Si es más de una semana, mostrar fecha
    return format_date(dt)


def get_current_time_local():
    """
    Retorna la hora actual en la zona horaria local.
    Útil para mensajes y logs.
    """
    tz = get_timezone()
    now = datetime.utcnow()
    now = pytz.UTC.localize(now)
    return now.astimezone(tz)


def format_time_compact(dt):
    """
    Formatea solo hora:minutos en formato 24h.
    Soporta objetos date y datetime.
    """
    if dt is None:
        return ''

    # Si es date (sin hora), convertirlo a datetime
    if isinstance(dt, date) and not isinstance(dt, datetime):
        dt = datetime.combine(dt, datetime.min.time())

    if dt.tzinfo is None:
        dt = pytz.UTC.localize(dt)
    tz = get_timezone()
    local_dt = dt.astimezone(tz)
    return local_dt.strftime('%H:%M')

# ============================================
# FUNCIONES DE MONEDA (importadas desde currency_utils)
# ============================================

# Estas funciones se importan desde currency_utils para evitar import circulares.
# Se inyectan en el contexto global desde app/__init__.py

# Para uso en templates, se importan:
# from app.utils.currency_utils import format_amount, format_amount_for_user