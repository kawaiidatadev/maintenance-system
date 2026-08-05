from flask import Blueprint
import os

# Obtener la ruta absoluta del directorio actual
template_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'templates')

bp = Blueprint('roadmap', __name__,
               url_prefix='/roadmap',
               template_folder=template_dir)

from app.roadmap import routes