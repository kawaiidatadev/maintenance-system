import logging
from decimal import Decimal, ROUND_HALF_UP
from datetime import date, datetime
from flask import current_app
from flask_login import current_user

# ============================================
# IMPORTACIONES DENTRO DE FUNCIONES PARA EVITAR CIRCULAR IMPORT
# NO importar db, Currency, Setting, etc. a nivel de módulo
# ============================================

# Configurar logger para este módulo
logger = logging.getLogger(__name__)

# ============================================
# INTENTAR IMPORTAR FOREX-PYTHON
# ============================================
FOREX_AVAILABLE = False
c = None
cc = None

try:
    from forex_python.converter import CurrencyRates, CurrencyCodes

    c = CurrencyRates()
    cc = CurrencyCodes()
    # Probar una llamada simple para verificar conectividad
    try:
        test_rate = c.get_rate('USD', 'EUR')
        logger.info(f"✅ forex-python disponible. Tasa de prueba USD→EUR: {test_rate}")
        FOREX_AVAILABLE = True
    except Exception as e:
        logger.error(f"❌ forex-python importado pero falló la prueba de conexión: {e}")
        FOREX_AVAILABLE = False
except ImportError as e:
    logger.error(f"❌ forex-python no instalado: {e}. Ejecuta: pip install forex-python")


# ============================================
# FUNCIONES BÁSICAS
# ============================================

def get_system_base_currency():
    """Retorna la moneda base configurada en el sistema."""
    from app.models.currency import Currency
    from app.models.setting import Setting

    base_id = Setting.get('base_currency_id')
    if base_id:
        currency = Currency.query.get(int(base_id))
        if currency:
            logger.debug(f"Moneda base: {currency.code}")
            return currency
    fallback = Currency.query.filter_by(code='MXN').first() or Currency.query.filter_by(is_active=True).first()
    logger.debug(f"Moneda base (fallback): {fallback.code if fallback else 'None'}")
    return fallback


def get_user_preferred_currency():
    """Retorna la moneda preferida del usuario (si tiene)."""
    from app.models.currency import UserCurrencyPreference

    if current_user.is_authenticated:
        pref = UserCurrencyPreference.query.filter_by(user_id=current_user.id).first()
        if pref and pref.currency:
            logger.debug(f"Usuario {current_user.username} prefiere {pref.currency.code}")
            return pref.currency
    logger.debug("Usuario no tiene preferencia de moneda")
    return None


def get_user_currency():
    """Retorna la moneda a mostrar (preferencia del usuario o base, según force_currency)."""
    from app.models.setting import Setting

    force = Setting.get('force_currency') == 'true'
    if force:
        logger.debug("Moneda forzada: base")
        return get_system_base_currency()
    user_curr = get_user_preferred_currency()
    if user_curr:
        return user_curr
    return get_system_base_currency()


# ============================================
# OBTENER Y GUARDAR TASAS DE CAMBIO
# ============================================

def fetch_and_save_rate(from_currency, to_currency, rate_date=None):
    """
    Obtiene tasa de cambio usando forex-python y la guarda en BD.
    Retorna la tasa (Decimal) o None si falla.
    """
    from app import db
    from app.models.currency import ExchangeRate
    from app.models.setting import Setting

    logger.info(f"🔄 Intentando obtener tasa {from_currency.code} → {to_currency.code}")

    if not FOREX_AVAILABLE:
        logger.warning("❌ forex-python no disponible. No se puede obtener tasa automática.")
        return None

    try:
        if rate_date:
            if isinstance(rate_date, datetime):
                rate_date = rate_date.date()
            logger.info(f"   Fecha solicitada: {rate_date}")
            rate = c.get_rate(from_currency.code, to_currency.code, rate_date)
        else:
            rate = c.get_rate(from_currency.code, to_currency.code)

        rate_decimal = Decimal(str(rate))
        logger.info(f"   Tasa obtenida: 1 {from_currency.code} = {rate_decimal} {to_currency.code}")

        # Guardar en BD
        existing = ExchangeRate.query.filter_by(
            from_currency_id=from_currency.id,
            to_currency_id=to_currency.id,
            date=rate_date or date.today()
        ).first()

        if not existing:
            er = ExchangeRate(
                from_currency_id=from_currency.id,
                to_currency_id=to_currency.id,
                rate=rate_decimal,
                date=rate_date or date.today()
            )
            db.session.add(er)
            db.session.commit()
            logger.info(f"💾 Tasa guardada en BD: 1 {from_currency.code} = {rate_decimal} {to_currency.code}")
        else:
            logger.info(f"ℹ️ Tasa ya existente en BD para hoy: {rate_decimal}")

        return rate_decimal
    except Exception as e:
        logger.error(f"❌ Error obteniendo tasa {from_currency.code}->{to_currency.code}: {e}")
        return None


