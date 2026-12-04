"""v2.7: guía de implantación, áreas de trabajo, punto cero, personalización y tablero."""
import io
import os
import re
import zipfile

import pytest

from conftest import login


def _code(page):
    return re.search(r'Código: <strong[^>]*>(\d{6})<', page).group(1)


def test_every_guide_step_points_to_a_real_screen(app):
    from app.blueprints.implantacion.steps import PHASES
    endpoints = {r.endpoint for r in app.url_map.iter_rules()}
    for phase in PHASES:
        for step in phase.steps:
            assert not step.endpoint or step.endpoint in endpoints, step.key
            if step.check:
                done, goal, text = step.check()
                assert done >= 0 and goal >= 0 and text, step.key


def test_every_menu_entry_resolves(app):
    from app.core.navigation import BLUEPRINT_AREA, MENU
    endpoints = {r.endpoint for r in app.url_map.iter_rules()}

    def walk(items):
        for i in items:
            assert not i.endpoint or i.endpoint in endpoints, i.endpoint
            walk(i.children)
    for _, _, _, items in MENU:
        walk(items)
    assert set(BLUEPRINT_AREA.values()) <= {m[0] for m in MENU}


@pytest.mark.parametrize('url,area', [('/', 'inicio'), ('/implantacion/', 'inicio'), ('/equipment/', 'activos'), ('/work-orders/', 'ejecutar'),
                                      ('/metodo/diagrama/prioridad', 'ejecutar'), ('/metodo/diagrama/repuesto', 'almacen'),
                                      ('/metodo/indicadores', 'mejorar'), ('/config/personalizacion', 'administrar')])
def test_only_current_area_is_active(app, admin_client, plant, url, area):
    page = admin_client.get(url).get_data(as_text=True)
    assert re.findall(r'class="side-seg current" data-seg="(\w+)"', page) == [area]


def test_guide_advances_with_data_and_rejects_unproven_closure(app, admin_client, plant):
    from app.blueprints.implantacion import services
    data = services.overview(fresh=True)
    steps = {s['key']: s for p in data['phases'] for s in p['steps']}
    assert steps['equipos']['done'] and not steps['auditoria']['done']
    admin_client.post('/implantacion/paso/personal', data={'status': 'done', 'notes': ''})
    assert not _step('personal')['done']
    admin_client.post('/implantacion/paso/personal', data={'status': 'done', 'notes': 'Turnos acordados'})
    assert _step('personal')['done']
    admin_client.post('/implantacion/paso/criticidad', data={'status': 'done', 'notes': 'a mano no se puede'})
    assert not _step('criticidad')['done']      # los automáticos no se cierran a mano


def _step(key):
    from app.blueprints.implantacion import services
    return next(s for p in services.overview(fresh=True)['phases'] for s in p['steps'] if s['key'] == key)


def test_audit_scores_and_baseline(app, admin_client, plant):
    from app.blueprints.implantacion.models import MaintenanceAudit
    from app.blueprints.implantacion.steps import AUDIT
    data = {f'{k}_{i}': '3' if k == 'personal' else '0' for k, _, q in AUDIT for i in range(len(q))}
    incomplete = dict(data)
    incomplete.pop('personal_0')
    admin_client.post('/implantacion/auditoria', data=incomplete)
    assert MaintenanceAudit.query.count() == 0
    admin_client.post('/implantacion/auditoria', data=data)
    item = MaintenanceAudit.query.one()
    assert item.scores['personal'] == 100 and item.scores['plan'] == 0 and item.total == 12.5
    assert 'availability' in item.baseline
    assert _step('auditoria')['done']


def test_zero_point_requires_controls_then_empties_and_keeps_identity(app, admin_client, plant):
    from app import db
    from app.core import backup
    from app.models.areas import Area
    from app.models.equipment import Equipment
    from app.models.pdf_template_config import PDFTemplateConfig
    from app.models.setting import Setting
    from app.models.user import User
    Setting.set('company_name', 'Planta Uno')
    Setting.set('metodo.target_mttr', '3')
    configs = PDFTemplateConfig.query.count()
    page = admin_client.get('/config/punto-cero').get_data(as_text=True)
    admin_client.post('/config/punto-cero', data={'code': _code(page), 'phrase': 'PUNTO CERO', 'ack': '1', 'password': 'mala'})
    assert Equipment.query.count() == 2
    page = admin_client.get('/config/punto-cero').get_data(as_text=True)
    admin_client.post('/config/punto-cero', data={'code': '000000', 'phrase': 'PUNTO CERO', 'ack': '1', 'password': 'Admin123!'})
    assert Equipment.query.count() == 2
    page = admin_client.get('/config/punto-cero').get_data(as_text=True)
    everything = [k for k, _l, _t in backup.ZERO_SELECT]     # 2.17: el formulario manda los grupos marcados
    resp = admin_client.post('/config/punto-cero', data={'code': _code(page), 'phrase': 'PUNTO CERO', 'ack': '1', 'password': 'Admin123!',
                                                         'borrar': everything})
    assert resp.status_code == 302 and resp.location.endswith('/implantacion/'), resp.location
    from flask import g
    g.pop('_login_user', None)
    g.pop('_ls_roles', None)
    db.session.expire_all()
    for name in backup.tables_for_scope('zero'):
        n = db.session.execute(db.text(f'select count(*) from "{name}"')).scalar()
        assert n == 0, (name, n)
    assert Area.query.count() == 0 and User.query.filter_by(username='admin').one().is_active
    assert Setting.get('company_name') == 'Planta Uno' and Setting.get('metodo.target_mttr') is None
    assert PDFTemplateConfig.query.count() == configs
    saved = [b for b in backup.list_backups() if b['filename'].endswith('_punto-cero.zip')]
    assert len(saved) == 1
    with zipfile.ZipFile(os.path.join(backup.backup_dir(), saved[0]['filename'])) as zf:
        assert 'database/sami.db' in zf.namelist()
    # El sistema vacío funciona de punta a punta
    for url in ('/', '/implantacion/', '/metodo/', '/metodo/indicadores', '/metodo/prioridades', '/equipment/', '/work-orders/', '/incidents/', '/preventive/calendar'):
        assert admin_client.get(url).status_code == 200, url
    assert 'Empieza aquí' in admin_client.get('/').get_data(as_text=True)


