"""
Configuración central de SAMI (Sistema de Asistencia al Mantenimiento Industrial).

Orden de carga de variables:
  1. <SAMI_DATA_DIR>/sami.env   (instalación en Windows: C:\\ProgramData\\SAMI\\sami.env)
  2. .env.local                 (desarrollo)
  3. .env                       (desarrollo / docker)

Motor de base de datos:
  - DATABASE_URL explícita (cualquier URL de SQLAlchemy), o
  - DB_ENGINE=sqlite  -> archivo <DATA_DIR>/sami.db   (modo autocontenido, por defecto en el instalador)
  - DB_ENGINE=mysql   -> DB_HOST / DB_PORT / DB_USER / DB_PASSWORD / DB_NAME
"""
import os
import sys
from urllib.parse import quote_plus

from dotenv import load_dotenv

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
IS_FROZEN = getattr(sys, 'frozen', False)


def _default_local_dir():
    """Instalación para todos (admin): %PROGRAMDATA%/SAMI. Instalación por usuario (sin admin):
    %LOCALAPPDATA%/SAMI. Se usa la que tenga sami.env."""
    if not IS_FROZEN:
        return BASE_DIR
    machine = os.path.join(os.environ.get('PROGRAMDATA') or os.path.expanduser('~'), 'SAMI')
    user = os.path.join(os.environ.get('LOCALAPPDATA') or os.path.expanduser('~'), 'SAMI')
    if os.path.exists(os.path.join(user, 'sami.env')):
        return user
    if os.path.exists(os.path.join(machine, 'sami.env')):
        return machine
    return user


# Carpeta LOCAL: configuración (sami.env) y bitácoras. Siempre en el equipo servidor.
LOCAL_DIR = os.path.abspath(os.environ.get('SAMI_LOCAL_DIR') or _default_local_dir())

# ============================================================
# CARGA DE VARIABLES DE ENTORNO
# ============================================================
# Instalado: sami.env manda sobre variables de entorno globales del equipo
load_dotenv(os.path.join(LOCAL_DIR, 'sami.env'), override=IS_FROZEN)
if not IS_FROZEN:
    load_dotenv(os.path.join(BASE_DIR, '.env.local'), override=False)
    load_dotenv(os.path.join(BASE_DIR, '.env'), override=False)

# Carpeta de DATOS: base de datos SQLite y archivos subidos. Puede ser una ruta de red,
# p. ej. \\servidor\Mantenimiento\SAMI (la define el instalador en sami.env como SAMI_DATA_DIR).
DATA_DIR = os.environ.get('SAMI_DATA_DIR') or LOCAL_DIR
if not DATA_DIR.startswith(('\\', '//')):
    DATA_DIR = os.path.abspath(DATA_DIR)

# Elige la dirección del servidor que responda (\\\\servidor o su IP) y nunca impide arrancar
import data_paths  # noqa: E402
DATA_PRIMARY = DATA_DIR
def _db_engine():
    """sqlite salvo que se pida MySQL a propósito con DB_ENGINE=mysql. Antes, en desarrollo, se iba a MySQL por
    defecto y tomaba DB_NAME de variables globales de OTROS sistemas (p. ej. una base contable): SAMI creaba ahí
    sus tablas. Ahora sin DB_ENGINE explícito siempre es la base SQLite propia."""
    return (os.environ.get('DB_ENGINE') or 'sqlite').lower()


DATA_STATE = data_paths.resolve(DATA_PRIMARY, LOCAL_DIR) if _db_engine() == 'sqlite' \
    else {'online': True, 'path': DATA_PRIMARY, 'primary': DATA_PRIMARY, 'identity': None, 'tried': []}
DATA_OFFLINE = not DATA_STATE['online']
# Sin conexión no se toca la red: todo lo que sea de trabajo va a la carpeta local
OFFLINE_DIR = os.path.join(LOCAL_DIR, 'espejo')
DATA_DIR = OFFLINE_DIR if DATA_OFFLINE else DATA_STATE['path']
BASE_DATA_DIR = DATA_DIR  # carpeta de PRODUCCIÓN