def get_exchange_rate_for_date(from_currency, to_currency, target_date):
    """Obtiene tasa histórica (la más reciente <= target_date) o actual si no existe."""
    from app.models.currency import ExchangeRate

    logger.info(f"🔍 Buscando tasa histórica {from_currency.code}→{to_currency.code} para fecha {target_date}")
    rate_entry = ExchangeRate.query.filter(
        ExchangeRate.from_currency_id == from_currency.id,
        ExchangeRate.to_currency_id == to_currency.id,
        ExchangeRate.date <= target_date
    ).order_by(ExchangeRate.date.desc()).first()

    if rate_entry:
        logger.info(f"   Tasa encontrada en BD: {rate_entry.rate} (fecha {rate_entry.date})")
        return rate_entry.rate

    logger.info("   No hay tasa histórica, intentando obtener actual...")
    return fetch_and_save_rate(from_currency, to_currency, target_date) or Decimal(1)


# ============================================
# CONVERSIÓN DE MONEDAS
# ============================================

def convert_amount(amount, from_currency, to_currency, rate_date=None):
    """
    Convierte un monto de una moneda a otra usando la tasa de cambio más reciente.
    Si no existe en BD, intenta obtenerla automáticamente con forex-python.
    """
    from app.models.currency import ExchangeRate

    logger.info(f"🔄 Convirtiendo {amount} {from_currency.code} → {to_currency.code}")

    if amount is None or from_currency is None or to_currency is None:
        logger.warning("   Parámetros inválidos para conversión")
        return amount

    if not isinstance(amount, Decimal):
        amount = Decimal(str(amount))

    if from_currency.id == to_currency.id:
        logger.info("   Misma moneda, no se convierte")
        return amount

    # Buscar tasa en BD
    query = ExchangeRate.query.filter_by(
        from_currency_id=from_currency.id,
        to_currency_id=to_currency.id
    )
    if rate_date:
        if isinstance(rate_date, datetime):
            rate_date = rate_date.date()
        query = query.filter(ExchangeRate.date <= rate_date)

    rate_entry = query.order_by(ExchangeRate.date.desc()).first()

    if not rate_entry:
        logger.info("   No hay tasa en BD. Obteniendo de forex-python...")
        rate_val = fetch_and_save_rate(from_currency, to_currency, rate_date)
        if rate_val:
            rate = rate_val
            logger.info(f"   Tasa obtenida: {rate}")
        else:
            # Buscar inversa
            inv_query = ExchangeRate.query.filter_by(
                from_currency_id=to_currency.id,
                to_currency_id=from_currency.id
            )
            if rate_date:
                inv_query = inv_query.filter(ExchangeRate.date <= rate_date)
            inv_entry = inv_query.order_by(ExchangeRate.date.desc()).first()
            if inv_entry:
                rate = Decimal(1) / inv_entry.rate
                logger.info(f"   Usando tasa inversa: {rate}")
            else:
                logger.warning(f"❌ No se encontró tasa de cambio de {from_currency.code} a {to_currency.code}")
                return amount
    else:
        rate = rate_entry.rate
        logger.info(f"   Tasa desde BD: {rate} (fecha {rate_entry.date})")

    converted = amount * rate
    places = to_currency.decimal_places
    quantize_str = '1.' + '0' * places
    result = converted.quantize(Decimal(quantize_str), rounding=ROUND_HALF_UP)
    logger.info(f"   Resultado: {result} {to_currency.code}")
    return result


# ============================================
# FUNCIONES DE FORMATO
# ============================================

