"""Catálogos configurables del módulo de Paros de línea (v2.21).

* **Causas del paro**: cada empresa decide su lista. Las causas marcadas «de mantenimiento» piden el detonante
  (equipo, componente, herramienta, refacción, OT o aviso) y generan el aviso a mantenimiento; las demás (falta de
  material de producción, calidad, operación, causas externas) sólo quedan registradas para el análisis de paros.
* **Puestos (jerarquía)**: los nombres, el orden y el escalamiento por tiempo son de cada empresa (p. ej. «Jefe de
  turno», dos niveles de supervisión, «Gerente de planta»). Cada puesto se apoya en una *función base* que define
  lo que puede hacer en el módulo (iniciar, confirmar, confirmación oficial, configurar, sólo ver), así que las
  reglas del flujo no cambian aunque cambien los nombres.
"""
from datetime import datetime

from app import db

# Funciones base del módulo (lo que el puesto puede hacer). Los nombres visibles los pone cada empresa.
FUNCTIONS = {
    'line_leader': 'Inicia paros en sus áreas y les da seguimiento',
    'supervisor': 'Confirma o descarta los paros de sus áreas',
    'manager': 'Confirmación oficial y escalamientos; ve todas las áreas',
    'admin': 'Todo lo anterior y la configuración del módulo',
    'viewer': 'Sólo consulta',
}

# Qué se puede elegir como detonante de un paro
TRIGGER_KINDS = {
    'equipment': ('Máquina / equipo', 'fa-cogs'),
    'component': ('Componente de una máquina', 'fa-puzzle-piece'),
    'tool': ('Herramienta / herramental', 'fa-wrench'),
    'spare_part': ('Refacción o material de mantenimiento', 'fa-box-open'),
    'work_order': ('OT de mantenimiento ya abierta', 'fa-clipboard-list'),
    'incident': ('Aviso ya reportado', 'fa-bell'),
}

MACHINE_STATES = {
    'detenida': 'La máquina está detenida: espera a mantenimiento',
    'con_falla': 'La máquina trabaja con falla o a menor velocidad',
}

DEFAULT_CAUSES = [
    # key, nombre, ¿mantenimiento?, detonantes permitidos, descripción
    ('falla_equipo', 'Falla o daño de la máquina', True, 'equipment,component,work_order,incident',
     'La máquina se detuvo, se dañó o falló y espera a que mantenimiento la atienda.'),
    ('falla_componente', 'Falla de un componente', True, 'component,equipment,work_order,incident',
     'Falló una parte de la máquina (motor, sensor, banda, cilindro…).'),
    ('herramienta', 'Herramienta o herramental dañado', True, 'tool,work_order,incident',
     'El herramental, molde o herramienta que usa la línea está dañado.'),
    ('refaccion', 'Falta refacción de mantenimiento', True, 'spare_part,equipment,work_order',
     'La reparación espera una refacción o material de mantenimiento.'),
    ('servicios', 'Falla de servicios (energía, aire, agua, vapor)', True, 'equipment,work_order,incident',
     'Falta energía eléctrica, aire comprimido, agua o vapor por una falla de instalaciones.'),
    ('falta_material', 'Falta de material de producción', False, '',
     'No hay materia prima o componentes de producción en el almacén.'),
    ('calidad', 'Problema de calidad del producto', False, '',
     'Se detuvo para contener o revisar producto no conforme.'),
    ('operacion', 'Causa operativa', False, '',
     'Cambio de modelo, falta de personal, ajuste del proceso, junta de arranque.'),
    ('externo', 'Causa externa', False, '',
     'Proveedor, cliente, clima u otra causa ajena a la planta.'),
    ('otro', 'Otro motivo', False, '', 'Explícalo en el comentario.'),
]

DEFAULT_POSITIONS = [
    # key, nombre, función base, nivel, escalar a los N minutos
    ('line_leader', 'Líder de línea', 'line_leader', 10, None),
    ('supervisor', 'Supervisor', 'supervisor', 20, None),
    ('manager', 'Gerente', 'manager', 30, None),
    ('admin', 'Administrador del módulo', 'admin', 40, None),
    ('viewer', 'Consulta', 'viewer', 0, None),
]