# Configuración COMPARTIDA por todas las PCs que usan la misma carpeta de datos
# (clave secreta, LDAP…). La escribe el primer equipo instalado; lo local tiene prioridad.
# Se toma de producción: los entornos de pruebas/capacitación comparten LDAP y clave.
try:
    load_dotenv(os.path.join(BASE_DATA_DIR, 'sami_shared.env'), override=False)
except OSError:
    pass

# ============================================================
# ENTORNOS: Producción, Pruebas y Capacitación
# ============================================================
# Cada entorno es una instancia independiente (su propia carpeta de datos, base y puerto).
# Se elige con SAMI_ENV (o `SAMI.exe --env pruebas`). Sobrescribibles con
# SAMI_ENV_<CLAVE>_DIR / _PORT / _LABEL / _DB_NAME (MySQL).
ENV_DEFINITIONS = (
    # clave, etiqueta, color bootstrap, sufijo de carpeta, desplazamiento de puerto, descripción
    ('produccion', 'Producción', 'success', '', 0, 'Datos reales de operación.'),
    ('pruebas', 'Pruebas', 'warning', '_Pruebas', 1,
     'Para probar cambios, configuraciones y flujos sin afectar los datos reales.'),
    ('capacitacion', 'Capacitación', 'info', '_Capacitacion', 2,
     'Para entrenar a usuarios nuevos con datos de práctica.'),
)
_ENV_ALIASES = {'prod': 'produccion', 'production': 'produccion', 'producción': 'produccion',
                'test': 'pruebas', 'testing': 'pruebas', 'qa': 'pruebas', 'prueba': 'pruebas',
                'training': 'capacitacion', 'capacitación': 'capacitacion', 'entrenamiento': 'capacitacion'}


def normalize_env(value):
    key = (value or 'produccion').strip().lower()
    key = _ENV_ALIASES.get(key, key)
    return key if key in {d[0] for d in ENV_DEFINITIONS} else 'produccion'


def environment_list(base_data_dir=None, base_port=None, explicit_data_dir=None):
    """Entornos con su carpeta, puerto y carpeta de archivos ya resueltos."""
    base_data_dir = base_data_dir or BASE_DATA_DIR
    explicit_data_dir = os.environ.get('SAMI_DATA_DIR') if explicit_data_dir is None else explicit_data_dir
    if base_port is None:
        try:
            base_port = int(os.environ.get('PORT', '5000'))
        except ValueError:
            base_port = 5000
    result = []
    for key, label, color, suffix, offset, description in ENV_DEFINITIONS:
        up = key.upper()
        if key == 'produccion':
            data_dir = base_data_dir
        elif explicit_data_dir:
            # Carpeta hermana: \\servidor\Mantenimiento\SAMI -> \\servidor\Mantenimiento\SAMI_Pruebas
            data_dir = base_data_dir.rstrip('\\/') + suffix
        else:
            # Desarrollo (sin carpeta de datos explícita): dentro de _build (ignorado por git)
            data_dir = os.path.join(BASE_DIR, '_build', 'entornos', key)
        data_dir = os.environ.get(f'SAMI_ENV_{up}_DIR') or data_dir
        if key == 'produccion' and not IS_FROZEN and not explicit_data_dir:
            uploads = os.environ.get('UPLOAD_FOLDER') or os.path.join(BASE_DIR, 'app', 'static', 'uploads')
        elif key == 'produccion':
            uploads = os.environ.get('UPLOAD_FOLDER') or os.path.join(data_dir, 'uploads')
        else:
            uploads = os.path.join(data_dir, 'uploads')
        result.append({
            'key': key, 'label': os.environ.get(f'SAMI_ENV_{up}_LABEL') or label, 'color': color,
            'port': int(os.environ.get(f'SAMI_ENV_{up}_PORT') or base_port + offset),
            'data_dir': data_dir, 'uploads': uploads, 'description': description,
            'is_production': key == 'produccion',
        })
    return result


