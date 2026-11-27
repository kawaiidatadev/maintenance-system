"""Candados contra fallas que ya ocurrieron (cada una tiene además su prueba en el módulo correspondiente):

* Instalación «para todos»: el usuario normal no podía escribir el log -> test_v29.test_server_log_never_blocks_startup
* Pruebas/Capacitación: cortaba a los 60 s y Detener fallaba en español -> test_sample_data
* Base nueva de entorno sin monedas (FOREIGN KEY al generar ejemplos) -> test_sample_data.test_fresh_environment_*
* Guardar notificaciones borraba zona horaria/formatos; Brevo duplicado en el título -> test_rates
* Node fallaba al revisar JS en carpeta de red -> test_captura.test_browser_scripts_are_valid_javascript
* Scripts de prueba escribían tablas en el MySQL de otro sistema (DB_NAME global) -> test_v213.test_dev_never_uses_other_systems_mysql
* La corrida de pruebas quedaba colgada al terminar: el servidor HTTPS de test_v29 no se detenía -> test_v29 (server.stop)
* Datos de una empresa (IDEAR, BEA, servidor de red) dentro del producto -> test_producto
* El autoguardado del modo sencillo no corría: form.id lo tapaba el campo oculto name="id" -> aquí abajo
Aquí: reglas generales que evitan que vuelvan por otro lado.
"""
import os
import re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TEMPLATES = os.path.join(ROOT, 'app', 'templates')


def _templates():
    for base, _, files in os.walk(TEMPLATES):
        for name in files:
            if name.endswith('.html'):
                path = os.path.join(base, name)
                yield os.path.relpath(path, TEMPLATES), open(path, encoding='utf-8').read()


def test_page_titles_are_plain_text():
    """Un reemplazo de texto metió todo un bloque HTML dentro de <title>: el título debe ser texto corto."""
    bad = []
    for rel, text in _templates():
        if text.count('{% block title %}') > 1:
            bad.append(f'{rel}: más de un bloque title')
        for m in re.finditer(r'{% block title %}(.*?){% endblock %}', text, re.S):
            body = m.group(1)
            if '<' in body or '\n' in body.strip() or len(body) > 160:
                bad.append(f'{rel}: título con HTML o demasiado largo')
    assert not bad, bad


def test_blocks_are_balanced():
    bad = []
    for rel, text in _templates():
        opened = len(re.findall(r'{%-?\s*block\s', text))
        closed = len(re.findall(r'{%-?\s*endblock', text))
        if opened != closed:
            bad.append(f'{rel}: {opened} block / {closed} endblock')
    assert not bad, bad


def test_single_test_run_lock():
    """Dos suites a la vez daban cientos de errores falsos: conftest pone un candado por PC."""
    import conftest
    assert conftest._pid_alive(os.getpid()) is True
    assert conftest._pid_alive(0) is False
    assert os.path.basename(conftest._LOCK) == 'sami_pytest.lock'


def test_build_script_guards():
    """El instalador: una compilación a la vez, sin pruebas en paralelo, temporales locales y sin pisar uno publicado."""
    script = open(os.path.join(ROOT, 'build_installer.ps1'), encoding='utf-8-sig').read()
    for needle in ('sami_build.lock', "Where-Object { $_.CommandLine -match 'pytest' }", '$env:TEMP "sami_build"',
                   'if ((Test-Path $out) -and -not $Force)', 'SAMI.exe --check falló', '.Length -lt 10MB'):
        assert needle in script, needle
    assert '_build\\tmp' not in script and '$build "tmp"' not in script     # nada de temporales en la red


def test_scripts_never_read_form_id():
    """En un formulario con un campo name="id", ``form.id`` devuelve ese campo y no el id del formulario."""
    static = os.path.join(ROOT, 'app', 'static', 'js')
    bad = []
    for name in os.listdir(static):
        if name.endswith('.js') and not name.endswith('.min.js'):
            text = open(os.path.join(static, name), encoding='utf-8', errors='replace').read()
            if re.search(r'(form|f|frm)\.id(?!\s*=)', text):
                bad.append(name)
    assert not bad, f'Usa getAttribute("id") en: {bad}'
