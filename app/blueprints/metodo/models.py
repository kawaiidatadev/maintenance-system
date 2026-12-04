"""Registros del método de gestión integral: decisiones, análisis de fallos, ayudas al diagnóstico y
ventanas de mantenimiento."""
from datetime import datetime

from app import db


class DecisionRecord(db.Model):
    """Cada recorrido de un diagrama de decisión aplicado a un registro (trazabilidad de la decisión)."""
    __tablename__ = 'method_decisions'

    id = db.Column(db.Integer, primary_key=True)
    tree_key = db.Column(db.String(50), nullable=False, index=True)
    record_type = db.Column(db.String(30), index=True)
    record_id = db.Column(db.Integer, index=True)
    answers = db.Column(db.JSON)
    path = db.Column(db.JSON)
    assign = db.Column(db.JSON)
    outcome = db.Column(db.String(80))
    summary = db.Column(db.Text)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'))
    user = db.relationship('User')
    created_at = db.Column(db.DateTime, default=datetime.utcnow, index=True)


CAUSE_CATEGORIES = {
    'material': 'Fallo del material',
    'operacion': 'Error de operación',
    'mantenimiento': 'Error de mantenimiento',
    'externa': 'Condiciones externas anómalas',
}
MECHANISMS = {
    'desgaste': 'Desgaste', 'fatiga': 'Fatiga', 'corrosion': 'Corrosión', 'rotura': 'Rotura',
    'termico': 'Térmico', 'electrico': 'Eléctrico / electrónico',
}


class FailureAnalysis(db.Model):
    __tablename__ = 'failure_analyses'

    id = db.Column(db.Integer, primary_key=True)
    work_order_id = db.Column(db.Integer, db.ForeignKey('work_orders.id'), unique=True, nullable=False)
    work_order = db.relationship('WorkOrder', backref=db.backref('failure_analysis', uselist=False))
    equipment_id = db.Column(db.Integer, db.ForeignKey('equipment.id'))
    equipment = db.relationship('Equipment')
    status = db.Column(db.String(20), default='draft')          # draft | closed
    trigger_reason = db.Column(db.String(255))
    symptoms = db.Column(db.Text)
    narrative = db.Column(db.Text)              # relato antes / durante / después, turno, actuaciones
    environment = db.Column(db.Text)            # condiciones externas y suministros
    internal_conditions = db.Column(db.Text)    # presiones, temperaturas, caudales…
    last_preventives = db.Column(db.Text)       # instantánea automática
    failure_history = db.Column(db.Text)        # instantánea automática
    causes = db.Column(db.JSON)                 # ['material', 'mantenimiento', …]
    cause_detail = db.Column(db.Text)
    failure_mechanism = db.Column(db.String(30))
    measures = db.Column(db.JSON)               # [{'text', 'owner', 'due', 'done'}]
    created_by_id = db.Column(db.Integer, db.ForeignKey('users.id'))
    created_by = db.relationship('User', foreign_keys=[created_by_id])
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    closed_by_id = db.Column(db.Integer, db.ForeignKey('users.id'))
    closed_by = db.relationship('User', foreign_keys=[closed_by_id])
    closed_at = db.Column(db.DateTime)
    number = db.Column(db.String(20), index=True)      # folio ACF-año-#### (v2.20)

    @property
    def open_measures(self):
        return [m for m in (self.measures or []) if not m.get('done')]

    @property
    def cause_labels(self):
        return [CAUSE_CATEGORIES.get(c, c) for c in (self.causes or [])]


class DiagnosticEntry(db.Model):
    """Lista de ayuda al diagnóstico: síntoma → causa → solución (experiencia que no se pierde)."""
    __tablename__ = 'diagnostic_entries'

    id = db.Column(db.Integer, primary_key=True)
    equipment_id = db.Column(db.Integer, db.ForeignKey('equipment.id'))
    equipment = db.relationship('Equipment')
    family = db.Column(db.String(100))          # familia / categoría de equipo
    element = db.Column(db.String(150))         # elemento o subconjunto
    symptom = db.Column(db.Text, nullable=False)
    cause = db.Column(db.Text)
    solution = db.Column(db.Text)
    source_work_order_id = db.Column(db.Integer, db.ForeignKey('work_orders.id'))
    source_work_order = db.relationship('WorkOrder')
    is_active = db.Column(db.Boolean, default=True)
    created_by_id = db.Column(db.Integer, db.ForeignKey('users.id'))
    created_by = db.relationship('User')
    created_at = db.Column(db.DateTime, default=datetime.utcnow)


WINDOW_STATUSES = {'planned': ('Programada', 'primary'), 'done': ('Realizada', 'success'),
                   'cancelled': ('Cancelada', 'secondary')}


class MaintenanceWindow(db.Model):
    """Ventana de mantenimiento: parada planificada donde se ejecutan las OT pendientes de parada (P4)."""
    __tablename__ = 'maintenance_windows'

    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(150), nullable=False)
    equipment_id = db.Column(db.Integer, db.ForeignKey('equipment.id'))
    equipment = db.relationship('Equipment')
    area = db.Column(db.String(100))
    starts_at = db.Column(db.DateTime, nullable=False)
    ends_at = db.Column(db.DateTime)
    status = db.Column(db.String(20), default='planned')
    notes = db.Column(db.Text)
    created_by_id = db.Column(db.Integer, db.ForeignKey('users.id'))
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    @property
    def status_label(self):
        return WINDOW_STATUSES.get(self.status, (self.status, 'secondary'))[0]

    @property
    def status_class(self):
        return WINDOW_STATUSES.get(self.status, (self.status, 'secondary'))[1]

    @property
    def orders(self):
        from app.models.work_order import WorkOrder
        return WorkOrder.query.filter_by(maintenance_window_id=self.id).all()
