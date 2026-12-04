"""SAMI · servidor de producción para Windows (empaquetado como SAMI.exe).

Uso:
    SAMI.exe                    inicia el servidor (waitress) — lo usa la tarea programada
    SAMI.exe --open             abre SAMI en su propia ventana (pantalla de arranque mientras inicia); si el
                                servidor no corre, lo inicia en segundo plano. VENTANA_APP=no: navegador
    SAMI.exe --init             prepara la base de datos (sin usuarios: el primero que entra es administrador)
    SAMI.exe --init --ajustes F además aplica los datos de la planta del instalador (archivo clave=valor)
    SAMI.exe --check            valida configuración y conexión a la BD (diagnóstico)
    SAMI.exe --tasas            actualiza las tasas de cambio si ya toca (lo usa el instalador, oculto)
    SAMI.exe --heredar usuario  último recurso: hace administrador a una cuenta de red, sólo si ya no queda
                                ningún administrador disponible
    SAMI.exe --restaurar-acceso olvida la configuración LDAP guardada y vuelve a la de la instalación
    SAMI.exe --env pruebas      cualquiera de los anteriores en otro entorno
                                (produccion | pruebas | capacitacion; cada uno con su carpeta y puerto)
"""
import argparse
import os
import socket
import subprocess
import sys
import time
import webbrowser


def _data_dir():
    """Carpeta local (sami.env y logs). Los datos pueden vivir en otra ruta (SAMI_DATA_DIR).

    Instalación por usuario (sin admin): %LOCALAPPDATA%/SAMI; para todos: %PROGRAMDATA%/SAMI.
    """
    root = os.environ.get('SAMI_LOCAL_DIR')
    if not root:
        user = os.path.join(os.environ.get('LOCALAPPDATA') or os.path.expanduser('~'), 'SAMI')
        machine = os.path.join(os.environ.get('PROGRAMDATA') or os.path.expanduser('~'), 'SAMI')
        if os.path.exists(os.path.join(user, 'sami.env')) or not os.path.exists(os.path.join(machine, 'sami.env')):
            root = user
        else:
            root = machine
    os.makedirs(root, exist_ok=True)
    os.environ.setdefault('SAMI_LOCAL_DIR', root)
    return root


def _is_sami(port):
    """¿El puerto lo ocupa SAMI (cabecera Server: SAMI de waitress) u otra aplicación?"""
    import urllib.request
    try:
        with urllib.request.urlopen(f'http://127.0.0.1:{port}/auth/login', timeout=3) as resp:
            return 'SAMI' in (resp.headers.get('Server') or '')
    except Exception:
        return False


def _redirect_output(data_dir):
    """En el exe sin consola stdout/stderr son None: los mandamos a un log.

    Nunca impide arrancar: si el log lo creó otra cuenta (p. ej. el instalador como administrador en
    C:\\ProgramData\\SAMI) y este usuario no puede escribirlo, se usa un log propio del usuario, luego su
    carpeta local o TEMP y, como último recurso, se descarta la salida.
    """
    if sys.stdout is not None and sys.stderr is not None:
        return
    stream = _open_log(data_dir)
    sys.stdout = sys.stdout or stream
    sys.stderr = sys.stderr or stream


def _open_log(data_dir):
    env = (os.environ.get('SAMI_ENV') or 'produccion').lower()
    base = 'servidor' if env in ('', 'produccion') else f'servidor_{env}'
    user = ''.join(c for c in (os.environ.get('USERNAME') or '') if c.isalnum() or c in '._-') or 'usuario'
    local = os.path.join(os.environ.get('LOCALAPPDATA') or os.path.expanduser('~'), 'SAMI')
    temp = os.environ.get('TEMP') or os.environ.get('TMP') or os.path.expanduser('~')
    candidates = [
        os.path.join(data_dir, 'logs', base + '.log'),
        os.path.join(data_dir, 'logs', f'{base}_{user}.log'),
        os.path.join(local, 'logs', base + '.log'),
        os.path.join(temp, 'SAMI', base + '.log'),
    ]
    for path in candidates:
        try:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            return open(path, 'a', encoding='utf-8', buffering=1)
        except OSError:
            continue
    return open(os.devnull, 'w', encoding='utf-8')


