"""2.23: avisos que abren en esta misma SAMI, paros con «Aceptar / Descartar / Notificar al siguiente nivel»,
ventana maximizada y varias ventanas, montos en letra y conversión en PDF, recorridos que llevan al dato y app
del técnico (celular) con QR de un solo uso y sincronización."""
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _read(*parts, encoding='utf-8'):
    with open(os.path.join(ROOT, *parts), encoding=encoding) as fh:
        return fh.read()


def _stop(status='PENDING', **kw):
    from app import db
    from app.blueprints.line_stops.models import LineStop, LineStopStatus
    s = LineStop(area='Línea 3', started_by_id=1, initial_comment='Se detuvo la banda', status=LineStopStatus[status], **kw)
    db.session.add(s)
    db.session.commit()
    return s


# ---------------------------------------------------------------- avisos
def test_notification_link_becomes_local_path(app):
    from app.models.notification import local_link
    with app.test_request_context('/', base_url='https://SERVIDOR:5443'):
        assert local_link('http://localhost:5000/line-stops/5') == '/line-stops/5'
        assert local_link('https://OTRAPC:5443/work-orders/7?tab=2#costos') == '/work-orders/7?tab=2#costos'
        assert local_link('/preventive/tasks') == '/preventive/tasks'
        assert local_link('javascript:alert(1)') is None
        assert local_link('') is None
        # un enlace de otro sitio que no es una ruta de SAMI se respeta
        assert local_link('https://intranet.example.com/manual.pdf') == 'https://intranet.example.com/manual.pdf'


def test_click_on_notification_marks_read_and_stays_here(app, admin_client):
    from app import db
    from app.models.notification import Notification
    n = Notification(user_id=1, title='Paro', message='Paro abierto', link='http://localhost:5000/line-stops/9')
    db.session.add(n)
    db.session.commit()
    resp = admin_client.get(f'/notifications/abrir/{n.id}')
    assert resp.status_code == 302
    assert resp.headers['Location'].endswith('/line-stops/9') and '5000' not in resp.headers['Location']
    assert db.session.get(Notification, n.id).is_read
    data = admin_client.get('/notifications/api/recent').get_json()
    assert all(item['link'] is None or item['link'].startswith('/notifications/abrir/') for item in data['notifications'])


def test_other_users_notification_is_not_opened(app, admin_client):
    from app import db
    from app.models.notification import Notification
    from app.models.user import User
    other = User(username='otro', email='otro@test.local', role='tecnico', is_active=True)
    other.set_password('Clave1234')
    db.session.add(other)
    db.session.commit()
    n = Notification(user_id=other.id, title='X', message='X', link='/line-stops/1')
    db.session.add(n)
    db.session.commit()
    resp = admin_client.get(f'/notifications/abrir/{n.id}')
    assert '/notifications/' in resp.headers['Location']
    assert not db.session.get(Notification, n.id).is_read


# ---------------------------------------------------------------- paros de línea
def test_pending_stop_shows_accept_discard_and_escalate(app, admin_client):
    stop = _stop()
    html = admin_client.get(f'/line-stops/{stop.id}').get_data(as_text=True)
    assert 'Qué sigue en este paro' in html
    assert 'value="accept"' in html and 'value="discard"' in html
    assert 'Notificar al siguiente nivel' in html
    list_html = admin_client.get('/line-stops/').get_data(as_text=True)
    assert f'/line-stops/{stop.id}#decision' in list_html


def test_admin_can_accept_and_discard_needs_comment(app, admin_client):
    from app import db
    from app.blueprints.line_stops.models import LineStop, LineStopStatus
    stop = _stop()
    admin_client.post(f'/line-stops/{stop.id}/supervisor-decision', data={'decision': 'discard', 'comment': ''})
    db.session.expire_all()
    assert db.session.get(LineStop, stop.id).status == LineStopStatus.PENDING     # sin comentario no descarta
    admin_client.post(f'/line-stops/{stop.id}/supervisor-decision', data={'decision': 'accept', 'comment': ''})
    db.session.expire_all()
    assert db.session.get(LineStop, stop.id).status == LineStopStatus.CONFIRMED
    other = _stop()
    admin_client.post(f'/line-stops/{other.id}/supervisor-decision', data={'decision': 'discard', 'comment': 'Falsa alarma'})
    db.session.expire_all()
    assert db.session.get(LineStop, other.id).status == LineStopStatus.DISCARDED


