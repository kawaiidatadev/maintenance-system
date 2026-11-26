"""Carga masiva desde Excel (plantillas, vista previa con errores y aplicación con respaldo)."""
from flask import Blueprint

carga_bp = Blueprint('carga', __name__, url_prefix='/carga')

from app.blueprints.carga import catalogs, routes  # noqa: E402,F401
