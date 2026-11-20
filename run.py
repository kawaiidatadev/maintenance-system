"""Punto de entrada para desarrollo: `python run.py`.

Para producción en Windows se usa `sami_server.py` (waitress), empaquetado por el instalador.
"""
import os

from app import create_app
from config import config

env = os.environ.get('FLASK_ENV', 'development')
app = create_app(config.get(env, config['default']))

if __name__ == '__main__':
    print(f"SAMI · entorno={env} · BD={app.config['SQLALCHEMY_DATABASE_URI'].split('@')[-1]}")
    app.run(host='0.0.0.0', debug=env == 'development', port=int(os.environ.get('PORT', 5000)))