def format_amount(amount, currency=None, decimal_places=None, decimal_sep=None, thousands_sep=None):
    """
    Formatea un monto numérico según la moneda especificada o la del usuario.

    Args:
        amount: Valor numérico (Decimal, float, int o None)
        currency: Moneda destino (código ISO, objeto Currency o None)
        decimal_places: Número de decimales (opcional)
        decimal_sep: Separador decimal (opcional)
        thousands_sep: Separador de miles (opcional)

    Returns:
        str: Monto formateado (ej. "$1,234.56") o cadena vacía si amount es None
    """
    from app.models.currency import Currency

    if amount is None:
        return ''

    if not isinstance(amount, Decimal):
        try:
            amount = Decimal(str(amount))
        except:
            logger.error(f"❌ No se pudo convertir {amount} a Decimal")
            return ''

    # 🔥 FIX: Si el valor es 0 o muy cercano a 0, retornar "0" formateado
    if amount == 0 or abs(amount) < Decimal('0.000000000000001'):
        # Obtener la moneda para el símbolo
        if currency is None:
            target_currency = get_user_currency()
        elif isinstance(currency, str):
            target_currency = Currency.query.filter_by(code=currency).first()
            if not target_currency:
                target_currency = get_user_currency()
        elif isinstance(currency, Currency):
            target_currency = currency
        else:
            target_currency = get_user_currency()

        if not target_currency:
            target_currency = get_system_base_currency()

        return f"{target_currency.symbol}0"

    # Determinar moneda destino
    if currency is None:
        target_currency = get_user_currency()
    elif isinstance(currency, str):
        target_currency = Currency.query.filter_by(code=currency).first()
        if not target_currency:
            target_currency = get_user_currency()
    elif isinstance(currency, Currency):
        target_currency = currency
    else:
        target_currency = get_user_currency()

    if not target_currency:
        logger.warning("No se pudo determinar moneda destino, usando MXN por defecto")
        target_currency = get_system_base_currency()

    places = decimal_places if decimal_places is not None else target_currency.decimal_places
    dec_sep = decimal_sep or target_currency.decimal_separator
    thou_sep = thousands_sep or target_currency.thousands_separator

    quantize_str = '1.' + '0' * places
    amount_rounded = amount.quantize(Decimal(quantize_str), rounding=ROUND_HALF_UP)

    integer_part = str(int(amount_rounded))
    fractional_part = f"{amount_rounded % 1:.{places}f}"[2:] if places > 0 else ''

    if thou_sep and thou_sep != 'none':
        integer_part = f"{int(integer_part):,}".replace(',', thou_sep)

    if places > 0:
        formatted = f"{target_currency.symbol}{integer_part}{dec_sep}{fractional_part}"
    else:
        formatted = f"{target_currency.symbol}{integer_part}"

    logger.debug(f"Formateado: {formatted} (moneda {target_currency.code})")
    return formatted


def format_amount_advanced(amount, currency_code=None, exchange_rate_to_base=None,
                           conversion_mode='original', target_currency=None):
    """
    Formatea un monto según el modo de conversión.
    """
    from app.models.currency import Currency

    if amount is None:
        return ''

    logger.info(f"🔍 format_amount_advanced: amount={amount}, currency_code={currency_code}, "
                f"exchange_rate_to_base={exchange_rate_to_base}, conversion_mode={conversion_mode}")

    if not isinstance(amount, Decimal):
        amount = Decimal(str(amount))

    # Determinar moneda destino
    if target_currency is None:
        target_currency = get_user_currency()
    elif isinstance(target_currency, str):
        target_currency = Currency.query.filter_by(code=target_currency).first()

    if not target_currency:
        target_currency = get_system_base_currency()

    # Determinar moneda origen
    if currency_code:
        from_curr = Currency.query.filter_by(code=currency_code).first()
        if not from_curr:
            from_curr = get_system_base_currency()
    else:
        from_curr = get_system_base_currency()

    logger.info(f"   Origen: {from_curr.code}, Destino: {target_currency.code}, Modo: {conversion_mode}")

    # Modo original: mostrar en moneda original sin conversión
    if conversion_mode == 'original' or from_curr.id == target_currency.id:
        logger.info("   Modo ORIGINAL: mostrando en moneda origen")
        return format_amount(amount, currency=from_curr)

    # Modo histórico: usar tasa guardada
    if conversion_mode == 'historical' and exchange_rate_to_base and exchange_rate_to_base != 1:
        logger.info("   Modo HISTORICAL: usando exchange_rate_to_base")
        base_currency = get_system_base_currency()
        amount_in_base = amount * Decimal(str(exchange_rate_to_base))
        if base_currency.id == target_currency.id:
            return format_amount(amount_in_base, currency=target_currency)
        converted = convert_amount(amount_in_base, base_currency, target_currency)
        return format_amount(converted, currency=target_currency)

    # Modo actual (current): convertir directamente con tasa actual
    if conversion_mode == 'current':
        logger.info("   Modo CURRENT: convirtiendo con tasa actual")
        converted = convert_amount(amount, from_curr, target_currency)
        return format_amount(converted, currency=target_currency)

    # Fallback
    logger.info("   Modo desconocido, fallback a formato sin conversión")
    return format_amount(amount, currency=from_curr)


