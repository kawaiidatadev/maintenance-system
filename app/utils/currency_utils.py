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

    logger.info("🔍 [get_system_base_currency] Iniciando...")
    base_id = Setting.get('base_currency_id')
    logger.info(f"🔍 [get_system_base_currency] base_id desde settings: {base_id}")

    if base_id:
        currency = Currency.query.get(int(base_id))
        if currency:
            logger.info(f"✅ [get_system_base_currency] Moneda base encontrada: {currency.code} (id={currency.id})")
            return currency
        else:
            logger.warning(f"⚠️ [get_system_base_currency] No se encontró moneda con id={base_id}")

    fallback = Currency.query.filter_by(code='MXN').first() or Currency.query.filter_by(is_active=True).first()
    logger.info(f"🔍 [get_system_base_currency] Fallback: {fallback.code if fallback else 'None'}")
    return fallback


def get_user_preferred_currency():
    """Retorna la moneda preferida del usuario (si tiene)."""
    from app.models.currency import UserCurrencyPreference

    logger.info(f"🔍 [get_user_preferred_currency] Usuario autenticado: {current_user.is_authenticated}")

    if current_user.is_authenticated:
        pref = UserCurrencyPreference.query.filter_by(user_id=current_user.id).first()
        if pref and pref.currency:
            logger.info(f"✅ [get_user_preferred_currency] Usuario {current_user.username} prefiere {pref.currency.code}")
            return pref.currency
        else:
            logger.info(f"ℹ️ [get_user_preferred_currency] Usuario {current_user.username} no tiene preferencia configurada")
    else:
        logger.info("ℹ️ [get_user_preferred_currency] Usuario no autenticado")
    return None


def get_user_currency():
    """Retorna la moneda a mostrar (preferencia del usuario o base, según force_currency)."""
    from app.models.setting import Setting

    logger.info("🔍 [get_user_currency] Iniciando...")
    force = Setting.get('force_currency') == 'true'
    logger.info(f"🔍 [get_user_currency] force_currency = {force}")

    if force:
        base = get_system_base_currency()
        logger.info(f"✅ [get_user_currency] Moneda forzada: {base.code if base else 'None'}")
        return base

    user_curr = get_user_preferred_currency()
    if user_curr:
        logger.info(f"✅ [get_user_currency] Usando moneda preferida: {user_curr.code}")
        return user_curr

    base = get_system_base_currency()
    logger.info(f"✅ [get_user_currency] Usando moneda base (fallback): {base.code if base else 'None'}")
    return base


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

    logger.info(f"🔄 [fetch_and_save_rate] Intentando obtener tasa {from_currency.code} → {to_currency.code}")

    if not FOREX_AVAILABLE:
        logger.warning("❌ [fetch_and_save_rate] forex-python no disponible. No se puede obtener tasa automática.")
        return None

    try:
        if rate_date:
            if isinstance(rate_date, datetime):
                rate_date = rate_date.date()
            logger.info(f"📅 [fetch_and_save_rate] Fecha solicitada: {rate_date}")
            rate = c.get_rate(from_currency.code, to_currency.code, rate_date)
        else:
            rate = c.get_rate(from_currency.code, to_currency.code)

        rate_decimal = Decimal(str(rate))
        logger.info(f"✅ [fetch_and_save_rate] Tasa obtenida: 1 {from_currency.code} = {rate_decimal} {to_currency.code}")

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
            logger.info(f"💾 [fetch_and_save_rate] Tasa guardada en BD: 1 {from_currency.code} = {rate_decimal} {to_currency.code}")
        else:
            logger.info(f"ℹ️ [fetch_and_save_rate] Tasa ya existente en BD para hoy: {rate_decimal}")

        return rate_decimal
    except Exception as e:
        logger.error(f"❌ [fetch_and_save_rate] Error obteniendo tasa {from_currency.code}->{to_currency.code}: {e}")
        return None


