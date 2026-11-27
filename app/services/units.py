"""Unidades de medida: catálogo base, traducción de lo escrito a la unidad oficial y regla de foto en mediciones."""
from app import db
from app.core.catalogs import fold

# (código, nombre, magnitud, ¿medición?, alias)
STANDARD = [
    ('pza', 'Pieza', 'conteo', False, 'pieza,piezas,pz,pzs,pza.,pzas,pc,pcs,pieces,piece,unidad,unidades,u,un,ud,uds,ea,each,pct,pcta'),
    ('par', 'Par', 'conteo', False, 'pares,pair'),
    ('jgo', 'Juego', 'conteo', False, 'juego,juegos,kit,kits,set,sets'),
    ('caja', 'Caja', 'conteo', False, 'cajas,box,cja'),
    ('paq', 'Paquete', 'conteo', False, 'paquete,paquetes,pack,pqt'),
    ('rollo', 'Rollo', 'conteo', False, 'rollos,roll'),
    ('cubeta', 'Cubeta', 'conteo', False, 'cubetas,cub,bucket'),
    ('tambo', 'Tambor', 'conteo', False, 'tambor,tambores,tambos,drum'),
    ('cart', 'Cartucho', 'conteo', False, 'cartucho,cartuchos'),
    ('mm', 'Milímetro', 'longitud', True, 'milimetro,milimetros,mm.'),
    ('cm', 'Centímetro', 'longitud', True, 'centimetro,centimetros,cm.'),
    ('m', 'Metro', 'longitud', False, 'metro,metros,mt,mts,m.,metro lineal,metros lineales'),
    ('in', 'Pulgada', 'longitud', True, 'pulgada,pulgadas,pulg,"'),
    ('µm', 'Micrómetro', 'longitud', True, 'micra,micras,micrometro,micrometros,um'),
    ('m²', 'Metro cuadrado', 'area', False, 'm2,metro cuadrado,metros cuadrados'),
    ('g', 'Gramo', 'masa', False, 'gramo,gramos,gr,grs'),
    ('kg', 'Kilogramo', 'masa', False, 'kilo,kilos,kilogramo,kilogramos,kgs,kg.'),
    ('t', 'Tonelada', 'masa', False, 'tonelada,toneladas,ton'),
    ('mL', 'Mililitro', 'volumen', False, 'mililitro,mililitros,ml.,cc'),
    ('L', 'Litro', 'volumen', False, 'litro,litros,lt,lts,l.'),
    ('gal', 'Galón', 'volumen', False, 'galon,galones,gl'),
    ('m³', 'Metro cúbico', 'volumen', False, 'm3,metro cubico,metros cubicos'),
    ('s', 'Segundo', 'tiempo', False, 'segundo,segundos,seg'),
    ('min', 'Minuto', 'tiempo', False, 'minuto,minutos'),
    ('h', 'Hora', 'tiempo', False, 'hora,horas,hr,hrs'),
    ('d', 'Día', 'tiempo', False, 'dia,dias'),
    ('°C', 'Grado Celsius', 'temperatura', True, 'c,celsius,grados,grados c,°c,oc,gc'),
    ('°F', 'Grado Fahrenheit', 'temperatura', True, 'f,fahrenheit,°f,of'),
    ('bar', 'Bar', 'presion', True, 'bares'),
    ('psi', 'Libra por pulgada cuadrada', 'presion', True, 'lb/in2,psig,libras'),
    ('kPa', 'Kilopascal', 'presion', True, 'kilopascal,kpa'),
    ('MPa', 'Megapascal', 'presion', True, 'megapascal,mpa'),
    ('V', 'Volt', 'electrica', True, 'volt,volts,voltio,voltios,vac,vdc'),
    ('A', 'Ampere', 'electrica', True, 'ampere,amperes,amper,amperio,amperios,amp,amps'),
    ('mA', 'Miliampere', 'electrica', True, 'miliampere,miliamperes,miliamper'),
    ('Ω', 'Ohm', 'electrica', True, 'ohm,ohms,ohmio,ohmios'),
    ('MΩ', 'Megaohm', 'electrica', True, 'megaohm,megaohms,megohm,mohm'),
    ('Hz', 'Hertz', 'electrica', True, 'hertz,hercio,hercios'),
    ('W', 'Watt', 'potencia', True, 'watt,watts,vatio,vatios'),
    ('kW', 'Kilowatt', 'potencia', True, 'kilowatt,kilowatts,kilovatio'),
    ('kWh', 'Kilowatt hora', 'potencia', True, 'kilowatt hora,kw-h,kw h'),
    ('HP', 'Caballo de fuerza', 'potencia', False, 'hp,caballos,caballo de fuerza'),
    ('rpm', 'Revoluciones por minuto', 'velocidad', True, 'r.p.m.,rev/min,revoluciones'),
    ('m/s', 'Metro por segundo', 'velocidad', True, 'metros por segundo'),
    ('mm/s', 'Milímetro por segundo (vibración)', 'vibracion', True, 'mm/s rms,mm/seg'),
    ('g (vib)', 'Aceleración en g', 'vibracion', True, 'g rms,gs'),
    ('L/min', 'Litro por minuto', 'flujo', True, 'lpm,litros por minuto'),
    ('m³/h', 'Metro cúbico por hora', 'flujo', True, 'm3/h'),
    ('N·m', 'Newton metro', 'par', True, 'nm,n.m,newton metro'),
    ('N', 'Newton', 'fuerza', True, 'newton,newtons'),
    ('kgf', 'Kilogramo fuerza', 'fuerza', True, 'kg-f,kilogramo fuerza'),
    ('lb·ft', 'Libra pie', 'par', True, 'lbft,lb-ft,lb ft'),
    ('%', 'Porcentaje', 'porcentaje', True, 'porciento,por ciento'),
    ('dB', 'Decibel', 'otra', True, 'decibel,decibeles,db'),
    ('lx', 'Lux', 'otra', True, 'lux,luxes'),
    ('pH', 'pH', 'otra', True, 'ph'),
]

