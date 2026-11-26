from app import db
from datetime import datetime


class Currency(db.Model):
    __tablename__ = 'currencies'

    id = db.Column(db.Integer, primary_key=True)
    code = db.Column(db.String(3), unique=True, nullable=False)          # MXN, USD, EUR
    name = db.Column(db.String(50), nullable=False)                      # Peso Mexicano, Dólar USA
    symbol = db.Column(db.String(5), nullable=False)                     # $, US$, €
    decimal_places = db.Column(db.SmallInteger, default=2)               # 2 para MXN/USD, 0 para JPY, 8 para BTC
    decimal_separator = db.Column(db.String(1), default='.')             # '.' o ','
    thousands_separator = db.Column(db.String(1), default=',')           # ',' o '.' o ' ' o 'none'
    is_active = db.Column(db.Boolean, default=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    def __repr__(self):
        return f'<Currency {self.code}>'


class UserCurrencyPreference(db.Model):
    __tablename__ = 'user_currency_preferences'

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), unique=True, nullable=False)
    currency_id = db.Column(db.Integer, db.ForeignKey('currencies.id'), nullable=False)
    conversion_mode = db.Column(db.Enum('original', 'historical', 'current', name='conversion_mode'), default='original')  # ← AGREGAR ESTA LÍNEA
    custom_decimal_separator = db.Column(db.String(1), nullable=True)
    custom_thousands_separator = db.Column(db.String(1), nullable=True)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    user = db.relationship('User', backref='currency_preference')
    currency = db.relationship('Currency')

class ExchangeRate(db.Model):
    __tablename__ = 'exchange_rates'

    id = db.Column(db.Integer, primary_key=True)
    from_currency_id = db.Column(db.Integer, db.ForeignKey('currencies.id'), nullable=False)
    to_currency_id = db.Column(db.Integer, db.ForeignKey('currencies.id'), nullable=False)
    rate = db.Column(db.Numeric(20, 10), nullable=False)                 # Tasa de cambio (1 from = rate * to)
    date = db.Column(db.Date, nullable=False, default=datetime.utcnow)
    source = db.Column(db.String(20), default='manual')                  # manual | banxico | ecb | erapi
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    __table_args__ = (
        db.UniqueConstraint('from_currency_id', 'to_currency_id', 'date', name='unique_currency_pair_date'),
    )

    from_currency = db.relationship('Currency', foreign_keys=[from_currency_id])
    to_currency = db.relationship('Currency', foreign_keys=[to_currency_id])

    def __repr__(self):
        return f'<ExchangeRate {self.from_currency.code} -> {self.to_currency.code}: {self.rate}>'