def get_exchange_rate_for_date(from_currency, to_currency, target_date):
    """Obtiene tasa histórica (la más reciente <= target_date) o actual si no existe."""
    from app.models.currency import ExchangeRate

    logger.info(f"🔍 [get_exchange_rate_for_date] Buscando tasa histórica {from_currency.code}→{to_currency.code} para fecha {target_date}")
    rate_entry = ExchangeRate.query.filter(
        ExchangeRate.from_currency_id == from_currency.id,
        ExchangeRate.to_currency_id == to_currency.id,
        ExchangeRate.date <= target_date
    ).order_by(ExchangeRate.date.desc()).first()

    if rate_entry:
        logger.info(f"✅ [get_exchange_rate_for_date] Tasa encontrada en BD: {rate_entry.rate} (fecha {rate_entry.date})")
        return rate_entry.rate

    logger.info("ℹ️ [get_exchange_rate_for_date] No hay tasa histórica, intentando obtener actual...")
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

    logger.info(f"🔄 [convert_amount] INICIO: Convirtiendo {amount} {from_currency.code} → {to_currency.code}")

    if amount is None or from_currency is None or to_currency is None:
        logger.warning("⚠️ [convert_amount] Parámetros inválidos para conversión")
        logger.warning(f"   amount={amount}, from_currency={from_currency}, to_currency={to_currency}")
        return amount

    if not isinstance(amount, Decimal):
        try:
            amount = Decimal(str(amount))
            logger.info(f"✅ [convert_amount] Amount convertido a Decimal: {amount}")
        except Exception as e:
            logger.error(f"❌ [convert_amount] Error convirtiendo amount a Decimal: {e}")
            return amount

    if from_currency.id == to_currency.id:
        logger.info("ℹ️ [convert_amount] Misma moneda, no se convierte")
        return amount

    # Buscar tasa en BD
    logger.info(f"🔍 [convert_amount] Buscando tasa en BD para {from_currency.code}→{to_currency.code}")
    query = ExchangeRate.query.filter_by(
        from_currency_id=from_currency.id,
        to_currency_id=to_currency.id
    )
    if rate_date:
        if isinstance(rate_date, datetime):
            rate_date = rate_date.date()
        query = query.filter(ExchangeRate.date <= rate_date)
        logger.info(f"📅 [convert_amount] Filtrando por fecha <= {rate_date}")

    rate_entry = query.order_by(ExchangeRate.date.desc()).first()

    if not rate_entry:
        logger.info("ℹ️ [convert_amount] No hay tasa en BD. Obteniendo de forex-python...")
        rate_val = fetch_and_save_rate(from_currency, to_currency, rate_date)
        if rate_val:
            rate = rate_val
            logger.info(f"✅ [convert_amount] Tasa obtenida de forex-python: {rate}")
        else:
            # Buscar inversa
            logger.info(f"🔍 [convert_amount] Buscando tasa inversa {to_currency.code}→{from_currency.code}")
            inv_query = ExchangeRate.query.filter_by(
                from_currency_id=to_currency.id,
                to_currency_id=from_currency.id
            )
            if rate_date:
                inv_query = inv_query.filter(ExchangeRate.date <= rate_date)
            inv_entry = inv_query.order_by(ExchangeRate.date.desc()).first()
            if inv_entry:
                rate = Decimal(1) / inv_entry.rate
                logger.info(f"✅ [convert_amount] Usando tasa inversa: {rate} (1 / {inv_entry.rate})")
            else:
                logger.warning(f"❌ [convert_amount] No se encontró tasa de cambio de {from_currency.code} a {to_currency.code}")
                logger.warning(f"   No hay tasa directa ni inversa. Retornando monto original.")
                return amount
    else:
        rate = rate_entry.rate
        logger.info(f"✅ [convert_amount] Tasa desde BD: {rate} (fecha {rate_entry.date})")

    # Aplicar conversión
    logger.info(f"🔄 [convert_amount] Aplicando conversión: {amount} * {rate} = {amount * rate}")
    converted = amount * rate
    places = to_currency.decimal_places
    quantize_str = '1.' + '0' * places
    result = converted.quantize(Decimal(quantize_str), rounding=ROUND_HALF_UP)
    logger.info(f"✅ [convert_amount] RESULTADO: {result} {to_currency.code}")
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

    logger.info(f"🔍 [format_amount] INICIO: amount={amount}, currency={currency}")

    if amount is None:
        logger.info("ℹ️ [format_amount] amount es None, retornando ''")
        return ''

    if not isinstance(amount, Decimal):
        try:
            amount = Decimal(str(amount))
            logger.info(f"✅ [format_amount] Amount convertido a Decimal: {amount}")
        except Exception as e:
            logger.error(f"❌ [format_amount] No se pudo convertir {amount} a Decimal: {e}")
            return ''

    # 🔥 FIX: Si el valor es 0 o muy cercano a 0, retornar "0" formateado
    if amount == 0 or abs(amount) < Decimal('0.000000000000001'):
        logger.info("ℹ️ [format_amount] Amount es cero o muy cercano a cero")
        # Obtener la moneda para el símbolo
        if currency is None:
            target_currency = get_user_currency()
            logger.info(f"🔍 [format_amount] target_currency obtenido de get_user_currency(): {target_currency.code if target_currency else 'None'}")
        elif isinstance(currency, str):
            target_currency = Currency.query.filter_by(code=currency).first()
            logger.info(f"🔍 [format_amount] target_currency obtenido por código '{currency}': {target_currency.code if target_currency else 'None'}")
            if not target_currency:
                target_currency = get_user_currency()
                logger.info(f"🔍 [format_amount] fallback a get_user_currency(): {target_currency.code if target_currency else 'None'}")
        elif isinstance(currency, Currency):
            target_currency = currency
            logger.info(f"🔍 [format_amount] target_currency es objeto Currency: {target_currency.code}")
        else:
            target_currency = get_user_currency()
            logger.info(f"🔍 [format_amount] target_currency por defecto: {target_currency.code if target_currency else 'None'}")

        if not target_currency:
            target_currency = get_system_base_currency()
            logger.info(f"🔍 [format_amount] fallback a get_system_base_currency(): {target_currency.code if target_currency else 'None'}")

        result = f"{target_currency.symbol}0"
        logger.info(f"✅ [format_amount] RESULTADO (cero): {result}")
        return result

    # Determinar moneda destino
    logger.info(f"🔍 [format_amount] Determinando moneda destino...")
    if currency is None:
        target_currency = get_user_currency()
        logger.info(f"🔍 [format_amount] currency=None → get_user_currency(): {target_currency.code if target_currency else 'None'}")
    elif isinstance(currency, str):
        target_currency = Currency.query.filter_by(code=currency).first()
        logger.info(f"🔍 [format_amount] currency es string '{currency}' → Currency.query: {target_currency.code if target_currency else 'None'}")
        if not target_currency:
            target_currency = get_user_currency()
            logger.info(f"🔍 [format_amount] fallback a get_user_currency(): {target_currency.code if target_currency else 'None'}")
    elif isinstance(currency, Currency):
        target_currency = currency
        logger.info(f"🔍 [format_amount] currency es Currency: {target_currency.code}")
    else:
        target_currency = get_user_currency()
        logger.info(f"🔍 [format_amount] currency desconocido → get_user_currency(): {target_currency.code if target_currency else 'None'}")

    if not target_currency:
        logger.warning("⚠️ [format_amount] No se pudo determinar moneda destino, usando MXN por defecto")
        target_currency = get_system_base_currency()
        logger.info(f"🔍 [format_amount] fallback a get_system_base_currency(): {target_currency.code if target_currency else 'None'}")

    logger.info(f"✅ [format_amount] Moneda destino: {target_currency.code} (symbol={target_currency.symbol}, decimal_places={target_currency.decimal_places})")

    places = decimal_places if decimal_places is not None else target_currency.decimal_places
    dec_sep = decimal_sep or target_currency.decimal_separator
    thou_sep = thousands_sep or target_currency.thousands_separator

    logger.info(f"🔍 [format_amount] Configuración de formato: places={places}, dec_sep='{dec_sep}', thou_sep='{thou_sep}'")

    quantize_str = '1.' + '0' * places
    amount_rounded = amount.quantize(Decimal(quantize_str), rounding=ROUND_HALF_UP)
    logger.info(f"🔍 [format_amount] amount_rounded: {amount_rounded}")

    integer_part = str(int(amount_rounded))
    fractional_part = f"{amount_rounded % 1:.{places}f}"[2:] if places > 0 else ''

    if thou_sep and thou_sep != 'none':
        integer_part = f"{int(integer_part):,}".replace(',', thou_sep)

    if places > 0:
        formatted = f"{target_currency.symbol}{integer_part}{dec_sep}{fractional_part}"
    else:
        formatted = f"{target_currency.symbol}{integer_part}"

    logger.info(f"✅ [format_amount] RESULTADO: {formatted}")
    return formatted