SAMI_ENV = normalize_env(os.environ.get('SAMI_ENV'))
ENVIRONMENTS = environment_list()
CURRENT_ENV = next(e for e in ENVIRONMENTS if e['key'] == SAMI_ENV)
DATA_DIR = CURRENT_ENV['data_dir']
if not DATA_DIR.startswith(('\\', '//')):
    DATA_DIR = os.path.abspath(DATA_DIR)
ENV_PORT = CURRENT_ENV['port']


def is_network_path(path):
    r"""UNC (\\servidor\recurso) o unidad de red mapeada."""
    if not path:
        return False
    if path.startswith(('\\', '//')):
        return True
    if os.name == 'nt' and len(path) >= 2 and path[1] == ':':
        try:
            import ctypes
            return ctypes.windll.kernel32.GetDriveTypeW(path[:2] + '\\') == 4  # DRIVE_REMOTE
        except Exception:
            return False
    return False


DATA_IS_NETWORK = is_network_path(DATA_DIR)

# SQLite en carpeta de red: WAL no es seguro (requiere memoria compartida local)
os.environ.setdefault('SAMI_SQLITE_JOURNAL', 'DELETE' if is_network_path(DATA_DIR) else 'WAL')


def _env_bool(name, default=False):
    value = os.environ.get(name)
    if value is None:
        return default
    return value.strip().lower() in ('1', 'true', 'yes', 'si', 'sí', 'on')


def build_database_uri(db_name=None):
    explicit = os.environ.get('DATABASE_URL')
    if explicit and not db_name:
        return explicit

    engine = _db_engine()
    if engine == 'sqlite':
        # SQLITE_NAME propio: DB_NAME puede venir de variables globales de otros sistemas
        filename = (db_name or os.environ.get('SQLITE_NAME') or 'sami') + '.db'
        path = os.path.join(DATA_DIR, 'consulta.db' if DATA_OFFLINE else filename)
        if not path.startswith(('\\\\', '//')):
            path = path.replace('\\', '/')
        # UNC: se conserva tal cual (sqlite:///\\servidor\Mantenimiento\SAMI\sami.db)
        return 'sqlite:///' + path

    user = os.environ.get('DB_USER', 'root')
    password = quote_plus(os.environ.get('DB_PASSWORD', ''))
    host = os.environ.get('DB_HOST', 'localhost')
    port = os.environ.get('DB_PORT', '3306')
    name = db_name or os.environ.get('DB_NAME', 'maintenance_db')
    if not db_name and SAMI_ENV != 'produccion':  # cada entorno, su propia base MySQL
        name = os.environ.get(f'SAMI_ENV_{SAMI_ENV.upper()}_DB_NAME') or f'{name}_{SAMI_ENV}'
    return f'mysql+pymysql://{user}:{password}@{host}:{port}/{name}?charset=utf8mb4'


def build_engine_options(uri):
    if uri.startswith('sqlite'):
        options = {
            'pool_pre_ping': True,
            'connect_args': {'check_same_thread': False, 'timeout': 30},
        }
        if is_network_path(DATA_DIR):
            # Varias PCs comparten el archivo: no retener conexiones (ni bloqueos) entre peticiones
            from sqlalchemy.pool import NullPool
            options['poolclass'] = NullPool
            options.pop('pool_pre_ping')
        return options
    return {
        'pool_pre_ping': True,
        'pool_recycle': 3600,
        'pool_size': 10,
        'max_overflow': 20,
    }


# ============================================================
# CONFIGURACIÓN
# ============================================================
def _secret_key():
    """Clave de las sesiones. Instalado: si no está en la configuración, se genera una sola vez y la
    comparten todas las PCs que usan la misma carpeta de datos (secret.key)."""
    key = os.environ.get('SECRET_KEY')
    if key:
        return key
    if not IS_FROZEN:
        return 'cambia-esta-clave-en-sami.env'
    import secrets
    path = os.path.join(BASE_DATA_DIR, 'secret.key')
    try:
        os.makedirs(BASE_DATA_DIR, exist_ok=True)
        with open(path, 'x', encoding='ascii') as fh:   # sólo la primera PC la crea
            fh.write(secrets.token_hex(32))
    except OSError:
        pass
    try:
        with open(path, encoding='ascii') as fh:
            key = fh.read().strip()
    except OSError:
        key = ''
    return key if len(key) >= 32 else secrets.token_hex(32)


