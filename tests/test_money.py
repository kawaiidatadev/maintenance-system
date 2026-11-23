"""Dinero: conversiones con tasa por fecha, inversa, cruzada y sin tasas inventadas."""
from datetime import date, timedelta
from decimal import Decimal


def _rate(code_from, code_to, rate, day):
    from app import db
    from app.models.currency import Currency, ExchangeRate
    f = Currency.query.filter_by(code=code_from).one()
    t = Currency.query.filter_by(code=code_to).one()
    db.session.add(ExchangeRate(from_currency_id=f.id, to_currency_id=t.id, rate=Decimal(str(rate)), date=day))
    db.session.commit()


def _fresh():
    from flask import g
    g.pop('_sami_rates', None)


def test_conversion_by_date_inverse_cross_and_missing(app):
    from app.services import money
    today = date.today()
    _rate('USD', 'MXN', '17.00', today - timedelta(days=30))
    _rate('USD', 'MXN', '18.50', today)
    _fresh()
    old = money.to_base(100, 'USD', today - timedelta(days=10))
    assert old.ok and old.amount == Decimal('1700.00') and old.method == 'direct'
    new = money.to_base(100, 'USD', today)
    assert new.amount == Decimal('1850.00')
    inv = money.convert(1850, 'MXN', 'USD', today)
    assert inv.ok and inv.method == 'inverse' and inv.amount == Decimal('100.00')
    _rate('EUR', 'MXN', '20.00', today)
    _fresh()
    cross = money.convert(100, 'EUR', 'USD', today)
    assert cross.ok and cross.method == 'cross' and cross.amount == Decimal('108.11')
    missing = money.to_base(100, 'GBP', today)
    assert not missing.ok and missing.amount is None            # nunca 1:1
    early = money.to_base(100, 'USD', today - timedelta(days=400))
    assert early.ok and early.approximate                       # tasa posterior más cercana, marcada


def test_totals_report_missing_instead_of_mixing(app):
    from app.services import money
    _rate('USD', 'MXN', '18', date.today())
    _fresh()
    total = money.Total('MXN')
    total.add(money.to_base(1000, 'MXN'))
    total.add(money.to_base(100, 'USD'))
    total.add(money.to_base(50, 'GBP'), 'servicio X')
    assert total.amount == Decimal('2800.00')
    assert not total.complete and total.missing_by_currency() == {'GBP': Decimal('50')}
    assert 'sin convertir' in total.note()


def test_legacy_helpers_never_assume_one(app, monkeypatch):
    from app.models.currency import Currency
    from app.utils import currency_utils
    from app.utils.currency_utils import convert_amount, format_amount_for_user
    monkeypatch.setattr(currency_utils, 'fetch_and_save_rate', lambda *a, **k: None)  # planta sin internet
    gbp = Currency.query.filter_by(code='GBP').one()
    mxn = Currency.query.filter_by(code='MXN').one()
    assert convert_amount(100, gbp, mxn) is None
    assert 'sin tasa' in format_amount_for_user(100, 'GBP', mxn)
    from app.models.mixins import CurrencyMixin

    class Doc(CurrencyMixin):
        currency_code = 'USD'
    assert Doc().get_currency().code == 'USD'


def test_exchange_rates_screen(app, admin_client):
    resp = admin_client.post('/config/exchange-rates', data={'from_code': 'USD', 'to_code': 'MXN', 'rate': '18.25',
                                                            'date': date.today().isoformat()})
    assert resp.status_code == 302
    page = admin_client.get('/config/exchange-rates').get_data(as_text=True)
    assert '18.2500' in page and 'USD' in page
    from app.services import money
    _fresh()
    assert money.to_base(10, 'USD').amount == Decimal('182.50')
