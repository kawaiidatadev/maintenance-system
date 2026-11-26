"""Tasas de cambio: actualización automática (simulada, sin internet real), prioridad de lo manual y pantallas."""
import json
from datetime import date, datetime, timedelta
from decimal import Decimal


class _Resp:
    def __init__(self, payload):
        self.payload = json.dumps(payload).encode()

    def read(self):
        return self.payload

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def _fake_internet(monkeypatch, calls=None, fail=False):
    import urllib.request

    def fake(req, timeout=None):
        url = req.full_url if hasattr(req, 'full_url') else req
        if calls is not None:
            calls.append(url)
        if fail:
            raise OSError('sin red')
        if 'frankfurter' in url:
            return _Resp({'base': 'MXN', 'date': date.today().isoformat(), 'rates': {'USD': 0.05, 'EUR': 0.046}})
        if 'er-api' in url:
            return _Resp({'result': 'success', 'time_last_update_unix': int(datetime.utcnow().timestamp()),
                          'rates': {'USD': 0.05, 'EUR': 0.046, 'JPY': 8.0}})
        raise OSError('url no esperada')
    monkeypatch.setattr(urllib.request, 'urlopen', fake)


def _rate(code):
    from app.models.currency import Currency, ExchangeRate
    cur = Currency.query.filter_by(code=code).one()
    return ExchangeRate.query.filter_by(from_currency_id=cur.id).order_by(ExchangeRate.date.desc()).first()


def test_update_saves_rates_against_base(app, monkeypatch):
    from app.models.currency import Currency
    from app.services import rates_updater
    from app import db
    for c in Currency.query.filter(Currency.code.in_(['USD', 'EUR', 'JPY'])):
        c.is_active = True
    db.session.commit()
    _fake_internet(monkeypatch)
    result = rates_updater.update_now(force=True)
    assert result['ok'] and result['saved'] >= 2
    usd = _rate('USD')
    assert abs(float(usd.rate) - 20.0) < 1e-6 and usd.source == 'ecb'           # 1 USD = 20 MXN (inverso de 0.05)
    assert _rate('JPY').source == 'erapi'                                        # lo que el BCE no tiene, del respaldo
    assert rates_updater.status()['last_ok'] is not None
    assert not rates_updater.is_due()                                           # ya no toca hasta el intervalo


def test_manual_rate_wins_and_offline_is_silent(app, monkeypatch):
    from app import db
    from app.models.currency import Currency, ExchangeRate
    from app.services import rates_updater
    from app.services.money import base_code
    usd, base = Currency.query.filter_by(code='USD').one(), Currency.query.filter_by(code=base_code()).one()
    usd.is_active = True
    db.session.add(ExchangeRate(from_currency_id=usd.id, to_currency_id=base.id, date=date.today(),
                                rate=Decimal('19.1234'), source='manual'))
    db.session.commit()
    _fake_internet(monkeypatch)
    result = rates_updater.update_now(force=True)
    assert 'a mano' in result['message']
    assert float(_rate('USD').rate) == 19.1234                                   # la captura manual no se reemplaza
    calls = []
    _fake_internet(monkeypatch, calls, fail=True)
    from app.models.setting import Setting
    Setting.set('rates.last_ok', '')
    result = rates_updater.update_now(force=True)
    assert result['ok'] is False and 'conexión' in result['message'] and calls  # sin red: mensaje, sin excepción
    assert not rates_updater.is_due()                                            # no reintenta en cada revisión


def test_disabled_and_interval(app, monkeypatch):
    from app.models.setting import Setting
    from app.services import rates_updater
    Setting.set('rates.auto', 'false')
    assert not rates_updater.is_due()
    Setting.set('rates.auto', 'true')
    Setting.set('rates.interval_hours', '6')
    Setting.set('rates.last_ok', (datetime.now() - timedelta(hours=7)).isoformat())
    Setting.set('rates.last_attempt', (datetime.now() - timedelta(hours=7)).isoformat())
    assert rates_updater.is_due()


def test_rates_page_and_settings(app, admin_client, monkeypatch):
    from app.models.currency import Currency
    from app.models.setting import Setting
    page = admin_client.get('/config/exchange-rates').get_data(as_text=True)
    assert 'Monedas y tasas de cambio' in page and 'Actualizar tasas automáticamente' in page and 'Nueva moneda' in page
    main = page.split('<main')[1].split('</main>')[0]
    assert 'Brevo' not in main and 'Notificaciones' not in main                 # cada cosa en su sección
    usd = Currency.query.filter_by(code='USD').one()
    resp = admin_client.post('/config/exchange-rates/ajustes', data={'base_currency_id': Currency.query.filter_by(code='MXN').one().id,
                                                                     'auto': 'on', 'interval_hours': '6', 'banxico_token': 'abc'})
    assert resp.status_code == 302 and Setting.get('rates.interval_hours') == '6' and Setting.get('rates.banxico_token') == 'abc'
    _fake_internet(monkeypatch)
    resp = admin_client.post('/config/exchange-rates/actualizar', follow_redirects=True)
    assert resp.status_code == 200
    resp = admin_client.post(f'/config/exchange-rates/moneda/{usd.id}/eliminar', follow_redirects=True)
    assert 'no se elimina' in resp.get_data(as_text=True) or Currency.query.filter_by(code='USD').first() is not None
    future = (date.today() + timedelta(days=3)).isoformat()
    resp = admin_client.post('/config/exchange-rates', data={'from_code': 'USD', 'to_code': 'MXN', 'rate': '18.5',
                                                             'date': future}, follow_redirects=True)
    assert 'días futuros' in resp.get_data(as_text=True)


def test_settings_sections_in_order(app, admin_client):
    notif = admin_client.get('/settings/').get_data(as_text=True)
    assert 'Notificaciones y avisos' in notif and 'brevo_api_key' not in notif and 'Monedas' not in notif.split('<main')[1][:4000]
    from flask import url_for
    with app.test_request_context():
        mail_url = url_for('config.email_test')
    mail = admin_client.get(mail_url).get_data(as_text=True)
    assert 'brevo_api_key' in mail and 'Notificaciones y avisos' in mail
    assert mail.count('id="brevo_api_key"') == 1 and '<title>Correo electrónico · SAMI' in mail
    # Guardar notificaciones ya no borra la zona horaria ni los formatos
    from app.models.setting import Setting
    Setting.set('timezone', 'America/Monterrey')
    admin_client.post('/settings/update', data={})
    assert Setting.get('timezone') == 'America/Monterrey'


def test_installer_and_cli_update_rates():
    import os
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    iss = open(os.path.join(root, 'installer', 'sami.iss'), encoding='utf-8').read()
    server = open(os.path.join(root, 'sami_server.py'), encoding='utf-8').read()
    assert "'--tasas'" in iss and 'ewNoWait' in iss.split("'--tasas'")[1][:80]
    assert "'--tasas'" in server and 'def cmd_rates' in server