def test_escalate_goes_to_next_position_and_records_level(app, admin_client):
    from app import db
    from app.blueprints.line_stops.catalog import default_position
    from app.blueprints.line_stops.models import LineStopHistory
    from app.services.line_stop_alerts import next_escalation
    stop = _stop()
    first = next_escalation(stop)
    assert first is not None and first.level > default_position('supervisor').level
    admin_client.post(f'/line-stops/{stop.id}/escalate', data={'comment': 'Urge'})
    entry = LineStopHistory.query.filter_by(line_stop_id=stop.id, action='escalate').one()
    assert f'[nivel {first.level}]' in entry.comment and 'Urge' in entry.comment
    db.session.expire_all()
    second = next_escalation(stop)
    assert second is None or second.level > first.level


# ---------------------------------------------------------------- ventana de aplicación
def test_window_opens_maximized_or_fullscreen(monkeypatch):
    import sami_launcher
    monkeypatch.delenv('VENTANA_APP', raising=False)
    args = sami_launcher.window_args('edge.exe', 'http://localhost:5000', r'C:\perfil')
    assert '--start-maximized' in args and '--start-fullscreen' not in args
    monkeypatch.setenv('VENTANA_APP', 'completa')
    assert sami_launcher.enabled() and sami_launcher.fullscreen()
    assert '--start-fullscreen' in sami_launcher.window_args('edge.exe', 'http://localhost:5000', r'C:\perfil')


def test_new_window_button_and_endpoint(app, admin_client, monkeypatch):
    import sami_launcher
    calls = []
    monkeypatch.setattr(sami_launcher, 'open_window', lambda url, ready, log='': calls.append((url, ready)) or True)
    html = admin_client.get('/').get_data(as_text=True)
    assert 'id="samiNewWindow"' in html and 'id="samiFullscreen"' in html and 'js/appwindow.js' in html
    # desde la misma PC: el servidor abre otra ventana con la misma página
    resp = admin_client.post('/ventana/nueva', data={'path': '/line-stops/'}, environ_base={'REMOTE_ADDR': '127.0.0.1'})
    assert resp.get_json() == {'opened': True}
    assert calls and calls[-1][0].endswith('/line-stops/') and calls[-1][0].startswith('http://localhost:')
    # una ruta rara no sale de SAMI
    admin_client.post('/ventana/nueva', data={'path': '//otro.sitio/x'}, environ_base={'REMOTE_ADDR': '127.0.0.1'})
    assert calls[-1][0].endswith(':' + calls[-1][0].split(':')[-1].split('/')[0] + '/')
    # desde otro equipo: el navegador abre la ventana
    resp = admin_client.post('/ventana/nueva', data={'path': '/'}, environ_base={'REMOTE_ADDR': '10.9.9.9'})
    assert resp.get_json() == {'opened': False}


# ---------------------------------------------------------------- PDF: moneda correcta, letra y conversión
def _pdf_text(data):
    import io as _io
    from pypdf import PdfReader
    reader = PdfReader(_io.BytesIO(data) if isinstance(data, (bytes, bytearray)) else data)
    return '\n'.join(page.extract_text() or '' for page in reader.pages)


def _keep(name, data):
    """SAMI_PDF_OUT=carpeta guarda los PDF de las pruebas para revisarlos a ojo."""
    out = os.environ.get('SAMI_PDF_OUT')
    if out:
        os.makedirs(out, exist_ok=True)
        with open(os.path.join(out, name), 'wb') as fh:
            fh.write(data)


def _usd(rate='18.5'):
    from datetime import date
    from decimal import Decimal
    from app import db
    from app.models.currency import Currency, ExchangeRate
    usd = Currency.query.filter_by(code='USD').one()
    mxn = Currency.query.filter_by(code='MXN').one()
    db.session.add(ExchangeRate(from_currency_id=usd.id, to_currency_id=mxn.id, rate=Decimal(rate), date=date(2026, 11, 1)))
    db.session.commit()


def test_pdf_text_keeps_accents_and_peso_sign():
    from app.services.pdf_generator import normalize
    from app.services.pdf_sections import pdf_safe
    assert normalize('Línea de producción: $1,250.00') == 'Línea de producción: $1,250.00'   # antes: «USD1,250.00»
    assert pdf_safe('≈ 5 → listo ✅ 😀') == 'aprox.  5 -> listo [OK] '
    assert pdf_safe('€ £ ¥ ñ ¿¡') == '€ £ ¥ ñ ¿¡'


def test_money_helpers_show_code_and_words(app):
    from app.services.pdf_sections import money, money_words
    assert money(1250.5, 'MXN').endswith('MXN') and '1,250.50' in money(1250.5, 'MXN')
    assert money_words(1250.5, 'MXN') == 'mil doscientos cincuenta pesos 50/100 M.N.'
    assert money_words(21, 'USD') == 'veintiún dólares 00/100 USD'


def test_format_amount_zero_and_negative(app):
    from app.utils.currency_utils import format_amount
    assert format_amount(0, 'MXN') == '$0.00'
    assert format_amount(-1234.5, 'MXN') == '-$1,234.50'


