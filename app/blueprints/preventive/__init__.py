from flask import Blueprint

preventive_bp = Blueprint('preventive', __name__, url_prefix='/preventive')

# Importar módulos existentes
from app.blueprints.preventive import core
from app.blueprints.preventive import group_management
from app.blueprints.preventive import catalog
from . import responsibles

# Importar las nuevas rutas de schedule (para edición de fechas y histórico)
from app.blueprints.preventive import schedule_routes
from app.blueprints.preventive import reschedule  # noqa: E402,F401
from app.blueprints.preventive import calendar_routes  # noqa: E402,F401
from app.blueprints.preventive import plan_versions  # noqa: E402,F401
