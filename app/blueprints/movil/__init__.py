"""App del técnico para celular (v2.23).

* Se instala desde el navegador del celular (aplicación web instalable: ícono propio, pantalla completa y trabajo
  sin red). No requiere tienda de aplicaciones.
* Se vincula con un QR que genera un supervisor o administrador en SAMI. Cada QR sirve UNA sola vez y caduca en
  pocos minutos; al leerlo, el celular queda ligado al técnico (se puede revocar en cualquier momento).
* Sin red el técnico consulta sus órdenes y preventivos, inicia y termina órdenes, ejecuta preventivos con sus
  mediciones y fotos y reporta avisos. Todo se guarda en el celular y se envía solo en cuanto vuelve a estar en
  la misma red que SAMI. Cada operación lleva un identificador único: reenviarla nunca duplica nada.
"""
from flask import Blueprint

movil_bp = Blueprint('movil', __name__, url_prefix='/movil')

from app.blueprints.movil import models  # noqa: E402,F401  (tablas para create_all)
from app.blueprints.movil import routes  # noqa: E402,F401