def _port():
    """Puerto del entorno actual (producción = PORT; pruebas = PORT+1; capacitación = PORT+2)."""
    import config
    return config.ENV_PORT


def _env_args():
    env = (os.environ.get('SAMI_ENV') or '').lower()
    return ['--env', env] if env and env != 'produccion' else []


def _is_listening(port, host='127.0.0.1'):
    try:
        with socket.create_connection((host, port), timeout=1.5):
            return True
    except OSError:
        return False


def _load_env(data_dir):
    from dotenv import load_dotenv
    load_dotenv(os.path.join(data_dir, 'sami.env'), override=False)
    os.environ.setdefault('FLASK_ENV', 'production')


def _app():
    from app import create_app
    from config import config
    return create_app(config['production'])


def _require_data():
    """Órdenes que cambian datos: no tienen sentido sin la carpeta de datos."""
    import config
    if not config.DATA_OFFLINE:
        return True
    reasons = '\n'.join(f"- {t['path']}: {t['reason']}" for t in config.DATA_STATE['tried'])
    _alert(f'No hay acceso a la carpeta de datos.\n{reasons}\n\nRevisa la red e intenta de nuevo.')
    return False


def cmd_init(seed_dir=None, settings_file=None):
    if not _require_data():
        return 3
    if seed_dir:
        # Datos reales del sistema anterior: sólo si la carpeta aún no tiene base
        import config as cfg_module
        from app.services.seed_loader import load_seed
        seeded = load_seed(seed_dir, cfg_module.DATA_DIR)
        print('Datos del sistema anterior cargados.' if seeded else 'Ya existía una base: no se cargaron datos iniciales.')
    with _app().app_context():
        from app.services.bootstrap import initialize
        initialize(examples=False)
        print('Base de datos inicializada. La primera persona que entre quedará como administradora.')
        if settings_file:
            from app.services.install_settings import apply
            applied, skipped = apply(settings_file)
            print('Datos de la planta aplicados:', ', '.join(applied) or 'ninguno')
            if skipped:
                print('Se conservaron (ya elegidos o no válidos):', ', '.join(skipped))
            try:
                os.remove(settings_file)   # temporal del instalador
            except OSError:
                pass
    return 0


def cmd_inherit(username):
    if not _require_data():
        return 3
    with _app().app_context():
        from app.services.succession import inherit_by_command
        ok, message = inherit_by_command(username)
    print(message)
    _alert(message)
    return 0 if ok else 2


def cmd_restore_access():
    if not _require_data():
        return 3
    with _app().app_context():
        from app.services.ldap_auth import restore_access
        n = restore_access()
    message = (f'Se olvidaron {n} ajustes LDAP guardados. SAMI vuelve a usar la configuración de la instalación.\n'
               'Cierra y vuelve a abrir SAMI.')
    print(message)
    _alert(message)
    return 0


def cmd_rates():
    """Instalación: actualiza las tasas de cambio en segundo plano (oculto). Sin internet no hace nada."""
    import config
    if config.DATA_OFFLINE:          # sin carpeta de datos: en silencio (no hay ventana a quién avisar)
        return 0
    try:
        app = _app()
        with app.app_context():
            from app.services.rates_updater import update_now
            print(update_now(force=False).get('message', ''))
    except Exception as exc:   # noqa: BLE001 - nunca debe mostrar errores al terminar la instalación
        print(f'Tasas: {exc}')
    return 0