class Config:
    SECRET_KEY = _secret_key()
    DATA_OFFLINE = DATA_OFFLINE
    DATA_PRIMARY = DATA_PRIMARY
    DATA_TRIED = DATA_STATE['tried']
    SQLALCHEMY_TRACK_MODIFICATIONS = False

    DATA_DIR = DATA_DIR
    # Todos los archivos subidos/generados viven aquí (escribible por el usuario)
    UPLOAD_FOLDER = CURRENT_ENV['uploads']
    LOCAL_DIR = LOCAL_DIR
    # Bitácoras separadas por entorno (dos procesos no deben rotar el mismo archivo)
    LOG_FOLDER = os.path.join(LOCAL_DIR, 'logs') if SAMI_ENV == 'produccion' \
        else os.path.join(LOCAL_DIR, 'logs', SAMI_ENV)

    # Entorno actual
    SAMI_ENV = SAMI_ENV
    ENV_LABEL = CURRENT_ENV['label']
    ENV_COLOR = CURRENT_ENV['color']
    ENV_PORT = ENV_PORT
    BASE_DATA_DIR = BASE_DATA_DIR
    # Cookies distintas por entorno: los puertos de localhost comparten cookies y sin esto
    # iniciar sesión en Pruebas cerraría la de Producción. Producción conserva los nombres de siempre.
    SESSION_COOKIE_NAME = 'session' if SAMI_ENV == 'produccion' else f'sami_session_{SAMI_ENV}'
    REMEMBER_COOKIE_NAME = 'remember_token' if SAMI_ENV == 'produccion' else f'sami_remember_{SAMI_ENV}'

    MAX_CONTENT_LENGTH = int(os.environ.get('MAX_UPLOAD_MB', '32')) * 1024 * 1024

    SQLALCHEMY_DATABASE_URI = build_database_uri()
    SQLALCHEMY_ENGINE_OPTIONS = build_engine_options(SQLALCHEMY_DATABASE_URI)

    # ============================================
    # URLs (APScheduler + url_for(_external=True))
    # ============================================
    # SERVER_NAME sólo si se define explícitamente: fijarlo rompe el acceso
    # por IPs/nombres distintos (localhost vs IP de red).
    SERVER_NAME = os.environ.get('SERVER_NAME') or None
    PREFERRED_URL_SCHEME = os.environ.get('PREFERRED_URL_SCHEME', 'http')
    BASE_URL = os.environ.get('BASE_URL', 'http://localhost:5000')
    if SAMI_ENV != 'produccion':
        # BASE_URL de sami.env apunta al puerto de producción: ajustarlo al de este entorno
        BASE_URL = BASE_URL.replace(f":{ENVIRONMENTS[0]['port']}", f':{ENV_PORT}')

    # Validez de un escaneo QR como "presencia física" en el equipo
    QR_SCAN_VALID_MINUTES = int(os.environ.get('QR_SCAN_VALID_MINUTES', '60'))

    # MercadoPago
    MERCADOPAGO_PAYMENT_LINK = os.environ.get('MERCADOPAGO_PAYMENT_LINK', 'https://mpago.li/12sPvqp')
    LICENSE_PRICE = 15000

    # Scheduler de alertas
    SCHEDULER_ENABLED = _env_bool('SCHEDULER_ENABLED', True)


class DevelopmentConfig(Config):
    """Configuración para desarrollo"""


class TestingConfig(Config):
    """Configuración para pruebas (SQLite en memoria)"""
    TESTING = True
    SQLALCHEMY_DATABASE_URI = 'sqlite://'
    SQLALCHEMY_ENGINE_OPTIONS = {'connect_args': {'check_same_thread': False}}
    SCHEDULER_ENABLED = False
    SERVER_NAME = None


class ProductionConfig(Config):
    """Configuración para producción"""


config = {
    'development': DevelopmentConfig,
    'testing': TestingConfig,
    'production': ProductionConfig,
    'default': DevelopmentConfig,
}
