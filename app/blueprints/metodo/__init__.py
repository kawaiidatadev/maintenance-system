"""Gestión integral del mantenimiento: diagramas de decisión aplicados a los procesos de SAMI."""
from flask import Blueprint

metodo_bp = Blueprint('metodo', __name__, url_prefix='/metodo')

from app.blueprints.metodo import models  # noqa: E402,F401  (tablas para create_all)
from app.blueprints.metodo import routes  # noqa: E402,F401


@metodo_bp.app_context_processor
def _inject_panel():
    def metodo_panel(kind, obj):
        try:
            from flask_login import current_user
            from app.blueprints.metodo.services import panel
            if not getattr(current_user, 'is_authenticated', False) or not current_user.can('metodo', 'ver'):
                return None
            return panel(kind, obj)
        except Exception:
            return None
    return {'metodo_panel': metodo_panel}