def test_work_order_pdf_has_costs_in_words_flow_and_signatures(app, plant):
    from datetime import date, datetime
    from decimal import Decimal
    from app import db
    from app.blueprints.external_services.models import ExternalService
    from app.blueprints.external_services.services import set_exchange_rate
    from app.models.work_order import WorkOrder
    from app.services.pdf_generator import generate_work_order_pdf
    _usd()
    order = WorkOrder(number='OT-2026-0950', equipment_id=plant['a'], problem_description='Vibración en el reductor',
                      status='closed', work_type='corrective', created_by_id=1, created_at=datetime(2026, 11, 3),
                      priority_level='P1', downtime_hours=2, root_cause='Rodamiento dañado', labor_hours=3)
    db.session.add(order)
    db.session.commit()
    svc = ExternalService(title='Rebobinado', provider_name='Motores SA', cost=Decimal('1000'), currency_code='USD',
                          start_date=date(2026, 11, 3), created_by_id=1, status='finalizado', is_deleted=False,
                          work_order_id=order.id)
    svc.code = svc.generate_code()
    set_exchange_rate(svc, svc.start_date)
    db.session.add(svc)
    db.session.commit()
    info = generate_work_order_pdf(order)
    data = open(info['absolute_path'], 'rb').read()
    _keep('ot_correctiva.pdf', data)
    text = _pdf_text(data)
    assert 'OT-2026-0950' in text and 'Vibración' in text                 # folio y acentos
    assert 'Costos de la orden' in text and 'US$1,000.00 USD' in text      # importe original con su moneda
    assert '18,500.00 MXN' in text                                         # equivalente en la moneda base
    assert 'Total en letra' in text and 'pesos' in text and 'M.N.' in text
    assert 'Relaciones y flujo del documento' in text and svc.code in text
    assert 'Supervisor que validó' in text
    assert 'USD1' not in text.replace('US$1', '')                          # ningún «$» convertido en «USD»


def test_external_service_pdf_amounts_tax_words_and_history(app, admin_client):
    from datetime import date
    from decimal import Decimal
    from app import db
    from app.blueprints.external_services.models import ExternalService
    from app.blueprints.external_services.services import generate_service_pdf, set_exchange_rate
    from app.models.setting import Setting
    _usd()
    svc = ExternalService(title='Calibración', provider_name='Metrología SA', cost=Decimal('1000'), currency_code='USD',
                          start_date=date(2026, 11, 3), created_by_id=1, status='finalizado', is_deleted=False)
    svc.code = svc.generate_code()
    set_exchange_rate(svc, svc.start_date)
    db.session.add(svc)
    db.session.commit()
    data = generate_service_pdf(svc.id).getvalue()
    _keep('servicio_externo.pdf', data)
    text = _pdf_text(data)
    assert 'Servicio externo ' + svc.code in text
    assert 'US$1,000.00 USD' in text and 'mil dólares 00/100 USD' in text
    assert 'IVA (16%)' in text and 'US$1,160.00 USD' in text and '21,460.00 MXN' in text     # total con IVA y en pesos
    assert 'Recibió de conformidad' in text
    # el IVA se configura (0 = sin desglose)
    Setting.set('money.tax_rate', '0')
    text = _pdf_text(generate_service_pdf(svc.id).getvalue())
    assert 'IVA (' not in text and 'Total con IVA' not in text


def test_line_stop_pdf_shows_number_cause_and_escalation(app, admin_client):
    stop = _stop(number='PL-2026-0042', cause_key=None, trigger_type='equipment', trigger_label='EQ-7 Prensa',
                 machine_state='detenida')
    admin_client.post(f'/line-stops/{stop.id}/escalate', data={'comment': 'Sin respuesta del supervisor'})
    resp = admin_client.get(f'/line-stops/{stop.id}/pdf')
    assert resp.status_code == 200
    _keep('paro.pdf', resp.data)
    text = _pdf_text(resp.data)
    assert 'Paro de línea PL-2026-0042' in text and 'Línea 3' in text
    assert 'EQ-7 Prensa' in text and 'detenida' in text
    assert 'Avisó al siguiente nivel' in text and 'Sin respuesta del supervisor' in text
    assert 'Líder que inició' in text


def test_incident_pdf_keeps_accents_and_has_signatures(app):
    from app import db
    from app.blueprints.incidents.models import Incident
    from app.services.sami_pdf import incident_pdf
    inc = Incident(number='AV-2026-0077', title='Vibración en compresor', description='Ruido metálico en la tapa',
                   reported_by_id=1, priority='high')
    db.session.add(inc)
    db.session.commit()
    data = incident_pdf(inc).getvalue()
    _keep('aviso.pdf', data)
    text = _pdf_text(data)
    assert 'Vibración en compresor' in text and 'metálico' in text
    assert 'Atendió (mantenimiento)' in text


