"""Especialidades de mantenimiento: una sola lista para equipos, gamas y personal.

Antes el equipo usaba «Mecánico, Eléctrico, Neumático…» y la gama «mecánica, eléctrica, lubricación…»: una especialidad
agregada en el equipo no aparecía al crear la gama. Ahora las opciones son la unión de:
  * las especialidades base de la gama (``FrequencyGroup.SPECIALTIES``),
  * las que ya tienen los equipos (``Equipment.recommended_specialty``),
  * las agregadas con el botón «+» en cualquiera de los dos formularios.
Las equivalentes («Mecánico» y «mecanica») se muestran una sola vez.
"""
from app import db

EQUIVALENT = {'mecanico': 'mecanica', 'mecanica': 'mecanica', 'electrico': 'electrica', 'electrica': 'electrica',
              'electronico': 'electronica', 'electronica': 'electronica', 'instrumentacion': 'electronica',
              'lubricacion': 'lubricacion', 'inspeccion': 'inspeccion', 'predictivo': 'inspeccion', 'limpieza': 'limpieza',
              'legal': 'legal', 'externa': 'externa', 'contratista': 'externa'}


def _fold(text):
    from app.services.masters import fold
    return fold(text)


def canonical(value):
    """Clave común de una especialidad («Mecánico» → «mecanica»); las nuevas se quedan como se escribieron."""
    key = _fold(value)
    first = key.split(' ')[0] if key else ''
    return EQUIVALENT.get(key) or EQUIVALENT.get(first) or (value or '').strip()


def choices():
    """[(valor, etiqueta)] sin repetir equivalentes."""
    from app.models.equipment import Equipment
    from app.models.frequency_group import FrequencyGroup
    out, seen = [], set()
    for value, label in FrequencyGroup.SPECIALTIES:
        out.append((value, label))
        seen.add(value)
    extra = [v for (v,) in db.session.query(Equipment.recommended_specialty).distinct() if v]
    try:
        from app.core.quickadd import custom_options
        custom = custom_options()
        extra += custom.get('recommended_specialty', []) + custom.get('specialty', [])
    except Exception:   # noqa: BLE001
        pass
    extra += [v for (v,) in db.session.query(FrequencyGroup.specialty).distinct() if v]
    for v in extra:
        key = canonical(v)
        if key in seen:
            continue
        seen.add(key)
        out.append((key, v.strip()))
    return out


def label(value):
    return dict(choices()).get(canonical(value) if value else '', value or '')
