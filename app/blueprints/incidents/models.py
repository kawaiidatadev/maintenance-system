"""Incidencias: reporte rápido de anomalías que puede convertirse en OT (y viceversa)."""
from datetime import datetime

from app import db

STATUSES = {
    'new': ('Nueva', 'primary'),
    'review': ('En revisión', 'info'),
    'converted': ('Convertida a OT', 'success'),
    'closed': ('Cerrada', 'secondary'),
    'discarded': ('Descartada', 'dark'),
}
PRIORITIES = {
    'low': ('Baja', 'secondary', 1),
    'medium': ('Media', 'info', 2),
    'high': ('Alta', 'warning', 3),
    'critical': ('Crítica', 'danger', 4),
}
CATEGORIES = ['Mecánica', 'Eléctrica', 'Neumática / Hidráulica', 'Seguridad', 'Calidad',
              'Infraestructura', 'Limpieza / Orden', 'Otro']
OPEN_STATUSES = ('new', 'review')


def categories():
    """Categorías configurables (Configuración › Operación › Incidencias)."""
    try:
        from app.core.settings_schema import cfg
        items = [c.strip() for c in (cfg('incidents.categories') or '').splitlines() if c.strip()]
        return items or CATEGORIES
    except Exception:
        return CATEGORIES


class Incident(db.Model):
    __tablename__ = 'incidents'

    id = db.Column(db.Integer, primary_key=True)
    number = db.Column(db.String(20), unique=True, nullable=False)
    title = db.Column(db.String(200), nullable=False)
    description = db.Column(db.Text)
    category = db.Column(db.String(50), default='Otro')
    priority = db.Column(db.String(20), default='medium', nullable=False)
    status = db.Column(db.String(20), default='new', nullable=False, index=True)

    equipment_id = db.Column(db.Integer, db.ForeignKey('equipment.id'), nullable=True)
    location = db.Column(db.String(200))
    affects_production = db.Column(db.Boolean, default=False)
    safety_risk = db.Column(db.Boolean, default=False)
    priority_level = db.Column(db.String(4))          # prioridad ASIGNADA por mantenimiento (método)
    priority_due_at = db.Column(db.DateTime)

    reported_by_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    work_order_id = db.Column(db.Integer, db.ForeignKey('work_orders.id'), nullable=True)
    resolution = db.Column(db.Text)
    closed_by_id = db.Column(db.Integer, db.ForeignKey('users.id'))
    closed_at = db.Column(db.DateTime)

    created_at = db.Column(db.DateTime, default=datetime.utcnow, index=True)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    equipment = db.relationship('Equipment', backref=db.backref('incidents', lazy='dynamic'))
    reported_by = db.relationship('User', foreign_keys=[reported_by_id])
    closed_by = db.relationship('User', foreign_keys=[closed_by_id])
    work_order = db.relationship('WorkOrder', backref=db.backref('incidents', lazy='dynamic'))
    attachments = db.relationship('IncidentAttachment', backref='incident', cascade='all, delete-orphan',
                                  order_by='IncidentAttachment.uploaded_at')
    history = db.relationship('IncidentHistory', backref='incident', cascade='all, delete-orphan',
                              order_by='IncidentHistory.created_at.desc()')

    @property
    def status_label(self):
        return STATUSES.get(self.status, (self.status, 'secondary'))[0]

    @property
    def status_class(self):
        return STATUSES.get(self.status, (self.status, 'secondary'))[1]

    @property
    def priority_label(self):
        return PRIORITIES.get(self.priority, (self.priority, 'secondary', 0))[0]

    @property
    def priority_class(self):
        return PRIORITIES.get(self.priority, (self.priority, 'secondary', 0))[1]

    @property
    def priority_rank(self):
        return PRIORITIES.get(self.priority, (None, None, 0))[2]

    @property
    def is_open(self):
        return self.status in OPEN_STATUSES

    @staticmethod
    def generate_number():
        year = datetime.utcnow().year
        prefix = f'INC-{year}-'
        last = (Incident.query.filter(Incident.number.like(f'{prefix}%'))
                .order_by(Incident.number.desc()).first())
        seq = int(last.number.replace(prefix, '')) + 1 if last else 1
        number = f'{prefix}{seq:04d}'
        while Incident.query.filter_by(number=number).first():
            seq += 1
            number = f'{prefix}{seq:04d}'
        return number


class IncidentAttachment(db.Model):
    __tablename__ = 'incident_attachments'

    id = db.Column(db.Integer, primary_key=True)
    incident_id = db.Column(db.Integer, db.ForeignKey('incidents.id', ondelete='CASCADE'), nullable=False)
    file_path = db.Column(db.String(500), nullable=False)
    original_name = db.Column(db.String(255), nullable=False)
    mime_type = db.Column(db.String(100))
    file_size = db.Column(db.Integer)
    uploaded_by_id = db.Column(db.Integer, db.ForeignKey('users.id'))
    uploaded_at = db.Column(db.DateTime, default=datetime.utcnow)

    uploaded_by = db.relationship('User')


class IncidentHistory(db.Model):
    __tablename__ = 'incident_history'

    id = db.Column(db.Integer, primary_key=True)
    incident_id = db.Column(db.Integer, db.ForeignKey('incidents.id', ondelete='CASCADE'), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'))
    action = db.Column(db.String(50), nullable=False)
    from_status = db.Column(db.String(20))
    to_status = db.Column(db.String(20))
    notes = db.Column(db.Text)
    work_order_id = db.Column(db.Integer, db.ForeignKey('work_orders.id'), nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    user = db.relationship('User')
    work_order = db.relationship('WorkOrder')

    ACTION_LABELS = {
        'created': 'Reportada',
        'status': 'Cambio de estado',
        'updated': 'Datos actualizados',
        'converted': 'Convertida a OT',
        'reverted': 'OT regresada a incidencia',
        'from_work_order': 'Creada desde OT',
        'attachment': 'Evidencia agregada',
        'comment': 'Comentario',
    }

    @property
    def action_label(self):
        return self.ACTION_LABELS.get(self.action, self.action)