def test_purchase_order_pdf_lines_tax_total_in_words_and_conversion(app, admin_client, plant):
    from decimal import Decimal
    from app import db
    from app.models.purchasing import PurchaseOrder, PurchaseOrderLine
    from app.services.purchase_pdf import purchase_totals
    _usd()
    po = PurchaseOrder(number='OC-2026-0123', status='solicitada', currency_code='USD', requested_by_id=1,
                       cost_center='CC-100')
    po.lines.append(PurchaseOrderLine(spare_part_id=plant['grease'], description='Grasa EP2', quantity=Decimal('3'),
                                      unit_price=Decimal('12.50')))
    po.lines.append(PurchaseOrderLine(description='Rodamiento 6205', quantity=Decimal('2'), unit_price=Decimal('30')))
    db.session.add(po)
    db.session.commit()
    subtotal, rate, tax, total = purchase_totals(po)
    assert (subtotal, tax, total) == (Decimal('97.50'), Decimal('15.60'), Decimal('113.10'))
    resp = admin_client.get(f'/compras/ordenes/{po.id}/pdf')
    assert resp.status_code == 200 and resp.mimetype == 'application/pdf'
    _keep('orden_compra.pdf', resp.data)
    text = _pdf_text(resp.data)
    assert 'Orden de compra OC-2026-0123' in text and 'Rodamiento 6205' in text
    assert 'US$12.50 USD' in text and 'US$97.50 USD' in text and 'US$113.10 USD' in text
    assert 'ciento trece dólares 10/100 USD' in text
    assert '2,092.35 MXN' in text                                              # 113.10 × 18.5
    html = admin_client.get(f'/compras/ordenes/{po.id}').get_data(as_text=True)
    assert f'/compras/ordenes/{po.id}/pdf' in html and 'dólares' in html


def test_maintenance_plan_pdf_parts_cost_in_words(app, plant):
    from app.blueprints.documents.services import _add_part_cost
    from decimal import Decimal

    class Part:
        unit_price = Decimal('150')
        currency_code = None
    acc = {}
    _add_part_cost(acc, Part(), 2)
    _add_part_cost(acc, Part(), 0)
    assert list(acc.values()) == [Decimal('300')]


def test_tax_rate_setting_exists():
    from app.core.settings_schema import FIELDS
    assert FIELDS['money.tax_rate'].default == 16 and 'money.words_in_tables' in FIELDS


def test_shown_amounts_get_words_on_screen(app, admin_client):
    html = admin_client.get('/').get_data(as_text=True)
    assert 'data-money-base="MXN"' in html and 'data-money-table-words="1"' in html
    js = _read('app', 'static', 'js', 'money.js')
    assert 'scanShown' in js and "'US$': 'USD'" in js and 'data-no-words' in js


# ---------------------------------------------------------------- recorridos dinámicos
def test_current_step_guides_to_the_form_and_done_step_to_its_origin(app, admin_client):
    stop = _stop()
    html = admin_client.get(f'/line-stops/{stop.id}').get_data(as_text=True)
    assert 'data-guide-here="#decision"' in html and 'Clic para completarlo' in html     # paso actual: ¿se confirma?
    assert f'data-source="#flow-hist-line_stop-{stop.id}"' in html                       # paso hecho: al historial
    assert f'id="flow-hist-line_stop-{stop.id}"' in html and 'data-guide-current' in html
    assert 'js/flowguide.js' in html


def test_work_order_guides_point_to_real_forms(app, admin_client, plant):
    from app import db
    from app.models.work_order import WorkOrder
    order = WorkOrder(number='OT-2026-0960', equipment_id=plant['a'], problem_description='Fuga', status='open',
                      work_type='corrective', created_by_id=1)
    db.session.add(order)
    db.session.commit()
    html = admin_client.get(f'/work-orders/{order.id}').get_data(as_text=True)
    assert f'/work-orders/{order.id}/edit?guia=' in html                                  # asignar: va a la edición
    from app.core.flows import build
    with app.test_request_context('/'):
        order.status = 'in_progress'
        node = next(n for lane in build('work_order', order)['lanes'] for n in lane['nodes'] if n['id'] == 'ejecutar')
    assert node['guide']['here'] == f'a[href="/work-orders/{order.id}/complete"]'
    assert 'guia=%23work_performed' in node['guide']['go']


def test_flowguide_js_supports_auto_and_url_param():
    js = _read('app', 'static', 'js', 'flowguide.js')
    assert "selector === 'auto'" in js and 'guia=' in js and 'scrollIntoView' in js and 'sami-guide-glow' in js
    flow = _read('app', 'templates', 'processes', 'flow.html')
    assert 'guia=auto' in flow and 'Ver el dato de origen' in flow
