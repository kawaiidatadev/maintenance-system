"""2.22: SAMI en su propia ventana con pantalla de arranque, y el instalador que propone las respuestas."""
import os
import re
from urllib.parse import parse_qs, urlparse

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _read(*parts, encoding='utf-8'):
    with open(os.path.join(ROOT, *parts), encoding=encoding) as fh:
        return fh.read()


def test_launcher_can_be_turned_off(monkeypatch):
    import sami_launcher
    monkeypatch.delenv('VENTANA_APP', raising=False)
    assert sami_launcher.enabled()
    for value in ('no', 'NO', '0', 'false', 'off', 'navegador'):
        monkeypatch.setenv('VENTANA_APP', value)
        assert not sami_launcher.enabled()
        assert sami_launcher.open_window('http://127.0.0.1:5000', True) is False
    monkeypatch.setenv('VENTANA_APP', 'si')
    assert sami_launcher.enabled()


def test_launcher_window_args_use_own_profile():
    import sami_launcher
    args = sami_launcher.window_args('edge.exe', 'http://127.0.0.1:5000', r'C:\perfil')
    assert args[0] == 'edge.exe'
    assert '--app=http://127.0.0.1:5000' in args
    assert r'--user-data-dir=C:\perfil' in args
    assert '--no-first-run' in args and '--disable-sync' in args
    assert sami_launcher.profile_dir().endswith(os.path.join('SAMI', 'ventana'))


def test_splash_url_carries_next_and_log():
    import sami_launcher
    url = sami_launcher.splash_url('http://127.0.0.1:5000', r'C:\SAMI\logs\servidor.log')
    assert url and url.startswith('file:')
    parsed = urlparse(url)
    assert parsed.path.endswith('splash/index.html')
    query = parse_qs(parsed.query)
    assert query['next'] == ['http://127.0.0.1:5000']
    assert query['log'] == [r'C:\SAMI\logs\servidor.log']


def test_open_window_shows_splash_until_ready(monkeypatch, tmp_path):
    import sami_launcher
    browser = tmp_path / 'msedge.exe'
    browser.write_text('')
    calls = []

    class FakePopen:
        def __init__(self, args, **kwargs):
            calls.append(args)

    monkeypatch.setenv('VENTANA_APP', 'si')
    monkeypatch.setenv('SAMI_NAVEGADOR', str(browser))
    monkeypatch.setenv('LOCALAPPDATA', str(tmp_path))
    monkeypatch.setattr(sami_launcher.subprocess, 'Popen', FakePopen)
    assert sami_launcher.find_browser() == str(browser)

    assert sami_launcher.open_window('http://127.0.0.1:5000', ready=False) is True
    app_arg = next(a for a in calls[-1] if a.startswith('--app='))
    assert app_arg.startswith('--app=file:') and 'splash' in app_arg

    assert sami_launcher.open_window('http://127.0.0.1:5000', ready=True) is True
    assert '--app=http://127.0.0.1:5000' in calls[-1]
    assert (tmp_path / 'SAMI' / 'ventana').is_dir()


def test_open_window_without_browser_falls_back(monkeypatch):
    import sami_launcher
    monkeypatch.setenv('VENTANA_APP', 'si')
    monkeypatch.setattr(sami_launcher, 'find_browser', lambda: None)
    assert sami_launcher.open_window('http://127.0.0.1:5000', True) is False


def test_splash_is_self_contained_and_local_only():
    html = _read('app', 'static', 'splash', 'index.html')
    # sin recursos de internet: abre aunque la PC no tenga salida
    assert not re.search(r'(src|href)\s*=\s*["\']https?://', html)
    assert '@import' not in html
    # sólo redirige a esta misma PC
    assert '(localhost|127\\.0\\.0\\.1)' in html
    assert 'location.replace(next' in html
    assert 'prefers-reduced-motion' in html
    assert 'Reintentar' in html


def test_server_open_uses_own_window_with_fallback():
    server = _read('sami_server.py')
    assert 'from sami_launcher import open_window' in server
    assert 'if not opened:' in server and 'webbrowser.open(url)' in server
    spec = _read('sami.spec')
    assert "'app/static/splash'" in spec and "'sami_launcher'" in spec


def test_detection_script_only_reads():
    ps = _read('installer', 'detectar.ps1')
    assert 'Wait-Job $job -Timeout' in ps and 'ClientTimeout' in ps
    for forbidden in ('Invoke-WebRequest', 'Invoke-RestMethod', 'Set-ItemProperty', 'New-ItemProperty',
                      'Remove-Item', 'Start-Process', 'Set-Content'):
        assert forbidden not in ps, forbidden
    for key in ("'company'", "'office'", "'group'", "'port'", "'https'", "'drive'"):
        assert key in ps


def test_installer_proposes_answers_and_lists():
    iss = _read('installer', 'sami.iss', encoding='utf-8-sig')
    assert 'Source: "detectar.ps1"; Flags: dontcopy' in iss
    assert "ExtractTemporaryFile('detectar.ps1')" in iss and 'ewNoWait' in iss
    # orden de las respuestas: parámetro > sami_respuestas.ini > detectado > valor de siempre
    answer = iss.split('function Answer(')[1].split('end;')[0]
    assert answer.index('{param:') < answer.index('GetIniString') < answer.index('Result := Default')
    assert "'\\sami_respuestas.ini'" in iss and 'procedure WriteAnswersFile' in iss
    for key in ('EMPRESA', 'PLANTA', 'CORREO', 'ZONA', 'MONEDA', 'RESPALDOS', 'HORARESPALDO', 'DIASRESPALDO',
                'CONFIRMARPAROS', 'GRUPOADMIN'):
        assert f"Answer('{key}'" in iss, key
    # listas dinámicas
    assert 'PlantCompany, PlantName, PlantEmail: TNewComboBox;' in iss
    assert 'BackupFolder, BackupHour, BackupDays: TNewComboBox;' in iss and 'BrowseForFolder' in iss
    assert "AddDetected(AdminGroup, 'group')" in iss and 'LdapPage.Edits[4].Visible := False' in iss
    assert "AddSuggestion(BackupFolder, Drive + '\\Respaldos SAMI')" in iss
    # datos de Windows
    assert 'TimeZoneKeyName' in iss and 'LocaleName' in iss and 'RegisteredOrganization' in iss
    # el correo sólo se sugiere, nunca se elige solo
    assert "PlantEmail.Text := Answer('CORREO', '');" in iss


def test_installer_app_window_option():
    iss = _read('installer', 'sami.iss', encoding='utf-8-sig')
    assert 'Name: "appwindow"' in iss
    assert "SetEnvValue('VENTANA_APP', 'si')" in iss and "SetEnvValue('VENTANA_APP', 'no')" in iss
    # sami.env lo lee SAMI: sin BOM
    set_env = iss.split('procedure SetEnvValue')[1].split('function EdgePath')[0]
    assert 'SaveStringsToUTF8FileWithoutBOM' in set_env
    # acceso directo: ventana propia con Edge o, si no hay, el .url de siempre
    assert 'Check: ClientAppWindow' in iss and 'Check: not ClientAppWindow' in iss
    assert '--app={code:GetServerUrl}' in iss
