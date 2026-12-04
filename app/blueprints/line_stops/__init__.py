from flask import Blueprint

line_stops_bp = Blueprint('line_stops', __name__, url_prefix='/line-stops')

from . import catalog  # noqa: E402,F401  (causas y puestos configurables, v2.21)
from . import membership  # noqa: E402,F401  (tabla line_stop_members)
from . import config_routes  # noqa: E402,F401
from . import routes  # noqa: E402,F401
from . import members_routes  # noqa: E402,F401


@line_stops_bp.app_context_processor
def _line_stops_context():
    from .catalog import function_names
    from .membership import ls_role
    return {'ls_role': ls_role, 'ls_role_labels': function_names()}
