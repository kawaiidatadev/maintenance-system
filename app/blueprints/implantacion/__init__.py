"""Ruta de implantación: lleva de la mano desde cero hasta la mejora continua."""
from flask import Blueprint, request

implantacion_bp = Blueprint('implantacion', __name__, url_prefix='/implantacion')

from app.blueprints.implantacion import models  # noqa: E402,F401
from app.blueprints.implantacion import routes  # noqa: E402,F401


@implantacion_bp.app_context_processor
def _inject_guide():
    """guide: avance y paso siguiente; guide_step: paso que corresponde a esta pantalla."""
    from flask_login import current_user
    try:
        if not getattr(current_user, 'is_authenticated', False) or not current_user.can('implantacion', 'editar'):
            return {'guide': None, 'guide_step': None}
        from app.blueprints.implantacion import services
        return {'guide': services.overview(), 'guide_step': services.banner(request.endpoint)}
    except Exception:
        return {'guide': None, 'guide_step': None}


@implantacion_bp.after_app_request
def _refresh(response):
    if request.method not in ('GET', 'HEAD', 'OPTIONS'):
        from app.blueprints.implantacion import services
        services.invalidate()
    return response