PHOTO_SETTING = 'measurement.photo_required'


def seed_units():
    """Siembra idempotente: agrega las unidades base que falten (no toca las que el usuario editó)."""
    from app.models.unit import UnitOfMeasure
    existing = {u.code for u in UnitOfMeasure.query.all()}
    added = 0
    for code, name, magnitude, measurement, aliases in STANDARD:
        if code in existing:
            continue
        db.session.add(UnitOfMeasure(code=code, name=name, magnitude=magnitude, is_measurement=measurement,
                                     aliases=aliases, is_system=True))
        added += 1
    if added:
        db.session.commit()
    return added


def _index():
    from app.models.unit import UnitOfMeasure
    idx = {}
    for u in UnitOfMeasure.query.filter_by(is_active=True):
        for text in [u.code, u.name] + u.alias_list():
            idx.setdefault(fold(text), u)
        idx[u.code] = u          # el código exacto siempre gana (m vs M, g vs G)
    return idx


def find(text):
    """Unidad oficial para lo que el usuario escribió, o None si no se reconoce."""
    if not text:
        return None
    try:
        idx = _index()
    except Exception:        # noqa: BLE001 - tabla aún no creada
        db.session.rollback()
        return None
    raw = ' '.join(str(text).split())
    return idx.get(raw) or idx.get(fold(raw)) or idx.get(fold(raw).rstrip('s'))


def canonical(text):
    """Escritura oficial de la unidad («PZAS» → «pza»). Si no se reconoce se deja como se escribió."""
    unit = find(text)
    return unit.code if unit else (' '.join(str(text).split()) if text else text)


def choices(measurement_only=False):
    from app.models.unit import UnitOfMeasure
    try:
        q = UnitOfMeasure.query.filter_by(is_active=True)
        if measurement_only:
            q = q.filter_by(is_measurement=True)
        return q.order_by(UnitOfMeasure.magnitude, UnitOfMeasure.name).all()
    except Exception:        # noqa: BLE001
        db.session.rollback()
        return []


def photo_required(activity):
    """¿Esta actividad exige foto para darla por terminada? Sólo las de medición, si la regla general está activa
    y la actividad no la tiene desactivada (las dos cosas sólo las cambia un administrador)."""
    from app.core.settings_schema import cfg
    unit = getattr(activity, 'measure_unit', None)
    if unit is None or not unit.is_measurement:
        return False
    if not cfg(PHOTO_SETTING):
        return False
    return activity.photo_required is not False


def out_of_range(activity, value):
    try:
        number = float(str(value).replace(',', '.'))
    except (TypeError, ValueError):
        return None
    low, high = activity.measure_min, activity.measure_max
    return (low is not None and number < low) or (high is not None and number > high)


def records_to_standardize():
    """[(texto actual, unidad oficial, veces)] de refacciones cuya unidad está escrita distinto a la oficial."""
    from app.blueprints.spare_parts.models import SparePart
    out = []
    for text, n in db.session.query(SparePart.unit, db.func.count()).filter(SparePart.unit.isnot(None)).group_by(SparePart.unit):
        unit = find(text)
        if unit and unit.code != text:
            out.append((text, unit, n))
        elif not unit and text:
            out.append((text, None, n))
    return sorted(out, key=lambda r: (r[1] is None, fold(r[0])))


def standardize_records(user):
    """Cambia las unidades reconocidas de las refacciones a su escritura oficial (con respaldo previo)."""
    from app.blueprints.spare_parts.models import SparePart
    from app.core import backup
    from app.core.access import audit
    pending = [(text, unit) for text, unit, _ in records_to_standardize() if unit]
    if not pending:
        return 0, None
    name = backup.create_backup('pre-unidades', user, include_files=False, notes='Antes de estandarizar unidades de medida')
    changed = 0
    for text, unit in pending:
        changed += SparePart.query.filter(SparePart.unit == text).update({'unit': unit.code}, synchronize_session=False)
    db.session.commit()
    audit('units', 'Unidades estandarizadas', f'{changed} refacción(es); respaldo {name}', user)
    return changed, name
