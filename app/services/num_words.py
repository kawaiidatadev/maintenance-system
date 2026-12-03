"""Cantidades en letras, en español («cuarenta y cinco mil doscientos pesos 50/100 M.N.»).

Lo mismo hace ``static/js/money.js`` en el navegador mientras se captura; aquí sirve para reportes y PDF.
"""
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

_UNITS = ('cero', 'uno', 'dos', 'tres', 'cuatro', 'cinco', 'seis', 'siete', 'ocho', 'nueve', 'diez', 'once', 'doce', 'trece',
          'catorce', 'quince', 'dieciséis', 'diecisiete', 'dieciocho', 'diecinueve', 'veinte', 'veintiuno', 'veintidós',
          'veintitrés', 'veinticuatro', 'veinticinco', 'veintiséis', 'veintisiete', 'veintiocho', 'veintinueve')
_TENS = ('', '', 'veinte', 'treinta', 'cuarenta', 'cincuenta', 'sesenta', 'setenta', 'ochenta', 'noventa')
_HUNDREDS = ('', 'ciento', 'doscientos', 'trescientos', 'cuatrocientos', 'quinientos', 'seiscientos', 'setecientos',
             'ochocientos', 'novecientos')
CURRENCIES = {'MXN': ('peso', 'pesos', 'M.N.'), 'USD': ('dólar', 'dólares', 'USD'), 'EUR': ('euro', 'euros', 'EUR'),
              'CAD': ('dólar canadiense', 'dólares canadienses', 'CAD'), 'GBP': ('libra', 'libras', 'GBP'),
              'JPY': ('yen', 'yenes', 'JPY')}


def _below_thousand(n):
    if n == 0:
        return ''
    if n == 100:
        return 'cien'
    h, rest = divmod(n, 100)
    parts = [_HUNDREDS[h]] if h else []
    if rest:
        if rest < 30:
            parts.append(_UNITS[rest])
        else:
            t, u = divmod(rest, 10)
            parts.append(_TENS[t] + (f' y {_UNITS[u]}' if u else ''))
    return ' '.join(parts)


def integer_words(n):
    n = int(abs(n))
    if n == 0:
        return 'cero'
    out = []
    for value, singular, plural in ((10 ** 12, 'un billón', 'billones'), (10 ** 6, 'un millón', 'millones')):
        q, n = divmod(n, value)
        if q:
            out.append(singular if q == 1 else f'{integer_words(q)} {plural}')
    q, n = divmod(n, 1000)
    if q:
        out.append('mil' if q == 1 else f'{_below_thousand(q)} mil')
    if n:
        out.append(_below_thousand(n))
    text = ' '.join(out)
    return text.replace('veintiuno mil', 'veintiún mil').replace('uno mil', 'un mil')


def amount_words(value, currency=None):
    """«mil doscientos pesos 50/100 M.N.»; sin moneda: «mil doscientos punto cincuenta»."""
    try:
        d = Decimal(str(value)).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
    except (InvalidOperation, ValueError, TypeError):
        return ''
    sign = 'menos ' if d < 0 else ''
    d = abs(d)
    whole, cents = int(d), int((d - int(d)) * 100)
    words = integer_words(whole)
    if currency:
        singular, plural, suffix = CURRENCIES.get(str(currency).upper(), (str(currency).upper(), str(currency).upper(), ''))
        noun = singular if whole == 1 else plural
        if words.endswith('veintiuno'):
            words = words[:-len('veintiuno')] + 'veintiún'     # «veintiún pesos»
        elif words.endswith('uno'):
            words = words[:-1]                                 # «un peso», «treinta y un pesos»
        if whole and whole % 1_000_000 == 0:
            noun = 'de ' + noun
        return f'{sign}{words} {noun} {cents:02d}/100 {suffix}'.strip()
    return f'{sign}{words}' + (f' punto {integer_words(cents)}' if cents else '')


def quantity_words(value, unit=None):
    """Cantidad (no dinero) en letras: «doce piezas», «tres punto cinco litros»."""
    try:
        d = Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError):
        return ''
    whole = int(abs(d))
    frac = abs(d) - whole
    text = ('menos ' if d < 0 else '') + integer_words(whole)
    if frac:
        digits = str(frac.normalize()).split('.')[-1][:3]
        text += ' punto ' + ' '.join(integer_words(int(c)) for c in digits) if digits.startswith('0') else f' punto {integer_words(int(digits))}'
    return f'{text} {unit}'.strip() if unit else text
