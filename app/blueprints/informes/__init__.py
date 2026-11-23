from flask import Blueprint

informes_bp = Blueprint('informes', __name__, url_prefix='/informes')

from app.blueprints.informes import routes  # noqa: E402,F401
