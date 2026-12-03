"""Catálogo de datos técnicos (potencia, voltaje de operación, presión, capacidad…).

Justificación: los datos técnicos del equipo eran texto libre («Otro dato»), así que el mismo dato se escribía de
muchas formas y no se podía filtrar ni comparar. El catálogo fija el nombre, la unidad y la naturaleza del dato:

* texto   — un valor libre (marca del variador, tipo de refrigerante)
* numero  — un valor con unidad (15 kW)
* rango   — un mínimo y un máximo con unidad (voltaje de operación 380–460 V); sirve para mediciones con límites.

Los valores se guardan en ``Equipment.specs`` (JSON): texto y número como cadena; rango como {"min", "max", "unit"}.
"""
from datetime import datetime

from app import db

KINDS = (('texto', 'Texto'), ('numero', 'Número con unidad'), ('rango', 'Rango mínimo – máximo'))
KIND_LABELS = dict(KINDS)


class TechSpec(db.Model):
    __tablename__ = 'tech_specs'

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(60), unique=True, nullable=False)
    kind = db.Column(db.String(10), nullable=False, default='texto')
    unit = db.Column(db.String(20))
    category = db.Column(db.String(60))          # tipo de equipo al que aplica (vacío = todos)
    description = db.Column(db.String(200))
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    @property
    def kind_label(self):
        return KIND_LABELS.get(self.kind, self.kind)


def spec_text(value):
    """Texto legible de un valor de ``Equipment.specs``."""
    if isinstance(value, dict):
        unit = value.get('unit') or ''

        def n(x):        # 380.0 → «380», 12.5 → «12.5», 1500 → «1,500»
            if isinstance(x, (int, float)):
                return f'{x:,.10g}' if abs(x) >= 1000 else f'{x:g}'
            return x
        lo, hi = n(value.get('min')), n(value.get('max'))
        if lo not in (None, '') and hi not in (None, ''):
            return f'{lo} – {hi} {unit}'.strip()
        if lo not in (None, ''):
            return f'mín. {lo} {unit}'.strip()
        if hi not in (None, ''):
            return f'máx. {hi} {unit}'.strip()
        return ''
    return '' if value is None else str(value)


DEFAULTS = (
    ('Potencia', 'numero', 'kW', ''), ('Voltaje de operación', 'rango', 'V', ''), ('Corriente nominal', 'numero', 'A', ''),
    ('Fases', 'texto', '', ''), ('Frecuencia', 'numero', 'Hz', ''), ('Presión de trabajo', 'rango', 'bar', ''),
    ('Temperatura de operación', 'rango', '°C', ''), ('Capacidad', 'numero', '', ''), ('Velocidad', 'numero', 'rpm', ''),
    ('Peso', 'numero', 'kg', ''), ('Dimensiones', 'texto', '', ''), ('Refrigerante', 'texto', '', ''),
    ('Caudal', 'numero', 'm³/h', ''), ('Grado de protección IP', 'texto', '', ''),
)


def seed_defaults():
    have = {n.lower() for (n,) in db.session.query(TechSpec.name)}
    added = 0
    for name, kind, unit, category in DEFAULTS:
        if name.lower() not in have:
            db.session.add(TechSpec(name=name, kind=kind, unit=unit or None, category=category or None))
            added += 1
    if added:
        db.session.commit()
    return added