def format_amount_advanced(amount, currency_code=None, exchange_rate_to_base=None,
                           conversion_mode='original', target_currency=None):
    """
    Formatea un monto según el modo de conversión.
    """
    from app.models.currency import Currency

    logger.info(f"🔍 [format_amount_advanced] INICIO: amount={amount}, currency_code={currency_code}, "
                f"exchange_rate_to_base={exchange_rate_to_base}, conversion_mode={conversion_mode}")

    if amount is None:
        logger.info("ℹ️ [format_amount_advanced] amount es None, retornando ''")
        return ''

    if not isinstance(amount, Decimal):
        amount = Decimal(str(amount))

    # Determinar moneda destino
    if target_currency is None:
        target_currency = get_user_currency()
        logger.info(f"🔍 [format_amount_advanced] target_currency obtenido: {target_currency.code if target_currency else 'None'}")
    elif isinstance(target_currency, str):
        target_currency = Currency.query.filter_by(code=target_currency).first()
        logger.info(f"🔍 [format_amount_advanced] target_currency por string: {target_currency.code if target_currency else 'None'}")

    if not target_currency:
        target_currency = get_system_base_currency()
        logger.info(f"🔍 [format_amount_advanced] fallback a base: {target_currency.code if target_currency else 'None'}")

    # Determinar moneda origen
    if currency_code:
        from_curr = Currency.query.filter_by(code=currency_code).first()
        logger.info(f"🔍 [format_amount_advanced] from_curr por código '{currency_code}': {from_curr.code if from_curr else 'None'}")
        if not from_curr:
            from_curr = get_system_base_currency()
            logger.info(f"🔍 [format_amount_advanced] fallback a base: {from_curr.code if from_curr else 'None'}")
    else:
        from_curr = get_system_base_currency()
        logger.info(f"🔍 [format_amount_advanced] from_curr = base: {from_curr.code if from_curr else 'None'}")

    logger.info(f"📊 [format_amount_advanced] Origen: {from_curr.code}, Destino: {target_currency.code}, Modo: {conversion_mode}")

    # Modo original: mostrar en moneda original sin conversión
    if conversion_mode == 'original' or from_curr.id == target_currency.id:
        logger.info("ℹ️ [format_amount_advanced] Modo ORIGINAL o misma moneda, mostrando en moneda origen")
        return format_amount(amount, currency=from_curr)

    # Modo histórico: usar tasa guardada
    if conversion_mode == 'historical' and exchange_rate_to_base and exchange_rate_to_base != 1:
        logger.info(f"📊 [format_amount_advanced] Modo HISTORICAL: usando exchange_rate_to_base={exchange_rate_to_base}")
        base_currency = get_system_base_currency()
        amount_in_base = amount * Decimal(str(exchange_rate_to_base))
        logger.info(f"🔍 [format_amount_advanced] amount_in_base: {amount_in_base}")
        if base_currency.id == target_currency.id:
            return format_amount(amount_in_base, currency=target_currency)
        converted = convert_amount(amount_in_base, base_currency, target_currency)
        return format_amount(converted, currency=target_currency)

    # Modo actual (current): convertir directamente con tasa actual
    if conversion_mode == 'current':
        logger.info("📊 [format_amount_advanced] Modo CURRENT: convirtiendo con tasa actual")
        converted = convert_amount(amount, from_curr, target_currency)
        return format_amount(converted, currency=target_currency)

    # Fallback
    logger.info("ℹ️ [format_amount_advanced] Modo desconocido, fallback a formato sin conversión")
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

    logger.info(f"🔍 [format_amount_for_user] ========== INICIO ==========")
    logger.info(f"🔍 [format_amount_for_user] amount={amount}, from_currency_code={from_currency_code}, user_currency={user_currency}")

    if amount is None:
        logger.info("ℹ️ [format_amount_for_user] amount es None, retornando 'N/A'")
        return 'N/A'

    # Si amount es 0, formatear como "0" en la moneda del usuario
    if amount == 0:
        logger.info("ℹ️ [format_amount_for_user] amount es 0")
        if user_currency is None:
            user_currency = get_user_currency()
            logger.info(f"🔍 [format_amount_for_user] user_currency obtenido: {user_currency.code if user_currency else 'None'}")
        return format_amount(Decimal('0'), currency=user_currency)

    if not isinstance(amount, Decimal):
        try:
            amount = Decimal(str(amount))
            logger.info(f"✅ [format_amount_for_user] amount convertido a Decimal: {amount}")
        except Exception as e:
            logger.error(f"❌ [format_amount_for_user] No se pudo convertir {amount} a Decimal: {e}")
            return 'N/A'

    # Obtener moneda del usuario
    if user_currency is None:
        user_currency = get_user_currency()
        logger.info(f"🔍 [format_amount_for_user] user_currency obtenido de get_user_currency(): {user_currency.code if user_currency else 'None'}")
    else:
        logger.info(f"🔍 [format_amount_for_user] user_currency proporcionado: {user_currency.code if hasattr(user_currency, 'code') else user_currency}")

    # Si no hay moneda original, usar la moneda base
    if from_currency_code is None:
        base = get_system_base_currency()
        if base:
            from_currency_code = base.code
            logger.info(f"🔍 [format_amount_for_user] from_currency_code = base: {from_currency_code}")
        else:
            from_currency_code = 'MXN'
            logger.info(f"🔍 [format_amount_for_user] from_currency_code = 'MXN' (default)")

    # Obtener objeto Currency para la moneda original
    logger.info(f"🔍 [format_amount_for_user] Buscando Currency para código: {from_currency_code}")
    from_currency = Currency.query.filter_by(code=from_currency_code).first()
    if not from_currency:
        from_currency = get_system_base_currency()
        logger.info(f"🔍 [format_amount_for_user] from_currency fallback a base: {from_currency.code if from_currency else 'None'}")
    else:
        logger.info(f"✅ [format_amount_for_user] from_currency encontrado: {from_currency.code} (id={from_currency.id})")

    logger.info(f"📊 [format_amount_for_user] from_currency: {from_currency.code}, user_currency: {user_currency.code}")

    # Si la moneda original es la misma que la del usuario, solo formatear
    if from_currency.id == user_currency.id:
        logger.info("ℹ️ [format_amount_for_user] Misma moneda, solo formateando")
        result = format_amount(amount, currency=user_currency)
        logger.info(f"✅ [format_amount_for_user] RESULTADO (sin conversión): {result}")
        return result

    # Convertir a la moneda del usuario
    logger.info(f"🔄 [format_amount_for_user] Intentando conversión: {amount} {from_currency.code} → {user_currency.code}")
    try:
        converted = convert_amount(amount, from_currency, user_currency)
        logger.info(f"✅ [format_amount_for_user] Conversión exitosa: {converted} {user_currency.code}")
        result = format_amount(converted, currency=user_currency)
        logger.info(f"✅ [format_amount_for_user] RESULTADO FINAL: {result}")
        return result
    except Exception as e:
        logger.error(f"❌ [format_amount_for_user] Error convirtiendo {amount} de {from_currency_code} a {user_currency.code}: {e}")
        logger.error(f"❌ [format_amount_for_user] EXCEPCIÓN DETALLADA: {repr(e)}")
        # Fallback: mostrar en moneda original
        logger.info(f"ℹ️ [format_amount_for_user] Fallback: mostrando en moneda original ({from_currency.code})")
        result = format_amount(amount, currency=from_currency)
        logger.info(f"✅ [format_amount_for_user] RESULTADO (fallback): {result}")
        return result


