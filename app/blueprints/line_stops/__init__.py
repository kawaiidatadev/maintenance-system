from flask import Blueprint

line_stops_bp = Blueprint('line_stops', __name__, url_prefix='/line-stops')

from . import membership  # noqa: E402,F401  (tabla line_stop_members)
from . import routes  # noqa: E402,F401
from . import members_routes  # noqa: E402,F401


@line_stops_bp.app_context_processor
def _line_stops_context():
    from .membership import MODULE_ROLES, ls_role
    return {'ls_role': ls_role, 'ls_role_labels': {k: v[0] for k, v in MODULE_ROLES.items()}}
