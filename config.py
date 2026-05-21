import os
from dotenv import load_dotenv

load_dotenv()


class Config:
    SECRET_KEY = os.environ.get('SECRET_KEY') or 'clave-segura'
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    UPLOAD_FOLDER = os.path.join(os.path.dirname(__file__), 'app', 'static', 'uploads')
    MAX_CONTENT_LENGTH = 16 * 1024 * 1024

    DB_HOST = os.environ.get('DB_HOST', 'localhost')
    DB_USER = os.environ.get('DB_USER', 'root')
    DB_PASSWORD = os.environ.get('DB_PASSWORD', '')
    DB_NAME = os.environ.get('DB_NAME', 'maintenance_db')

    SQLALCHEMY_DATABASE_URI = f'mysql+pymysql://{DB_USER}:{DB_PASSWORD}@{DB_HOST}/{DB_NAME}'


class DevelopmentConfig(Config):
    """Configuración para desarrollo (base original)"""
    # Usa el DB_NAME del .env (por defecto maintenance_db)
    pass


class TestingConfig(Config):
    """Configuración para pruebas (base de pruebas)"""
    # 🔥 FORZAR el nombre de la base de pruebas
    DB_NAME = 'maintenance_db_test'
    # Reconstruir la URI con el nuevo DB_NAME
    SQLALCHEMY_DATABASE_URI = f'mysql+pymysql://{Config.DB_USER}:{Config.DB_PASSWORD}@{Config.DB_HOST}/{DB_NAME}'


class ProductionConfig(Config):
    """Configuración para producción"""
    DB_NAME = os.environ.get('DB_NAME', 'maintenance_db')


# Mapeo de entornos
config = {
    'development': DevelopmentConfig,
    'testing': TestingConfig,
    'production': ProductionConfig,
    'default': DevelopmentConfig
}