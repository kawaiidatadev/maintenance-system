"""Ventanas emergentes (estilo SAP): las pantallas de detalle, alta y edición se abren encima de la sección
actual en lugar de cambiar de página.

Del lado del servidor sólo hace falta saber si la página se está dibujando DENTRO de una ventana para omitir
el encabezado, el menú lateral y los avisos generales (los ve la página de atrás). Se detecta con la cabecera
estándar ``Sec-Fetch-Dest: iframe`` que envían Edge y Chrome (también tras guardar un formulario dentro de la
ventana) o con ``?_ventana=1`` para navegadores que no la envían. Todo lo demás vive en static/js/windows.js.
"""
from flask import request


def in_window():
    try:
        return request.headers.get('Sec-Fetch-Dest') == 'iframe' or request.args.get('_ventana') == '1'
    except RuntimeError:
        return False


def install(app):
    @app.context_processor
    def _sami_window_context():
        return {'sami_window': in_window()}
