from flask import Blueprint

environments_bp = Blueprint('environments', __name__, url_prefix='/environments')

from app.blueprints.environments import routes  # noqa: E402,F401