def format_amount_for_user(amount, from_currency_code=None, user_currency=None):
    """
    Convierte y formatea un monto a la moneda del usuario.

    Args:
        amount: Valor numérico (Decimal, float, int o None)
        from_currency_code: Código ISO de la moneda original (ej. 'MXN')
        user_currency: Moneda del usuario (si no se pasa, se obtiene automáticamente)

    Returns:
        str: Monto formateado en la moneda del usuario (ej. "€1,234.56")
             o "N/A" si amount es None
    """
    from app.models.currency import Currency

    if amount is None:
        return 'N/A'

    # Si amount es 0, formatear como "0" en la moneda del usuario
    if amount == 0:
        if user_currency is None:
            user_currency = get_user_currency()
        return format_amount(Decimal('0'), currency=user_currency)

    if not isinstance(amount, Decimal):
        try:
            amount = Decimal(str(amount))
        except:
            logger.error(f"❌ No se pudo convertir {amount} a Decimal")
            return 'N/A'

    # Obtener moneda del usuario
    if user_currency is None:
        user_currency = get_user_currency()

    # Si no hay moneda original, usar la moneda base
    if from_currency_code is None:
        base = get_system_base_currency()
        if base:
            from_currency_code = base.code
        else:
            from_currency_code = 'MXN'

    # Obtener objeto Currency para la moneda original
    from_currency = Currency.query.filter_by(code=from_currency_code).first()
    if not from_currency:
        from_currency = get_system_base_currency()

    # Si la moneda original es la misma que la del usuario, solo formatear
    if from_currency.id == user_currency.id:
        return format_amount(amount, currency=user_currency)

    # Convertir a la moneda del usuario
    try:
        converted = convert_amount(amount, from_currency, user_currency)
        return format_amount(converted, currency=user_currency)
    except Exception as e:
        logger.error(f"❌ Error convirtiendo {amount} de {from_currency_code} a {user_currency.code}: {e}")
        # Fallback: mostrar en moneda original
        return format_amount(amount, currency=from_currency)


# ============================================
# FUNCIONES ADICIONALES
# ============================================

def get_currency_symbol(code):
    """Retorna el símbolo de una moneda por su código ISO."""
    from app.models.currency import Currency

    if FOREX_AVAILABLE and cc:
        symbol = cc.get_symbol(code)
        if symbol:
            return symbol
    currency = Currency.query.filter_by(code=code).first()
    return currency.symbol if currency else code


def check_rates_availability(from_currency, to_currency):
    """Verifica si existe tasa de cambio entre dos monedas."""
    from app.models.currency import ExchangeRate

    rate = ExchangeRate.query.filter_by(
        from_currency_id=from_currency.id,
        to_currency_id=to_currency.id
    ).order_by(ExchangeRate.date.desc()).first()
    if rate:
        return True, None
    if FOREX_AVAILABLE:
        return True, None
    return False, f"No hay tasa disponible para {from_currency.code} → {to_currency.code}"


def has_pending_rates():
    """Verifica si hay tasas de cambio pendientes de actualizar."""
    # Por implementar según necesidades
    pass


def update_all_exchange_rates():
    """Actualiza todas las tasas de cambio usando forex-python."""
    from app.models.currency import Currency

    if not FOREX_AVAILABLE:
        logger.error("forex-python no disponible.")
        return

    currencies = Currency.query.filter_by(is_active=True).all()
    if len(currencies) < 2:
        return

    base = get_system_base_currency()
    today = date.today()
    for curr in currencies:
        if curr.id == base.id:
            continue
        fetch_and_save_rate(base, curr, today)

    # También pares cruzados
    for from_curr in currencies:
        for to_curr in currencies:
            if from_curr.id == to_curr.id or from_curr.id == base.id:
                continue
            fetch_and_save_rate(from_curr, to_curr, today)


def get_currency_info(code):
    """Retorna información detallada de una moneda."""
    from app.models.currency import Currency

    currency = Currency.query.filter_by(code=code).first()
    if not currency:
        return None
    symbol = currency.symbol
    if FOREX_AVAILABLE and cc:
        fx_symbol = cc.get_symbol(code)
        if fx_symbol:
            symbol = fx_symbol
    return {
        'code': currency.code,
        'name': currency.name,
        'symbol': symbol,
        'decimal_places': currency.decimal_places,
        'decimal_separator': currency.decimal_separator,
        'thousands_separator': currency.thousands_separator
    }


def get_currency_choices(include_empty=True, include_inactive=False):
    """
    Retorna lista de opciones para SelectField de monedas.

    Args:
        include_empty: Si incluir opción vacía ('-- Sin moneda --')
        include_inactive: Si incluir monedas inactivas

    Returns:
        list: Lista de tuplas (code, display_name)
    """
    from app.models.currency import Currency

    query = Currency.query
    if not include_inactive:
        query = query.filter_by(is_active=True)

    currencies = query.order_by(Currency.code).all()

    choices = []
    if include_empty:
        choices.append(('', '-- Sin moneda --'))

    for c in currencies:
        display = f"{c.symbol} {c.code} - {c.name}"
        choices.append((c.code, display))

    return choices