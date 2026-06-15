from decimal import Decimal, ROUND_HALF_UP
from app.models.currency import Currency, UserCurrencyPreference
from app.models.setting import Setting
from flask_login import current_user


def get_system_base_currency():
    """Retorna la moneda base configurada en el sistema."""
    base_id = Setting.get('base_currency_id')
    if base_id:
        currency = Currency.query.get(int(base_id))
        if currency:
            return currency
    return Currency.query.filter_by(code='MXN').first() or Currency.query.filter_by(is_active=True).first()


def get_user_currency():
    """Retorna la moneda preferida del usuario (si no se fuerza la base)."""
    force = Setting.get('force_currency') == 'true'
    if force:
        return get_system_base_currency()
    if current_user.is_authenticated:
        pref = UserCurrencyPreference.query.filter_by(user_id=current_user.id).first()
        if pref and pref.currency:
            return pref.currency
    return get_system_base_currency()


def format_amount(amount, currency=None, decimal_places=None, decimal_sep=None, thousands_sep=None):
    """
    Formatea un monto numérico según la moneda especificada o la del usuario.
    Si amount es None, retorna cadena vacía.
    """
    if amount is None:
        return ''
    if not isinstance(amount, Decimal):
        amount = Decimal(str(amount))

    # Determinar moneda
    if currency is None:
        currency = get_user_currency()
    elif isinstance(currency, str):
        currency = Currency.query.filter_by(code=currency).first()
        if not currency:
            currency = get_user_currency()
    elif not isinstance(currency, Currency):
        currency = get_user_currency()

    # Obtener configuración
    places = decimal_places if decimal_places is not None else currency.decimal_places
    dec_sep = decimal_sep or currency.decimal_separator
    thou_sep = thousands_sep or currency.thousands_separator

    # Redondear
    quantize_str = '1.' + '0' * places
    amount_rounded = amount.quantize(Decimal(quantize_str), rounding=ROUND_HALF_UP)

    # Separar parte entera y decimal
    integer_part = str(int(amount_rounded))
    fractional_part = f"{amount_rounded % 1:.{places}f}"[2:] if places > 0 else ''

    # Separador de miles
    if thou_sep and thou_sep != 'none':
        integer_part = f"{int(integer_part):,}".replace(',', thou_sep)

    # Armar resultado
    if places > 0:
        formatted = f"{currency.symbol}{integer_part}{dec_sep}{fractional_part}"
    else:
        formatted = f"{currency.symbol}{integer_part}"
    return formatted