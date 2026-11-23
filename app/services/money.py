"""Manejo de dinero en SAMI: una sola forma de convertir y sumar montos.

Reglas:
* Nunca se inventa una tasa. Si no hay tasa disponible, la conversión queda "sin tasa"
  (``Conversion.ok == False``) y los totales lo reportan aparte; jamás se toma 1:1.
* Búsqueda de tasa para una fecha: directa (<= fecha) → inversa → cruzada vía moneda base →
  la más cercana posterior (marcada como aproximada).
* Montos sin moneda registrada se consideran en la moneda base (datos históricos).
* Un documento con tasa guardada al momento de la transacción (``stored_rate``) usa esa tasa.
"""
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

from flask import g, has_app_context

METHOD_LABELS = {
    'same': 'misma moneda',
    'stored': 'tasa registrada en el documento',
    'direct': 'tasa del día',
    'inverse': 'tasa inversa',
    'cross': 'tasa cruzada vía moneda base',
    'nearest': 'tasa más cercana (aproximada)',
    'missing': 'sin tasa de cambio',
}


def D(value, default=None):
    if value is None or value == '':
        return default
    if isinstance(value, Decimal):
        return value
    try:
        return Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError):
        return default


def _as_date(value):
    if value is None:
        return date.today()
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    try:
        return datetime.strptime(str(value)[:10], '%Y-%m-%d').date()
    except ValueError:
        return date.today()


def _cache():
    if not has_app_context():
        return {}
    return g.setdefault('_sami_rates', {})


def base_code():
    cache = _cache()
    if 'base' not in cache:
        from app.utils.currency_utils import get_system_base_currency
        try:
            base = get_system_base_currency()
        except Exception:
            base = None
        cache['base'] = base.code if base else 'MXN'
    return cache['base']


def _currency_ids():
    cache = _cache()
    if 'ids' not in cache:
        from app.models.currency import Currency
        cache['ids'] = {c.code: c.id for c in Currency.query.all()}
    return cache['ids']


def _lookup(from_id, to_id, on_date, after=False):
    from app.models.currency import ExchangeRate
    query = ExchangeRate.query.filter_by(from_currency_id=from_id, to_currency_id=to_id)
    if after:
        entry = query.filter(ExchangeRate.date >= on_date).order_by(ExchangeRate.date.asc()).first()
    else:
        entry = query.filter(ExchangeRate.date <= on_date).order_by(ExchangeRate.date.desc()).first()
    if entry and D(entry.rate) and D(entry.rate) > 0:
        return D(entry.rate), entry.date
    return None, None


def _pair(from_code, to_code, on_date, after=False):
    """Tasa directa o inversa entre dos monedas."""
    ids = _currency_ids()
    if from_code not in ids or to_code not in ids:
        return None, None, None
    rate, when = _lookup(ids[from_code], ids[to_code], on_date, after)
    if rate:
        return rate, when, 'direct'
    rate, when = _lookup(ids[to_code], ids[from_code], on_date, after)
    if rate:
        return Decimal(1) / rate, when, 'inverse'
    return None, None, None


def find_rate(from_code, to_code, on_date=None):
    """Devuelve (tasa, fecha_tasa, método). Tasa None si no hay forma de convertir."""
    from_code, to_code = (from_code or base_code()).upper(), (to_code or base_code()).upper()
    if from_code == to_code:
        return Decimal(1), None, 'same'
    on_date = _as_date(on_date)
    key = ('rate', from_code, to_code, on_date)
    cache = _cache()
    if key in cache:
        return cache[key]
    result = None
    for after in (False, True):
        rate, when, method = _pair(from_code, to_code, on_date, after)
        if rate:
            result = (rate, when, 'nearest' if after else method)
            break
        base = base_code()
        if base not in (from_code, to_code):
            r1, d1, _ = _pair(from_code, base, on_date, after)
            r2, d2, _ = _pair(base, to_code, on_date, after)
            if r1 and r2:
                result = (r1 * r2, min(d for d in (d1, d2) if d), 'nearest' if after else 'cross')
                break
    if result is None:
        result = (None, None, 'missing')
    cache[key] = result
    return result


