"""SAMI en su propia ventana (v2.22).

Abre SAMI con Edge o Chrome en «modo aplicación»: una ventana sin barra de direcciones, pestañas ni menús, con su
propio perfil (no se mezcla con el navegador de la persona). Mientras el servidor termina de iniciar se muestra la
pantalla de arranque (app/static/splash/index.html), que cambia sola a SAMI en cuanto responde.

Se importa antes que Flask: sólo usa la biblioteca estándar para que la ventana aparezca al instante.
Se apaga por PC con ``VENTANA_APP=no`` en sami.env (entonces se usa el navegador predeterminado, como antes).
v2.23: la ventana abre maximizada; ``VENTANA_APP=completa`` la abre en pantalla completa, sin bordes ni barra de
título (F11 la alterna). Cada vez que se abre SAMI (o se pulsa «Nueva ventana») aparece otra ventana independiente.
"""
import os
import subprocess
import sys
from pathlib import Path
from urllib.parse import urlencode

APP_PATHS = r'SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths'


def enabled():
    return (os.environ.get('VENTANA_APP') or 'si').strip().lower() not in ('no', '0', 'false', 'off', 'navegador')


def fullscreen():
    """Pantalla completa sin bordes desde el inicio (VENTANA_APP=completa)."""
    return (os.environ.get('VENTANA_APP') or '').strip().lower() in ('completa', 'pantalla_completa', 'sin_bordes', 'kiosko')


def _base_dir():
    return getattr(sys, '_MEIPASS', os.path.dirname(os.path.abspath(__file__)))


def splash_path():
    path = os.path.join(_base_dir(), 'app', 'static', 'splash', 'index.html')
    return path if os.path.exists(path) else None


def _registry_path(exe):
    try:
        import winreg
    except ImportError:          # fuera de Windows
        return None
    for root in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        try:
            with winreg.OpenKey(root, APP_PATHS + '\\' + exe) as key:
                value = winreg.QueryValue(key, None)
                if value and os.path.exists(value.strip('"')):
                    return value.strip('"')
        except OSError:
            continue
    return None


def find_browser():
    """Ruta de Edge (viene con Windows) o de Chrome; None si no hay ninguno. SAMI_NAVEGADOR la fuerza."""
    forced = os.environ.get('SAMI_NAVEGADOR')
    if forced and os.path.exists(forced):
        return forced
    for exe, rel in (('msedge.exe', r'Microsoft\Edge\Application\msedge.exe'),
                     ('chrome.exe', r'Google\Chrome\Application\chrome.exe')):
        found = _registry_path(exe)
        if found:
            return found
        for base in (os.environ.get('ProgramFiles(x86)'), os.environ.get('ProgramFiles'), os.environ.get('LOCALAPPDATA')):
            if base and os.path.exists(os.path.join(base, rel)):
                return os.path.join(base, rel)
    return None


def profile_dir():
    """Perfil propio de la ventana, por usuario de Windows (dos personas en la misma PC no chocan)."""
    base = os.environ.get('LOCALAPPDATA') or os.path.expanduser('~')
    return os.path.join(base, 'SAMI', 'ventana')


def window_args(browser, target, profile, full=None):
    """Ventana de aplicación maximizada desde el inicio (o en pantalla completa, sin bordes)."""
    full = fullscreen() if full is None else full
    return [browser, f'--app={target}', f'--user-data-dir={profile}', '--no-first-run', '--no-default-browser-check',
            '--disable-sync', '--start-fullscreen' if full else '--start-maximized']


def splash_url(url, log=''):
    path = splash_path()
    if not path:
        return None
    query = {'next': url}
    if log:
        query['log'] = log
    return Path(path).as_uri() + '?' + urlencode(query)


def open_window(url, ready, log=''):
    """Abre la ventana de SAMI. Si el servidor aún no responde, primero la pantalla de arranque.
    Devuelve True si se abrió la ventana propia; False para que quien llama use el navegador predeterminado."""
    if not enabled():
        return False
    browser = find_browser()
    if not browser:
        return False
    target = url if ready else splash_url(url, log)
    if not target:
        return False
    profile = profile_dir()
    try:
        os.makedirs(profile, exist_ok=True)
        flags = getattr(subprocess, 'DETACHED_PROCESS', 0) | getattr(subprocess, 'CREATE_NEW_PROCESS_GROUP', 0)
        subprocess.Popen(window_args(browser, target, profile), close_fds=True, creationflags=flags,
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return True
    except OSError:
        return False
