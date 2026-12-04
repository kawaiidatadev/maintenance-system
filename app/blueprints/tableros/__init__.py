"""Tableros por nivel (dirección, supervisión, técnico) y catálogo de indicadores con fórmula."""
from flask import Blueprint

tableros_bp = Blueprint('tableros', __name__, url_prefix='/tableros')

from app.blueprints.tableros import routes  # noqa: E402,F401


@tableros_bp.app_context_processor
def _unassigned_ctx():
    def unassigned_summary():
        from flask_login import current_user
        from app.core.settings_schema import cfg
        try:
            if not current_user.is_authenticated or not cfg('alerts.unassigned_header'):
                return (0, [])
            from app.services.unassigned import summary_for
            return summary_for(current_user)
        except Exception:   # noqa: BLE001
            return (0, [])
    return {'unassigned_summary': unassigned_summary}
