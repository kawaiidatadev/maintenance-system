from flask import Blueprint

# Sin url_prefix: la etiqueta usa la ruta corta /q/<token>
qr_bp = Blueprint('qr', __name__)

from app.blueprints.qr import routes  # noqa: E402,F401