def test_zero_point_is_admin_only(app, client):
    from werkzeug.security import generate_password_hash
    from app import db
    from app.models.user import User
    db.session.add(User(username='sup', email='sup@x.mx', role='supervisor', is_active=True, password_hash=generate_password_hash('Sup12345!')))
    db.session.commit()
    login(client, 'sup', 'Sup12345!')
    assert client.get('/config/punto-cero').status_code == 403


def test_protected_backups_survive_cleanup(app):
    from app.core import backup
    folder = backup.backup_dir()
    old = []
    for kind in ('punto-cero', 'pre-reset', 'auto'):
        path = os.path.join(folder, f'SAMI_respaldo_20200101_000000_{kind}.zip')
        with zipfile.ZipFile(path, 'w') as zf:
            zf.writestr('manifest.json', '{}')
        os.utime(path, (1577836800, 1577836800))
        old.append(path)
    for i in range(8):
        with zipfile.ZipFile(os.path.join(folder, f'SAMI_respaldo_2026010{i + 1}_000000_auto.zip'), 'w') as zf:
            zf.writestr('manifest.json', '{}')
    backup.cleanup()
    assert os.path.exists(old[0]) and os.path.exists(old[1]) and not os.path.exists(old[2])


def test_branding_saves_logo_palette_and_icon(app, admin_client):
    from PIL import Image
    from app.models.setting import Setting

    def img():
        buf = io.BytesIO()
        Image.new('RGB', (64, 64), (10, 80, 140)).save(buf, 'PNG')
        buf.seek(0)
        return buf
    page = admin_client.get('/config/personalizacion').get_data(as_text=True)
    assert 'Vista previa' in page and '/config/personalizacion' in page
    admin_client.post('/config/personalizacion', content_type='multipart/form-data', data={
        'company_name': 'Mi Planta', 'company.tagline': 'Mantenimiento', 'palette': 'cobre', 'primary_color': '#123456',
        'logo': (img(), 'l.png'), 'favicon': (img(), 'f.png')})
    assert Setting.get('company_name') == 'Mi Planta' and Setting.get('ui.palette') == 'cobre'
    page = admin_client.get('/').get_data(as_text=True)
    assert 'Mi Planta' in page and Setting.get('ui.favicon') in page and '#a4500f' in page
    admin_client.post('/config/personalizacion', content_type='multipart/form-data', data={'company_name': 'Mi Planta', 'palette': 'cobre', 'logo': (io.BytesIO(b'x'), 'virus.exe')})
    assert not Setting.get('company_logo').endswith('.exe')


def test_palettes_have_readable_contrast(app):
    from app.core import branding as b
    from app.models.setting import Setting
    for key, (_, light, dark) in b.PALETTES.items():
        assert b.contrast(light['accent'], '#ffffff') >= 4.5, key
        assert b.contrast(light['nav'], '#ffffff') >= 7, key
        assert b.contrast(dark['accent'], b.mix(dark['tint'], '#ffffff', .12)) >= 4.5, key
        assert b.contrast(dark['accent'], '#0b1219') >= 4.5, key
    for color in ('#000000', '#ffff00', '#ffffff', '#ff00aa'):
        Setting.set('ui.palette', 'propia')
        Setting.set('ui.primary_color', color)
        _, light, dark = b.palette()
        assert b.contrast(light['accent'], '#ffffff') >= 4.5 and b.contrast(dark['accent'], '#151f29') >= 4.5, color


def test_dashboard_plant_map_and_attention(app, admin_client, plant):
    from datetime import datetime, timedelta
    from app import db
    from app.models.user import User
    from app.models.work_order import WorkOrder
    admin = User.query.filter_by(username='admin').one()
    db.session.add(WorkOrder(number='OT-1', equipment_id=plant['a'], problem_description='x', status='open', work_type='corrective', priority_level='P0',
                             priority_due_at=datetime.utcnow() - timedelta(hours=2), created_by_id=admin.id, assigned_to_id=admin.id))
    db.session.commit()
    page = admin_client.get('/').get_data(as_text=True)
    assert 'Mi trabajo' in page and 'OT-1' in page and 'db-tile s-stop' in page
    from app.services.dashboard_data import build
    with app.test_request_context('/'):
        d = build(admin)
    assert d['plant_counts']['stop'] == 1 and sum(d['plant_counts'].values()) == 2
    assert {a['text'] for a in d['attention']} >= {'órdenes de emergencia o urgentes', 'órdenes vencidas'}
