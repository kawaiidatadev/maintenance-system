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


def new_window_target(path):
    """Dirección para abrir otra ventana en esta PC: siempre http://localhost:PUERTO + la ruta pedida."""
    from app.services import netinfo
    path = path if (path or '').startswith('/') and not path.startswith('//') else '/'
    return f'http://localhost:{netinfo.port()}{path}'


def install(app):
    from flask import jsonify
    from flask_login import login_required

    @app.context_processor
    def _sami_window_context():
        return {'sami_window': in_window()}

    @app.route('/ventana/nueva', methods=['POST'], endpoint='new_app_window')
    @login_required
    def new_app_window():
        """Botón «Nueva ventana» (v2.23): en la PC donde corre SAMI abre otra ventana de aplicación (misma sesión);
        en otro equipo responde opened=false y el navegador abre una ventana emergente."""
        from app.services import netinfo
        path = request.form.get('path') or '/'
        if not netinfo.is_host_request(request.remote_addr):
            return jsonify(opened=False)
        try:
            from sami_launcher import open_window
            opened = open_window(new_window_target(path), True)
        except Exception:   # noqa: BLE001 - sin lanzador: el navegador abre la ventana
            opened = False
        return jsonify(opened=bool(opened))
