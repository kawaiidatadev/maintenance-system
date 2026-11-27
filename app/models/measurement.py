"""Mediciones: muestreos con límites (estudios de capacidad) y tiempo operativo mensual de los equipos.

* Plan de muestreo: QUÉ se mide (característica), en qué equipo o herramienta, con qué unidad, sus límites
  inferior (LEI), central (LC) y superior (LES), cuántas muestras se toman y cada cuánto.
* Estudio de muestreo: una toma de muestras con sus valores; guarda los límites del momento y los resultados
  (promedio, desviación, Cp, Cpk, PPM esperadas) para que el historial no cambie si después se ajusta el plan.
* Mes operativo: cuántas horas debía y pudo trabajar un equipo en un mes (de un horómetro, de un Excel o de la
  captura manual de fin de mes). De aquí sale la disponibilidad real.
"""
import calendar
from datetime import datetime

from app import db

RESULTS = {
    'capaz': ('Capaz', 'success', 'Cpk de 1.33 o más y todas las muestras dentro de los límites.'),
    'aceptable': ('Aceptable', 'warning', 'Cpk entre 1.00 y 1.33: cumple, pero con poco margen. Vigila el proceso.'),
    'no_capaz': ('No capaz', 'danger', 'Cpk menor a 1.00 o hay muestras fuera de los límites: hay que corregir.'),
    'sin_datos': ('Sin datos suficientes', 'secondary', 'Se necesitan al menos 2 valores distintos para calcular.'),
}

SOURCES = {
    'manual': 'Captura manual', 'excel': 'Archivo de Excel', 'onedrive': 'Archivo sincronizado (OneDrive / red)',
    'horometro': 'Horómetro', 'calculado': 'Calculado por SAMI',
}


class SamplingPlan(db.Model):
    __tablename__ = 'sampling_plans'

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(150), nullable=False)                    # Altura de engarzado 400-TCCM cal 22
    characteristic = db.Column(db.String(120), nullable=False)          # Altura de engarzado
    unit_id = db.Column(db.Integer, db.ForeignKey('units_of_measure.id'))
    lsl = db.Column(db.Float, nullable=False)                           # límite inferior (LEI)
    target = db.Column(db.Float)                                        # límite central / nominal (LC)
    usl = db.Column(db.Float, nullable=False)                           # límite superior (LES)
    sample_size = db.Column(db.Integer, nullable=False, default=20)
    decimals = db.Column(db.Integer, nullable=False, default=3)
    equipment_id = db.Column(db.Integer, db.ForeignKey('equipment.id'))
    tool_id = db.Column(db.Integer, db.ForeignKey('tools.id'))
    reference_label = db.Column(db.String(60))                          # qué se anota en cada toma: Terminal, Lote…
    frequency_days = db.Column(db.Integer)                              # cada cuántos días se repite (opcional)
    instructions = db.Column(db.Text)
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    created_by_id = db.Column(db.Integer, db.ForeignKey('users.id'))
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    unit = db.relationship('UnitOfMeasure')
    equipment = db.relationship('Equipment')
    tool = db.relationship('Tool')
    studies = db.relationship('SamplingStudy', backref='plan', lazy='dynamic', order_by='SamplingStudy.taken_at.desc()')

    @property
    def unit_code(self):
        return self.unit.code if self.unit else ''

    @property
    def subject(self):
        parts = []
        if self.equipment:
            parts.append(f'{self.equipment.code} {self.equipment.name}')
        if self.tool:
            parts.append(f'{self.tool.code} {self.tool.name}')
        return ' · '.join(parts)

    def last_study(self):
        return self.studies.first()

    def next_due(self):
        if not self.frequency_days:
            return None
        last = self.last_study()
        if not last:
            return self.created_at
        from datetime import timedelta
        return last.taken_at + timedelta(days=self.frequency_days)

    def is_due(self, now=None):
        due = self.next_due()
        return bool(self.is_active and due and due <= (now or datetime.utcnow()))


