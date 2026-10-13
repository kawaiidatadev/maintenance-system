import os
from app import create_app
from config import config

# ============================================================
# DEPURACIÓN - VER VARIABLES DE ENTORNO
# ============================================================
print("=== VARIABLES DE ENTORNO ===")
print(f"FLASK_ENV: {os.environ.get('FLASK_ENV')}")
print(f"DB_HOST: {os.environ.get('DB_HOST')}")
print(f"DB_PORT: {os.environ.get('DB_PORT')}")
print(f"DB_USER: {os.environ.get('DB_USER')}")
print(f"DB_PASSWORD: {os.environ.get('DB_PASSWORD')}")
print(f"DB_NAME: {os.environ.get('DB_NAME')}")
print("============================")

# Seleccionar entorno (cambia 'development' por 'testing' para pruebas)
env = os.environ.get('FLASK_ENV', 'development')
app_config = config.get(env, config['default'])

app = create_app(app_config)

if __name__ == '__main__':
    app.run(host='0.0.0.0', debug=True, port=5000)