# ============================================
# FUNCIONES ADICIONALES
# ============================================

def get_currency_symbol(code):
    """Retorna el símbolo de una moneda por su código ISO."""
    from app.models.currency import Currency

    logger.info(f"🔍 [get_currency_symbol] Buscando símbolo para: {code}")

    if FOREX_AVAILABLE and cc:
        symbol = cc.get_symbol(code)
        if symbol:
            logger.info(f"✅ [get_currency_symbol] Símbolo de forex-python: {symbol}")
            return symbol

    currency = Currency.query.filter_by(code=code).first()
    if currency:
        logger.info(f"✅ [get_currency_symbol] Símbolo de BD: {currency.symbol}")
        return currency.symbol
    else:
        logger.warning(f"⚠️ [get_currency_symbol] No se encontró símbolo para {code}, retornando código")
        return code


def check_rates_availability(from_currency, to_currency):
    """Verifica si existe tasa de cambio entre dos monedas."""
    from app.models.currency import ExchangeRate

    logger.info(f"🔍 [check_rates_availability] Verificando tasa {from_currency.code}→{to_currency.code}")

    rate = ExchangeRate.query.filter_by(
        from_currency_id=from_currency.id,
        to_currency_id=to_currency.id
    ).order_by(ExchangeRate.date.desc()).first()

    if rate:
        logger.info(f"✅ [check_rates_availability] Tasa encontrada: {rate.rate} (fecha {rate.date})")
        return True, None

    if FOREX_AVAILABLE:
        logger.info(f"✅ [check_rates_availability] forex-python disponible, se puede obtener tasa")
        return True, None

    logger.warning(f"❌ [check_rates_availability] No hay tasa disponible para {from_currency.code} → {to_currency.code}")
    return False, f"No hay tasa disponible para {from_currency.code} → {to_currency.code}"