def cmd_mcp():
    """Servidor MCP (Claude Desktop y otros): sólo lectura y sólo si el administrador lo permitió."""
    import contextlib
    if not _require_data():
        return 3
    with contextlib.redirect_stdout(sys.stderr):       # la salida estándar es exclusiva del protocolo
        app = _app()
        with app.app_context():
            from app.core.settings_schema import cfg
            permitted = bool(cfg('ai.mcp_enabled'))
    if not permitted:
        sys.stderr.write('El servidor MCP no está permitido (Configuración › Asistente de IA).\n')
        return 4
    from app.mcp_server import serve
    return serve(app)


def cmd_check():
    if not _require_data():
        return 3
    from app import db
    app = _app()
    with app.app_context():
        db.session.execute(db.text('SELECT 1'))
        from app.models.user import User
        uri = app.config['SQLALCHEMY_DATABASE_URI'].split('@')[-1]
        print(f'OK · BD {uri} · usuarios={User.query.count()} · datos={app.config["DATA_DIR"]}')
    return 0


def _restart():
    """Arranca otra instancia que espera a que ésta suelte el puerto, y se cierra."""
    import threading
    flags = getattr(subprocess, 'DETACHED_PROCESS', 0) | getattr(subprocess, 'CREATE_NO_WINDOW', 0)
    base = [sys.executable] if getattr(sys, 'frozen', False) else [sys.executable, os.path.abspath(__file__)]
    # Sin los valores anteriores: la instancia nueva los lee de sami.env
    env = {k: v for k, v in os.environ.items() if k not in ('HOST', 'NET_SHARE', 'BASE_URL')}

    def go():
        time.sleep(1.5)  # deja salir la respuesta
        subprocess.Popen(base + ['--espera'] + _env_args(), creationflags=flags, close_fds=True, env=env)
        os._exit(0)
    threading.Thread(target=go, daemon=True).start()


def _serve_https(app, body_limit):
    """Servidor cifrado para la red (celulares y otras PCs). El de esta PC sigue en 127.0.0.1."""
    from cheroot import wsgi
    from cheroot.ssl.builtin import BuiltinSSLAdapter
    from app.services import netinfo
    import ssl
    import threading
    cert, key = netinfo.certificate()
    adapter = BuiltinSSLAdapter(cert, key)
    adapter.context.minimum_version = ssl.TLSVersion.TLSv1_2
    server = wsgi.Server(('0.0.0.0', netinfo.https_port()), app, numthreads=int(os.environ.get('WAITRESS_THREADS', '8')),
                         server_name='SAMI', timeout=60)
    server.max_request_body_size = body_limit
    server.ssl_adapter = adapter
    server.prepare()  # falla aquí (y se registra) si el puerto está ocupado
    threading.Thread(target=server.serve, daemon=True, name='https').start()
    print(f'SAMI en la red: https://{netinfo.hostname()}:{netinfo.https_port()}')
    return server          # quien lo arranca puede detenerlo (sus hilos de trabajo no son «daemon»)


def cmd_serve(wait=False):
    port = _port()
    for _ in range(40 if wait else 0):
        if not _is_listening(port):
            break
        time.sleep(0.5)
    if _is_listening(port):
        print(f'SAMI ya está en ejecución en el puerto {port}.')
        return 0
    from waitress import serve
    app = _app()
    app.config['SAMI_RESTART'] = _restart
    from app.core import offline
    offline.start(app)
    offline.watch(app)
    # Por omisión 127.0.0.1 (sólo esta PC, no requiere regla de firewall)
    host = os.environ.get('HOST', '127.0.0.1')
    threads = int(os.environ.get('WAITRESS_THREADS', '8'))
    body_limit = int(os.environ.get('MAX_UPLOAD_MB', '32')) * 1024 * 1024 + 1024
    from app.services import netinfo
    if netinfo.mode() == 'red':
        host = '127.0.0.1'
        try:
            _serve_https(app, body_limit)
        except Exception as exc:
            app.logger.exception('No se pudo compartir en la red')
            print(f'No se pudo compartir en la red: {exc}. SAMI sigue funcionando en esta PC.')
    print(f'SAMI escuchando en http://{host}:{port} (hilos={threads})')
    serve(app, host=host, port=port, threads=threads, ident='SAMI', channel_timeout=120, max_request_body_size=body_limit)
    return 0


