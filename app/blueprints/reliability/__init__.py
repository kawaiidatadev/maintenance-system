"""Ingeniería de confiabilidad: análisis RCM / FMEA por equipo y componente."""
from flask import Blueprint

reliability_bp = Blueprint('reliability', __name__, url_prefix='/confiabilidad')

from app.blueprints.reliability import models  # noqa: E402,F401
from app.blueprints.reliability import routes  # noqa: E402,F401