def has_pending_rates():
    """Verifica si hay tasas de cambio pendientes de actualizar."""
    # Por implementar según necesidades
    pass


def update_all_exchange_rates():
    """Actualiza todas las tasas de cambio usando forex-python."""
    from app.models.currency import Currency

    logger.info("🔄 [update_all_exchange_rates] Iniciando actualización de todas las tasas...")

    if not FOREX_AVAILABLE:
        logger.error("❌ [update_all_exchange_rates] forex-python no disponible.")
        return

    currencies = Currency.query.filter_by(is_active=True).all()
    if len(currencies) < 2:
        logger.warning("⚠️ [update_all_exchange_rates] No hay suficientes monedas activas para actualizar tasas.")
        return

    base = get_system_base_currency()
    today = date.today()
    logger.info(f"📊 [update_all_exchange_rates] Moneda base: {base.code}, Fecha: {today}")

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

    logger.info("✅ [update_all_exchange_rates] Actualización completada.")


def get_currency_info(code):
    """Retorna información detallada de una moneda."""
    from app.models.currency import Currency

    logger.info(f"🔍 [get_currency_info] Obteniendo info para: {code}")

    currency = Currency.query.filter_by(code=code).first()
    if not currency:
        logger.warning(f"⚠️ [get_currency_info] No se encontró moneda {code}")
        return None

    symbol = currency.symbol
    if FOREX_AVAILABLE and cc:
        fx_symbol = cc.get_symbol(code)
        if fx_symbol:
            symbol = fx_symbol
            logger.info(f"✅ [get_currency_info] Símbolo de forex-python: {symbol}")

    info = {
        'code': currency.code,
        'name': currency.name,
        'symbol': symbol,
        'decimal_places': currency.decimal_places,
        'decimal_separator': currency.decimal_separator,
        'thousands_separator': currency.thousands_separator
    }
    logger.info(f"✅ [get_currency_info] Info: {info}")
    return info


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

    logger.info(f"🔍 [get_currency_choices] include_empty={include_empty}, include_inactive={include_inactive}")

    query = Currency.query
    if not include_inactive:
        query = query.filter_by(is_active=True)

    currencies = query.order_by(Currency.code).all()
    logger.info(f"🔍 [get_currency_choices] Monedas encontradas: {[c.code for c in currencies]}")

    choices = []
    if include_empty:
        choices.append(('', '-- Sin moneda --'))

    for c in currencies:
        display = f"{c.symbol} {c.code} - {c.name}"
        choices.append((c.code, display))

    logger.info(f"✅ [get_currency_choices] Opciones generadas: {choices}")
    return choices