def _alert(message):
    try:
        import ctypes
        ctypes.windll.user32.MessageBoxW(0, message, 'SAMI', 0x30)
    except Exception:
        print(message)


def cmd_open():
    port = _port()
    url = f'http://localhost:{port}'
    if _is_listening(port) and not _is_sami(port):
        _alert(f'El puerto {port} lo está usando otra aplicación.\n'
               f'Cambia PORT en {os.path.join(os.environ.get("SAMI_LOCAL_DIR", ""), "sami.env")} y vuelve a abrir SAMI.')
        return 1
    ready = _is_listening(port)
    # Ventana propia al instante (con la pantalla de arranque si el servidor aún no responde)
    from sami_launcher import open_window
    log = os.path.join(os.environ.get('SAMI_LOCAL_DIR', ''), 'logs', 'servidor.log')
    opened = open_window(url, ready, log)
    if not ready:
        # Producción: intentar la tarea programada; si no, iniciar el servidor como proceso propio
        if not _env_args():
            subprocess.run(['schtasks', '/Run', '/TN', 'SAMI Servidor'], capture_output=True,
                           creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
            for _ in range(10):
                if _is_listening(port):
                    break
                time.sleep(1)
        if not _is_listening(port):
            flags = getattr(subprocess, 'DETACHED_PROCESS', 0) | getattr(subprocess, 'CREATE_NO_WINDOW', 0)
            base = [sys.executable] if getattr(sys, 'frozen', False) else [sys.executable, os.path.abspath(__file__)]
            subprocess.Popen(base + _env_args(), creationflags=flags, close_fds=True)
            for _ in range(60):
                if _is_listening(port):
                    break
                time.sleep(1)
    if not opened:
        webbrowser.open(url)
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(prog='SAMI')
    parser.add_argument('--open', action='store_true')
    parser.add_argument('--init', nargs='?', const='', metavar='ARCHIVO')
    parser.add_argument('--heredar', metavar='USUARIO', help='último recurso si no queda administrador disponible')
    parser.add_argument('--restaurar-acceso', action='store_true', help='vuelve a la configuración LDAP de la instalación')
    parser.add_argument('--puertos', action='store_true', help=argparse.SUPPRESS)
    parser.add_argument('--espera', action='store_true', help=argparse.SUPPRESS)
    parser.add_argument('--check', action='store_true')
    parser.add_argument('--tasas', action='store_true', help=argparse.SUPPRESS)
    parser.add_argument('--mcp', action='store_true', help='servidor MCP de sólo lectura (Claude Desktop)')
    parser.add_argument('--env', metavar='ENTORNO', help='produccion | pruebas | capacitacion')
    parser.add_argument('--seed', metavar='CARPETA', help='datos iniciales (sólo instalación nueva)')
    parser.add_argument('--ajustes', metavar='ARCHIVO', help='datos de la planta (clave=valor) que dejó el instalador')
    args = parser.parse_args(argv)
    if args.env:
        os.environ['SAMI_ENV'] = args.env  # antes de importar config
    data_dir = _data_dir()
    _redirect_output(data_dir)
    _load_env(data_dir)
    if args.puertos:
        import config  # noqa: F401  (carga sami.env)
        from app.services.netinfo import choose_ports
        print('Puertos:', *choose_ports())
        return 0
    if args.init is not None:
        return cmd_init(args.seed, args.ajustes)
    if args.heredar:
        return cmd_inherit(args.heredar)
    if args.restaurar_acceso:
        return cmd_restore_access()
    if args.check:
        return cmd_check()
    if args.tasas:
        return cmd_rates()
    if args.mcp:
        return cmd_mcp()
    if args.open:
        return cmd_open()
    return cmd_serve(args.espera)


if __name__ == '__main__':
    sys.exit(main())
