"""Cobertura de la ayuda: ninguna pantalla, menú, ajuste ni campo puede quedar sin explicación."""
import inspect
import os
import re
import sys
from fnmatch import fnmatchcase
from html.parser import HTMLParser

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'tools'))
AREA = {'ram': 'ram_dashboard', 'login.html': 'auth', 'dashboard.html': 'dashboard'}


def test_every_template_field_is_described():
    from field_inventory import collect
    from app.core.help import field_help
    missing = []
    for rel, name, kind, label in collect():
        base = AREA.get(rel.split('/')[0], rel.split('/')[0])
        endpoint = 'implantacion.audit' if rel == 'implantacion/audit.html' else base + '.x'
        if rel == 'metodo/_panel.html':
            endpoint = 'metodo.x'
        if not field_help(endpoint, name):
            missing.append(f'{rel}: {name} [{label}]')
    assert not missing, '\n'.join(missing)


def test_every_code_defined_form_field_is_described(app):
    import importlib
    from flask_wtf import FlaskForm
    from wtforms import HiddenField, SubmitField
    from app.core.help import field_help
    missing = []
    for bp in ('autonomous', 'external_services', 'line_stops', 'minutes', 'preventive', 'spare_parts'):
        mod = importlib.import_module(f'app.blueprints.{bp}.forms')
        for cls in vars(mod).values():
            if isinstance(cls, type) and issubclass(cls, FlaskForm) and cls is not FlaskForm:
                for name in dir(cls):
                    ftype = getattr(getattr(cls, name, None), 'field_class', None)
                    if ftype and ftype not in (HiddenField, SubmitField) and not field_help(f'{bp}.x', name):
                        missing.append(f'{bp}.{cls.__name__}.{name}')
    assert not missing, missing


def test_every_setting_is_described(app):
    from app.core.settings_schema import FIELDS
    assert not [k for k, f in FIELDS.items() if not f.help]


def test_every_menu_entry_and_area_is_described(app):
    from app.core.help import AREAS, menu_help
    from app.core.navigation import MENU
    missing = []

    def walk(items):
        for i in items:
            if not menu_help(i.endpoint, i.label):
                missing.append(i.label)
            walk(i.children)
    for key, _, _, items in MENU:
        assert AREAS.get(key)
        walk(items)
    assert not missing, missing


def _screens(app):
    """Pantallas GET que muestran una plantilla (se detectan en el código de cada vista)."""
    for rule in app.url_map.iter_rules():
        if 'GET' not in rule.methods:
            continue
        try:
            src = inspect.getsource(inspect.unwrap(app.view_functions[rule.endpoint]))
        except (OSError, TypeError):
            continue
        if 'render_template(' in src:
            yield rule


def test_every_screen_is_explained_and_no_explanation_is_orphan(app):
    from app.core.help import PAGES, page_help
    endpoints = {r.endpoint for r in app.url_map.iter_rules()}
    missing = sorted({r.endpoint for r in _screens(app) if not page_help(r.endpoint)} - {'config.help_center'})
    orphan = [e for e in PAGES if '*' not in e and e not in endpoints]
    assert not missing and not orphan, (missing, orphan)
    for e, texts in PAGES.items():
        assert len(texts) == 3 and all(len(t) > 4 for t in texts), e


class _Fields(HTMLParser):
    def __init__(self):
        super().__init__()
        self.names = []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag in ('input', 'select', 'textarea') and a.get('name') and a.get('type') not in ('hidden', 'submit', 'button', 'reset'):
            self.names.append(a['name'].replace('[]', ''))


def test_fields_actually_rendered_are_described(app, admin_client, plant):
    """Recorre de verdad todas las pantallas que abren sin parámetros y revisa sus campos."""
    from app.core.help import for_screen
    from app.core.settings_schema import FIELDS as settings
    missing, visited = set(), 0
    for rule in _screens(app):
        if rule.arguments or rule.endpoint in ('auth.login', 'auth.logout'):
            continue
        resp = admin_client.get(rule.rule)
        if resp.status_code != 200 or 'text/html' not in resp.content_type:
            continue
        visited += 1
        parser = _Fields()
        parser.feed(resp.get_data(as_text=True))
        known = for_screen(rule.endpoint)
        for name in parser.names:
            if not (name in known or (name in settings and settings[name].help) or any('*' in k and fnmatchcase(name, k) for k in known)):
                missing.add(f'{rule.endpoint}: {name}')
    assert visited > 60, visited
    assert not missing, '\n'.join(sorted(missing))


@pytest.mark.parametrize('url', ['/workflows/definitions', '/config/section/metodo', '/incidents/new'])
def test_screen_carries_its_explanations(app, admin_client, url):
    resp = admin_client.get(url)
    page = resp.get_data(as_text=True)
    assert resp.status_code == 200 and 'class="page-help"' in page and 'id="sami-help"' in page


def test_approval_rule_order_text_matches_engine(app):
    """Lo que la ayuda promete sobre «Orden de evaluación» es lo que hace el motor."""
    from decimal import Decimal
    from types import SimpleNamespace
    from app import db
    from app.blueprints.workflows.engine import find_definition
    from app.blueprints.workflows.models import WorkflowDefinition, WorkflowStep
    for name, seq, amount in (('amplia', 20, 5000), ('estricta', 10, 50000)):
        d = WorkflowDefinition(name=name, doc_type='external_service', sequence=seq, min_amount=amount, is_active=True)
        d.steps = [WorkflowStep(level=1, name='N', approver_profile='admin')]
        db.session.add(d)
    db.session.commit()
    doc = SimpleNamespace(id=1, equipment=None)
    assert find_definition('external_service', doc, Decimal(60000)).name == 'estricta'
    assert find_definition('external_service', doc, Decimal(6000)).name == 'amplia'
    assert find_definition('external_service', doc, Decimal(100)) is None


def test_help_center_lists_only_allowed_screens(app, client):
    from conftest import login
    login(client, 'tecnico1', 'Tec123!')
    page = client.get('/config/ayuda').get_data(as_text=True)
    body = re.sub(r'<aside.*?</aside>', '', page, flags=re.S)
    assert 'Glosario' in body and 'MTBF' in body and '>Punto cero<' not in body


def test_interface_needs_no_internet():
    """Nada de la interfaz se carga de otro servidor y todo lo local existe."""
    root = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'app')
    for folder in ('templates', os.path.join('roadmap', 'templates')):
        for base, _, files in os.walk(os.path.join(root, folder)):
            for f in files:
                if not f.endswith('.html') or os.path.basename(base) == 'email':
                    continue
                text = open(os.path.join(base, f), encoding='utf-8', errors='ignore').read()
                assert not re.search(r'<script[^>]+src="https?://|<link[^>]+href="https?://', text), f
                for rel in re.findall(r"filename='(vendor/[^']+)'", text):
                    assert os.path.getsize(os.path.join(root, 'static', *rel.split('/'))) > 300, rel
    css = open(os.path.join(root, 'static', 'vendor', 'fontawesome', 'css', 'all.min.css'), encoding='utf-8').read()
    for font in set(re.findall(r'webfonts/([\w-]+\.woff2)', css)):
        assert os.path.exists(os.path.join(root, 'static', 'vendor', 'fontawesome', 'webfonts', font)), font
