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
    custom_decimal_separator = db.Column(db.String(1), nullable=True)   # opcional, sobreescribe el de la moneda
    custom_thousands_separator = db.Column(db.String(1), nullable=True)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    user = db.relationship('User', backref='currency_preference')
    currency = db.relationship('Currency')