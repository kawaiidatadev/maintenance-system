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
# p. ej. \\mercury\Mtto_Prod\SAMI (la define el instalador en sami.env como SAMI_DATA_DIR).
DATA_DIR = os.environ.get('SAMI_DATA_DIR') or LOCAL_DIR
if not DATA_DIR.startswith(('\\', '//')):
    DATA_DIR = os.path.abspath(DATA_DIR)

# Configuración COMPARTIDA por todas las PCs que usan la misma carpeta de datos
# (clave secreta, LDAP…). La escribe el primer equipo instalado; lo local tiene prioridad.
try:
    load_dotenv(os.path.join(DATA_DIR, 'sami_shared.env'), override=False)
except OSError:
    pass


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

    engine = os.environ.get('DB_ENGINE', 'sqlite' if IS_FROZEN else 'mysql').lower()
    if engine == 'sqlite':
        # SQLITE_NAME propio: DB_NAME puede venir de variables globales de otros sistemas
        filename = (db_name or os.environ.get('SQLITE_NAME') or 'sami') + '.db'
        path = os.path.join(DATA_DIR, filename)
        if not path.startswith(('\\\\', '//')):
            path = path.replace('\\', '/')
        # UNC: se conserva tal cual (sqlite:///\\mercury\Mtto_Prod\SAMI\sami.db)
        return 'sqlite:///' + path

    user = os.environ.get('DB_USER', 'root')
    password = quote_plus(os.environ.get('DB_PASSWORD', ''))
    host = os.environ.get('DB_HOST', 'localhost')
    port = os.environ.get('DB_PORT', '3306')
    name = db_name or os.environ.get('DB_NAME', 'maintenance_db')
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
class Config:
    SECRET_KEY = os.environ.get('SECRET_KEY') or 'cambia-esta-clave-en-sami.env'
    SQLALCHEMY_TRACK_MODIFICATIONS = False

    DATA_DIR = DATA_DIR
    # Todos los archivos subidos/generados viven aquí (escribible por el usuario)
    UPLOAD_FOLDER = os.environ.get('UPLOAD_FOLDER') or (
        os.path.join(DATA_DIR, 'uploads') if IS_FROZEN
        else os.path.join(BASE_DIR, 'app', 'static', 'uploads')
    )
    LOCAL_DIR = LOCAL_DIR
    LOG_FOLDER = os.path.join(LOCAL_DIR, 'logs')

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
