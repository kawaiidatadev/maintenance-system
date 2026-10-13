from flask import Blueprint

ram_dashboard_bp = Blueprint('ram_dashboard', __name__, url_prefix='/ram-dashboard')


from . import routes