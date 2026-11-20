from flask import Blueprint

consumables_bp = Blueprint('consumables', __name__, url_prefix='/consumables')

from app.blueprints.consumables import routes  # noqa: E402,F401
