import os
from app import create_app
from config import config

# Seleccionar entorno (cambia 'development' por 'testing' para pruebas)
env = os.environ.get('FLASK_ENV', 'development')
app_config = config.get(env, config['default'])

app = create_app(app_config)

if __name__ == '__main__':
    app.run(host='0.0.0.0', debug=True, port=5000)