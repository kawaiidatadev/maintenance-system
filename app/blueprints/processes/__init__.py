from flask import Blueprint

processes_bp = Blueprint('processes', __name__, url_prefix='/processes')

from app.blueprints.processes import routes  # noqa: E402,F401
