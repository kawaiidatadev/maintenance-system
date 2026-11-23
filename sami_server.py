"""SAMI · servidor de producción para Windows (empaquetado como SAMI.exe).

Uso:
    SAMI.exe                    inicia el servidor (waitress) — lo usa la tarea programada
    SAMI.exe --open             abre el navegador; si el servidor no corre, lo inicia en segundo plano
    SAMI.exe --init ARCHIVO     inicializa la BD usando un archivo temporal con ADMIN_USER/ADMIN_PASS/ADMIN_EMAIL
                                (el instalador lo crea y este proceso lo borra)
    SAMI.exe --check            valida configuración y conexión a la BD (diagnóstico)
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
    """En el exe sin consola stdout/stderr son None: los mandamos a un log."""
    if sys.stdout is None or sys.stderr is None:
        log_dir = os.path.join(data_dir, 'logs')
        os.makedirs(log_dir, exist_ok=True)
        stream = open(os.path.join(log_dir, 'servidor.log'), 'a', encoding='utf-8', buffering=1)
        sys.stdout = sys.stdout or stream
        sys.stderr = sys.stderr or stream


def _port():
    try:
        return int(os.environ.get('PORT', '5000'))
    except ValueError:
        return 5000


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


def cmd_init(path):
    from dotenv import dotenv_values
    values = dotenv_values(path) if path and os.path.exists(path) else {}
    try:
        from app import create_app
        from config import config
        app = create_app(config['production'])
        with app.app_context():
            from app.services.bootstrap import initialize
            admin = initialize(values.get('ADMIN_USER') or 'admin', values.get('ADMIN_PASS'),
                               values.get('ADMIN_EMAIL') or None)
            print('Base de datos inicializada.' + (f" Administrador '{admin.username}' creado." if admin else
                                                  ' (ya existían usuarios: no se creó administrador)'))
    finally:
        if path and os.path.exists(path):
            try:
                os.remove(path)
            except OSError:
                pass
    return 0


def cmd_check():
    from app import create_app, db
    from config import config
    app = create_app(config['production'])
    with app.app_context():
        db.session.execute(db.text('SELECT 1'))
        from app.models.user import User
        uri = app.config['SQLALCHEMY_DATABASE_URI'].split('@')[-1]
        print(f'OK · BD {uri} · usuarios={User.query.count()} · datos={app.config["DATA_DIR"]}')
    return 0


def cmd_serve():
    port = _port()
    if _is_listening(port):
        print(f'SAMI ya está en ejecución en el puerto {port}.')
        return 0
    from waitress import serve
    from app import create_app
    from config import config
    app = create_app(config['production'])
    # Modo "equipo de producción": 127.0.0.1 (sólo esta PC, no requiere regla de firewall)
    host = os.environ.get('HOST', '127.0.0.1')
    threads = int(os.environ.get('WAITRESS_THREADS', '8'))
    print(f'SAMI escuchando en http://{host}:{port} (hilos={threads})')
    serve(app, host=host, port=port, threads=threads, ident='SAMI', channel_timeout=120,
          max_request_body_size=int(os.environ.get('MAX_UPLOAD_MB', '32')) * 1024 * 1024 + 1024)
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
    if not _is_listening(port):
        # Intentar la tarea programada; si no, iniciar el servidor como proceso propio
        subprocess.run(['schtasks', '/Run', '/TN', 'SAMI Servidor'], capture_output=True,
                       creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        for _ in range(10):
            if _is_listening(port):
                break
            time.sleep(1)
        if not _is_listening(port):
            flags = getattr(subprocess, 'DETACHED_PROCESS', 0) | getattr(subprocess, 'CREATE_NO_WINDOW', 0)
            subprocess.Popen([sys.executable] if getattr(sys, 'frozen', False) else [sys.executable, __file__],
                             creationflags=flags, close_fds=True)
            for _ in range(60):
                if _is_listening(port):
                    break
                time.sleep(1)
    webbrowser.open(url)
    return 0


def main(argv=None):
    data_dir = _data_dir()
    _redirect_output(data_dir)
    _load_env(data_dir)
    parser = argparse.ArgumentParser(prog='SAMI')
    parser.add_argument('--open', action='store_true')
    parser.add_argument('--init', metavar='ARCHIVO')
    parser.add_argument('--check', action='store_true')
    args = parser.parse_args(argv)
    if args.init is not None:
        return cmd_init(args.init)
    if args.check:
        return cmd_check()
    if args.open:
        return cmd_open()
    return cmd_serve()


if __name__ == '__main__':
    sys.exit(main())