class SamplingStudy(db.Model):
    __tablename__ = 'sampling_studies'

    id = db.Column(db.Integer, primary_key=True)
    plan_id = db.Column(db.Integer, db.ForeignKey('sampling_plans.id'), nullable=False, index=True)
    taken_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    taken_by_id = db.Column(db.Integer, db.ForeignKey('users.id'))
    reference = db.Column(db.String(120))                               # 400-TCCM, lote 23, turno B…
    equipment_id = db.Column(db.Integer, db.ForeignKey('equipment.id'))
    tool_id = db.Column(db.Integer, db.ForeignKey('tools.id'))
    lsl = db.Column(db.Float, nullable=False)
    target = db.Column(db.Float)
    usl = db.Column(db.Float, nullable=False)
    values = db.Column(db.JSON, nullable=False)
    n = db.Column(db.Integer)
    mean = db.Column(db.Float)
    std = db.Column(db.Float)
    min_value = db.Column(db.Float)
    max_value = db.Column(db.Float)
    cp = db.Column(db.Float)
    cpk = db.Column(db.Float)
    ppm = db.Column(db.Float)                                           # partes por millón fuera esperadas
    out_of_spec = db.Column(db.Integer, default=0)                      # muestras reales fuera de límites
    result = db.Column(db.String(20))
    notes = db.Column(db.Text)
    work_order_id = db.Column(db.Integer, db.ForeignKey('work_orders.id'))
    source = db.Column(db.String(20), default='manual')                 # manual | excel
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    taken_by = db.relationship('User', foreign_keys=[taken_by_id])
    equipment = db.relationship('Equipment')
    tool = db.relationship('Tool')
    work_order = db.relationship('WorkOrder')

    @property
    def result_info(self):
        return RESULTS.get(self.result or 'sin_datos', RESULTS['sin_datos'])


class OperatingMonth(db.Model):
    """Horas de un equipo en un mes. Disponibilidad = horas operativas ÷ (programadas − paros planeados)."""
    __tablename__ = 'equipment_operating_months'
    __table_args__ = (db.UniqueConstraint('equipment_id', 'year', 'month', name='uq_operating_month'),)

    id = db.Column(db.Integer, primary_key=True)
    equipment_id = db.Column(db.Integer, db.ForeignKey('equipment.id'), nullable=False, index=True)
    year = db.Column(db.Integer, nullable=False)
    month = db.Column(db.Integer, nullable=False)
    scheduled_hours = db.Column(db.Float)          # tiempo que debía trabajar (turnos programados)
    operating_hours = db.Column(db.Float)          # tiempo que realmente trabajó
    planned_stop_hours = db.Column(db.Float)       # paros planeados: preventivo, sin programa, limpieza
    unplanned_stop_hours = db.Column(db.Float)     # paros por falla
    counter_start = db.Column(db.Float)            # horómetro al inicio del mes (opcional)
    counter_end = db.Column(db.Float)              # horómetro al final del mes (opcional)
    source = db.Column(db.String(20), default='manual')
    notes = db.Column(db.Text)
    captured_by_id = db.Column(db.Integer, db.ForeignKey('users.id'))
    captured_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    equipment = db.relationship('Equipment')
    captured_by = db.relationship('User', foreign_keys=[captured_by_id])

    @property
    def period(self):
        return f'{self.year:04d}-{self.month:02d}'

    @property
    def calendar_hours(self):
        return calendar.monthrange(self.year, self.month)[1] * 24.0

    @property
    def operating(self):
        """Horas operativas: las capturadas, o lo programado menos los paros, o la diferencia del horómetro."""
        if self.operating_hours is not None:
            return self.operating_hours
        if self.counter_start is not None and self.counter_end is not None and self.counter_end >= self.counter_start:
            return self.counter_end - self.counter_start
        if self.scheduled_hours is not None:
            return max(0.0, self.scheduled_hours - (self.planned_stop_hours or 0) - (self.unplanned_stop_hours or 0))
        return None

    @property
    def available_base(self):
        """Tiempo en que se esperaba que el equipo trabajara (programado menos paros planeados)."""
        base = self.scheduled_hours if self.scheduled_hours is not None else self.calendar_hours
        return max(0.0, base - (self.planned_stop_hours or 0))

    @property
    def availability(self):
        op, base = self.operating, self.available_base
        if op is None or not base:
            return None
        return round(min(100.0, 100.0 * op / base), 1)

    @property
    def utilization(self):
        op = self.operating
        return round(100.0 * op / self.calendar_hours, 1) if op is not None else None


MODES = {
    'ronda': ('Ronda de medición', 'Se anota el valor cada cierto tiempo y se compara con su mínimo y máximo (voltaje, presión, nivel de aceite).'),
    'verificacion': ('Verificación contra referencia', 'Durante una corrida se compara la lectura del equipo con la de un instrumento patrón; '
                     'los límites son la tolerancia de la diferencia (por ejemplo la temperatura del horno contra un termómetro, ±5 °C).'),
}


