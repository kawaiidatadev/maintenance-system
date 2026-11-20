from flask import Blueprint

tools_bp = Blueprint('tools', __name__, url_prefix='/tools')

from app.blueprints.tools import routes  # noqa: E402,F401
