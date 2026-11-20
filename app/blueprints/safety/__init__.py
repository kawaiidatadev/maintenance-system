from flask import Blueprint

safety_bp = Blueprint('safety', __name__, url_prefix='/safety')

from app.blueprints.safety import routes  # noqa: E402,F401