@dataclass
class Conversion:
    original: Decimal
    from_code: str
    to_code: str
    amount: Decimal = None
    rate: Decimal = None
    rate_date: date = None
    method: str = 'missing'

    @property
    def ok(self):
        return self.amount is not None

    @property
    def approximate(self):
        return self.method == 'nearest'

    @property
    def label(self):
        return METHOD_LABELS.get(self.method, self.method)


def _quantize(value, places=2):
    return value.quantize(Decimal(1).scaleb(-places), rounding=ROUND_HALF_UP)


def convert(amount, from_code=None, to_code=None, on_date=None, stored_rate=None):
    """Convierte ``amount`` de ``from_code`` a ``to_code`` (por defecto, moneda base)."""
    value = D(amount, Decimal(0))
    base = base_code()
    from_code = (from_code or base).upper()
    to_code = (to_code or base).upper()
    conv = Conversion(original=value, from_code=from_code, to_code=to_code)
    stored = D(stored_rate)
    # Tasa guardada al momento de la transacción (sólo válida hacia la moneda base).
    # Una tasa 1 para una moneda distinta a la base es el valor ficticio histórico: se ignora.
    if stored and stored > 0 and to_code == base and from_code != base and stored != 1:
        conv.amount, conv.rate, conv.method = _quantize(value * stored), stored, 'stored'
        return conv
    rate, when, method = find_rate(from_code, to_code, on_date)
    conv.method, conv.rate_date = method, when
    if rate is not None:
        conv.rate = rate
        conv.amount = _quantize(value * rate)
    return conv


def to_base(amount, from_code=None, on_date=None, stored_rate=None):
    return convert(amount, from_code, base_code(), on_date, stored_rate)


@dataclass
class Total:
    """Suma en una moneda destino, con el detalle de lo que no se pudo convertir."""
    currency: str
    amount: Decimal = field(default_factory=lambda: Decimal(0))
    count: int = 0
    missing: list = field(default_factory=list)       # [(monto, moneda, referencia)]
    approximate: int = 0

    def add(self, conv, reference=''):
        if conv.ok:
            self.amount += conv.amount
            self.count += 1
            if conv.approximate:
                self.approximate += 1
        elif conv.original:
            self.missing.append((conv.original, conv.from_code, reference))
        return conv

    @property
    def complete(self):
        return not self.missing

    def missing_by_currency(self):
        result = {}
        for value, code, _ in self.missing:
            result[code] = result.get(code, Decimal(0)) + value
        return result

    def note(self):
        parts = []
        if self.missing:
            pending = ', '.join(f'{fmt(v, c)}' for c, v in self.missing_by_currency().items())
            parts.append(f'sin convertir (falta tasa): {pending}')
        if self.approximate:
            parts.append(f'{self.approximate} con tasa aproximada')
        return '; '.join(parts)


def fmt(amount, code=None):
    """Formato con símbolo de la moneda (ej. US$1,250.00)."""
    from app.utils.currency_utils import format_amount
    if amount is None:
        return '—'
    try:
        return format_amount(D(amount), currency=(code or base_code()))
    except Exception:
        return f'{D(amount, Decimal(0)):,.2f} {code or base_code()}'


def fmt_conversion(conv, show_original=True):
    """'$18,500.00 MXN (US$1,000.00 · tasa 18.5000)' o 'US$1,000.00 (sin tasa)'."""
    if not conv.ok:
        return f'{fmt(conv.original, conv.from_code)} (sin tasa a {conv.to_code})'
    if conv.method == 'same' or not show_original:
        return fmt(conv.amount, conv.to_code)
    extra = '≈ ' if conv.approximate else ''
    return f'{extra}{fmt(conv.amount, conv.to_code)} ({fmt(conv.original, conv.from_code)} · tasa {conv.rate:.4f})'
