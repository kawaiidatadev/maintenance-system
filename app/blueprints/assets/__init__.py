"""Activos: jerarquía de planta, ubicaciones técnicas, componentes, garantías e historial de cambios."""
from flask import Blueprint

assets_bp = Blueprint('assets', __name__, url_prefix='/activos')

from app.blueprints.assets import models  # noqa: E402,F401  (tablas para create_all)
from app.blueprints.assets import routes  # noqa: E402,F401


@assets_bp.app_context_processor
def _asset_helpers():
    def strategy_names(value):
        from app.blueprints.assets.models import STRATEGY_LABELS
        return ', '.join(STRATEGY_LABELS.get(s, s).split(' (')[0] for s in (value or '').split(',') if s)
    return {'strategy_names': strategy_names}
