from flask import Blueprint

line_stops_bp = Blueprint('line_stops', __name__, url_prefix='/line-stops')

from . import routes