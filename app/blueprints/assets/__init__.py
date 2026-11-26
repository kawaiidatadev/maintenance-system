"""Activos: jerarquía de planta, ubicaciones técnicas, componentes, garantías e historial de cambios."""
from flask import Blueprint

assets_bp = Blueprint('assets', __name__, url_prefix='/activos')

from app.blueprints.assets import models  # noqa: E402,F401  (tablas para create_all)
from app.blueprints.assets import routes  # noqa: E402,F401
