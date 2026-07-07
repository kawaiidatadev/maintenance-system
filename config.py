import os
from dotenv import load_dotenv

# ============================================================
# CARGA DE VARIABLES DE ENTORNO
# ============================================================
# 1. Primero cargar .env.local (para desarrollo local), si existe
load_dotenv('.env.local')

# 2. Luego cargar .env (para producción/Docker), sin sobrescribir variables ya definidas
load_dotenv('.env', override=False)

# ============================================================
# CONFIGURACIÓN
# ============================================================
class Config:
    SECRET_KEY = os.environ.get('SECRET_KEY') or 'clave-segura'
    SQLALCHEMY_TRACK_MODIFICATIONS = False

    # ============================================================
    # CONFIGURACIÓN DE POOL DE CONEXIONES (SOLUCIONA ERROR 2013)
    # ============================================================
    SQLALCHEMY_ENGINE_OPTIONS = {
        'pool_pre_ping': True,    # Verifica la conexión antes de usarla
        'pool_recycle': 3600,     # Recicla conexiones cada hora
        'pool_size': 10,
        'max_overflow': 20
    }

    UPLOAD_FOLDER = os.path.join(
        os.path.dirname(__file__),
        'app',
        'static',
        'uploads'
    )

    MAX_CONTENT_LENGTH = 16 * 1024 * 1024

    DB_HOST = os.environ.get('DB_HOST', 'localhost')
    DB_PORT = os.environ.get('DB_PORT', '3306')
    DB_USER = os.environ.get('DB_USER', 'root')
    DB_PASSWORD = os.environ.get('DB_PASSWORD', '')
    DB_NAME = os.environ.get('DB_NAME', 'maintenance_db')

    SQLALCHEMY_DATABASE_URI = (
        f'mysql+pymysql://{DB_USER}:{DB_PASSWORD}@{DB_HOST}:{DB_PORT}/{DB_NAME}'
    )

    # ============================================
    # IMPORTANTE PARA APSCHEDULER + url_for
    # ============================================
    SERVER_NAME = '127.0.0.1:5000'
    PREFERRED_URL_SCHEME = 'http'

    # ============================================
    # URL BASE PARA NOTIFICACIONES (enlaces externos)
    # ============================================
    # Reemplaza 10.2.0.112 con la IP real de tu computadora en la red local
    BASE_URL = os.environ.get('BASE_URL', 'http://10.2.0.112:5000')
    # MercadoPago
    MERCADOPAGO_PAYMENT_LINK = os.environ.get('MERCADOPAGO_PAYMENT_LINK', 'https://mpago.li/12sPvqp')
    LICENSE_PRICE = 15000  # Precio en MXN


class DevelopmentConfig(Config):
    """Configuración para desarrollo"""
    pass


class TestingConfig(Config):
    """Configuración para pruebas"""

    DB_NAME = 'maintenance_db_test'

    SQLALCHEMY_DATABASE_URI = (
        f'mysql+pymysql://'
        f'{Config.DB_USER}:{Config.DB_PASSWORD}@'
        f'{Config.DB_HOST}:{Config.DB_PORT}/{DB_NAME}'
    )


class ProductionConfig(Config):
    """Configuración para producción"""

    DB_NAME = os.environ.get('DB_NAME', 'maintenance_db')

    SQLALCHEMY_DATABASE_URI = (
        f'mysql+pymysql://'
        f'{Config.DB_USER}:{Config.DB_PASSWORD}@'
        f'{Config.DB_HOST}:{Config.DB_PORT}/{DB_NAME}'
    )

    # En producción cámbialo por tu dominio real
    SERVER_NAME = 'tudominio.com'
    PREFERRED_URL_SCHEME = 'https'
    BASE_URL = os.environ.get('BASE_URL', 'https://tudominio.com')


config = {
    'development': DevelopmentConfig,
    'testing': TestingConfig,
    'production': ProductionConfig,
    'default': DevelopmentConfig
}