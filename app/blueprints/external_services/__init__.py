from flask import Blueprint

external_services_bp = Blueprint('external_services', __name__, url_prefix='/external-services')

from . import routes