class ProcessVariable(db.Model):
    """Variable que se vigila en un equipo (temperatura de una zona del horno, voltaje L1-L2, presión de aire…) con
    su rango aceptable. Las variables de ronda de un mismo equipo se registran juntas; las de verificación se capturan
    por corrida (perfil o receta) con la lectura del equipo y la del instrumento de referencia."""
    __tablename__ = 'process_variables'

    id = db.Column(db.Integer, primary_key=True)
    equipment_id = db.Column(db.Integer, db.ForeignKey('equipment.id'), nullable=False, index=True)
    name = db.Column(db.String(120), nullable=False)               # Temperatura zona 3 (superior)
    group_name = db.Column(db.String(80))                          # Zonas del horno, Alimentación eléctrica…
    unit_id = db.Column(db.Integer, db.ForeignKey('units_of_measure.id'))
    min_value = db.Column(db.Float)
    target = db.Column(db.Float)
    max_value = db.Column(db.Float)
    decimals = db.Column(db.Integer, nullable=False, default=1)
    frequency_days = db.Column(db.Integer)                         # cada cuántos días se mide (1 = diario)
    mode = db.Column(db.String(20), nullable=False, default='ronda')   # ronda | verificacion
    reference_tool_id = db.Column(db.Integer, db.ForeignKey('tools.id'))   # instrumento patrón (verificación)
    context_label = db.Column(db.String(60))                       # qué identifica una corrida: Perfil, Receta…
    sort_order = db.Column(db.Integer, nullable=False, default=0)
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    created_by_id = db.Column(db.Integer, db.ForeignKey('users.id'))
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    equipment = db.relationship('Equipment')
    unit = db.relationship('UnitOfMeasure')
    reference_tool = db.relationship('Tool')
    readings = db.relationship('VariableReading', backref='variable', lazy='dynamic', order_by='VariableReading.taken_at.desc()')

    @property
    def is_verification(self):
        return self.mode == 'verificacion'

    def next_due(self):
        if not self.frequency_days:
            return None
        last = self.last_reading()
        from datetime import timedelta
        return (last.taken_at if last else self.created_at) + timedelta(days=self.frequency_days)

    def is_due(self, now=None):
        due = self.next_due()
        return bool(self.is_active and due and due <= (now or datetime.utcnow()))

    @property
    def unit_code(self):
        return self.unit.code if self.unit else ''

    @property
    def range_label(self):
        lo = f'{self.min_value:g}' if self.min_value is not None else '—'
        hi = f'{self.max_value:g}' if self.max_value is not None else '—'
        return f'{lo} – {hi} {self.unit_code}'.strip()

    def out_of_range(self, value):
        if value is None:
            return False
        return (self.min_value is not None and value < self.min_value) or (self.max_value is not None and value > self.max_value)

    def last_reading(self):
        return self.readings.first()


class VariableReading(db.Model):
    __tablename__ = 'variable_readings'

    id = db.Column(db.Integer, primary_key=True)
    variable_id = db.Column(db.Integer, db.ForeignKey('process_variables.id'), nullable=False, index=True)
    value = db.Column(db.Float, nullable=False)                     # lectura (en verificación: la del equipo)
    reference_value = db.Column(db.Float)                          # verificación: lectura del instrumento patrón
    context = db.Column(db.String(80))                             # verificación: perfil o receta de la corrida
    elapsed_s = db.Column(db.Integer)                              # verificación: segundos desde el inicio
    taken_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow, index=True)
    taken_by_id = db.Column(db.Integer, db.ForeignKey('users.id'))
    batch = db.Column(db.String(32), index=True)                   # ronda: las lecturas que se tomaron juntas
    out_of_range = db.Column(db.Boolean, nullable=False, default=False)
    notes = db.Column(db.String(300))
    source = db.Column(db.String(20), default='manual')            # manual | excel
    work_order_id = db.Column(db.Integer, db.ForeignKey('work_orders.id'))
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    taken_by = db.relationship('User', foreign_keys=[taken_by_id])

    @property
    def difference(self):
        """Verificación: referencia − equipo (como en la hoja del horno: lectura externa − lectura del horno)."""
        if self.reference_value is None:
            return None
        return self.reference_value - self.value

    @property
    def checked(self):
        """El valor que se compara con los límites: la diferencia en verificación, el valor en ronda."""
        return self.difference if self.reference_value is not None else self.value
