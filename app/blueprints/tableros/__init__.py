"""Tableros por nivel (dirección, supervisión, técnico) y catálogo de indicadores con fórmula."""
from flask import Blueprint

tableros_bp = Blueprint('tableros', __name__, url_prefix='/tableros')

from app.blueprints.tableros import routes  # noqa: E402,F401
