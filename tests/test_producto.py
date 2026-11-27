"""SAMI es un producto genérico de PAGI: no trae nombres, dominios, servidores ni logos de ninguna empresa."""
import os
import re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# Lo que se instala o se ve en pantalla (los documentos de trabajo internos quedan fuera)
SHIPPED = ['app', 'installer/sami.iss', 'config.py', 'data_paths.py', 'sami_server.py', 'sami.env.example',
           'docs/MANUAL_INSTALACION.md', 'docs/INSTALAR_DESDE_USB.md']
FORBIDDEN = re.compile(r'idear|sistema\s*bea|sistemabea|stardust|mercury|10\.0\.0\.9|mtto_prod', re.I)


def _files():
    for entry in SHIPPED:
        path = os.path.join(ROOT, entry)
        if os.path.isfile(path):
            yield path
            continue
        for base, dirs, files in os.walk(path):
            dirs[:] = [d for d in dirs if d not in ('__pycache__', 'vendor', 'uploads')]
            for name in files:
                if name.endswith(('.py', '.html', '.js', '.css', '.iss', '.md', '.example', '.json', '.txt')):
                    yield os.path.join(base, name)


def test_no_company_specific_data_in_the_product():
    hits = []
    for path in _files():
        text = open(path, encoding='utf-8', errors='replace').read()
        for m in FORBIDDEN.finditer(text):
            line = text.count('\n', 0, m.start()) + 1
            hits.append(f'{os.path.relpath(path, ROOT)}:{line}: {m.group(0)}')
    assert not hits, 'Datos de una empresa en el producto:\n' + '\n'.join(hits[:30])


def test_installer_detects_instead_of_hardcoding():
    iss = open(os.path.join(ROOT, 'installer', 'sami.iss'), encoding='utf-8-sig').read()
    assert 'FillLdapFromWindows' in iss and 'USERDNSDOMAIN' in iss and 'DetectDataDir' in iss
    assert 'AppPublisher=PAGI' in iss


def test_ldap_defaults_are_empty_but_show_installed_values(app, monkeypatch):
    from app.core.settings_schema import FIELDS, cfg
    assert all(FIELDS[k].default == '' for k in ('ldap.server', 'ldap.base_dn', 'ldap.upn_suffix', 'ldap.netbios'))
    monkeypatch.setenv('LDAP_SERVER', 'ldap://dc01.cliente.local')
    assert cfg('ldap.server') == 'ldap://dc01.cliente.local'          # lo que dejó el instalador


def test_pagi_identity(app, admin_client):
    from app.core import branding
    assert branding.DEFAULT == 'pagi' and branding.PRODUCT['maker'] == 'PAGI'
    page = admin_client.get('/').get_data(as_text=True)
    assert 'un producto de <strong>PAGI</strong>' in page
    inside = admin_client.get('/equipment/', headers={'Sec-Fetch-Dest': 'iframe'}).get_data(as_text=True)
    assert 'pagi-credit' not in inside                                 # no se repite dentro de las ventanas