class LineStopCause(db.Model):
    __tablename__ = 'line_stop_causes'

    id = db.Column(db.Integer, primary_key=True)
    key = db.Column(db.String(40), unique=True, nullable=False)
    name = db.Column(db.String(80), nullable=False)
    description = db.Column(db.String(200))
    is_maintenance = db.Column(db.Boolean, default=False, nullable=False)
    trigger_kinds = db.Column(db.String(120), default='')
    needs_trigger = db.Column(db.Boolean, default=False, nullable=False)
    sort_order = db.Column(db.Integer, default=0)
    is_active = db.Column(db.Boolean, default=True, nullable=False)
    is_system = db.Column(db.Boolean, default=False, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    @property
    def kinds(self):
        return [k for k in (self.trigger_kinds or '').split(',') if k in TRIGGER_KINDS]


class LineStopPosition(db.Model):
    __tablename__ = 'line_stop_positions'

    id = db.Column(db.Integer, primary_key=True)
    key = db.Column(db.String(40), unique=True, nullable=False)
    name = db.Column(db.String(80), nullable=False)
    description = db.Column(db.String(200))
    function = db.Column(db.String(20), nullable=False, default='line_leader')
    level = db.Column(db.Integer, default=10, nullable=False)
    escalate_minutes = db.Column(db.Integer)       # avisar a este puesto si el paro sigue abierto tras N minutos
    is_active = db.Column(db.Boolean, default=True, nullable=False)
    is_system = db.Column(db.Boolean, default=False, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    @property
    def function_text(self):
        return FUNCTIONS.get(self.function, self.function)


def seed_catalogs():
    """Crea las causas y los puestos por defecto la primera vez (nunca modifica los que ya existen)."""
    added = 0
    if not LineStopCause.query.first():
        for i, (key, name, maint, kinds, desc) in enumerate(DEFAULT_CAUSES):
            db.session.add(LineStopCause(key=key, name=name, is_maintenance=maint, trigger_kinds=kinds,
                                         description=desc, sort_order=(i + 1) * 10, is_system=True))
            added += 1
    if not LineStopPosition.query.first():
        for key, name, function, level, minutes in DEFAULT_POSITIONS:
            db.session.add(LineStopPosition(key=key, name=name, function=function, level=level,
                                            escalate_minutes=minutes, description=FUNCTIONS[function],
                                            is_system=True))
            added += 1
    if added:
        db.session.commit()
    return added


def _ensure():
    try:
        if not LineStopCause.query.first() or not LineStopPosition.query.first():
            seed_catalogs()
    except Exception:   # noqa: BLE001 - base sin migrar: el módulo sigue funcionando sin catálogo
        db.session.rollback()


def causes(active_only=True):
    _ensure()
    q = LineStopCause.query
    if active_only:
        q = q.filter_by(is_active=True)
    return q.order_by(LineStopCause.sort_order, LineStopCause.name).all()


def cause_by_key(key):
    if not key:
        return None
    from flask import g, has_request_context
    if has_request_context():
        cache = g.get('_ls_causes')
        if cache is None:
            _ensure()
            cache = g._ls_causes = {c.key: c for c in LineStopCause.query.all()}
        if key in cache:
            return cache[key]
    _ensure()
    return LineStopCause.query.filter_by(key=key).first()


def positions(active_only=True):
    _ensure()
    q = LineStopPosition.query
    if active_only:
        q = q.filter_by(is_active=True)
    return q.order_by(LineStopPosition.level.desc(), LineStopPosition.name).all()


def default_position(function):
    """Puesto principal (el de menor nivel activo) para una función base."""
    _ensure()
    return (LineStopPosition.query.filter_by(function=function, is_active=True)
            .order_by(LineStopPosition.level, LineStopPosition.id).first())


def function_names():
    """{función base: nombre visible} con los nombres que usa la empresa (para textos y carriles del flujo)."""
    from flask import g, has_request_context
    if has_request_context() and '_ls_function_names' in g:
        return g._ls_function_names
    names = {}
    try:
        for p in sorted(positions(), key=lambda p: (p.level, p.id)):
            names.setdefault(p.function, p.name)
    except Exception:   # noqa: BLE001
        db.session.rollback()
    for function, default in (('line_leader', 'Líder de línea'), ('supervisor', 'Supervisor'),
                              ('manager', 'Gerente'), ('admin', 'Administrador del módulo'),
                              ('viewer', 'Consulta')):
        names.setdefault(function, default)
    if has_request_context():
        g._ls_function_names = names
    return names


def clear_cache():
    from flask import g, has_request_context
    if has_request_context():
        for key in ('_ls_function_names', '_ls_causes'):
            g.pop(key, None)


def slugify(text):
    import re
    import unicodedata
    text = unicodedata.normalize('NFKD', text or '').encode('ascii', 'ignore').decode().lower()
    return re.sub(r'[^a-z0-9]+', '_', text).strip('_')[:30] or 'item'


def unique_key(model, name):
    base = slugify(name)
    key, n = base, 2
    while model.query.filter_by(key=key).first():
        key = f'{base}_{n}'
        n += 1
    return key
