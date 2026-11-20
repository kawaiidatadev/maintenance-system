"""Catálogo de herramientas, su vínculo con actividades preventivas y registro de uso."""
from datetime import datetime

from app import db

TOOL_STATUSES = {
    'available': ('Disponible', 'success'),
    'in_use': ('Prestada / en uso', 'warning'),
    'repair': ('En reparación / calibración', 'info'),
    'retired': ('Baja', 'secondary'),
}
TOOL_CATEGORIES = ['Manual', 'Eléctrica', 'Neumática', 'Medición / calibración', 'Seguridad / EPP',
                   'Izaje', 'Soldadura', 'Diagnóstico', 'Otra']


class Tool(db.Model):
    __tablename__ = 'tools'

    id = db.Column(db.Integer, primary_key=True)
    code = db.Column(db.String(50), unique=True, nullable=False)
    name = db.Column(db.String(150), nullable=False)
    description = db.Column(db.Text)
    category = db.Column(db.String(50), default='Manual')
    brand = db.Column(db.String(100))
    model = db.Column(db.String(100))
    serial_number = db.Column(db.String(100))
    location = db.Column(db.String(150))
    quantity = db.Column(db.Integer, default=1, nullable=False)
    status = db.Column(db.String(20), default='available', nullable=False)
    requires_calibration = db.Column(db.Boolean, default=False)
    calibration_due = db.Column(db.Date)
    photo_path = db.Column(db.String(500))
    is_active = db.Column(db.Boolean, default=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    activity_links = db.relationship('ActivityTool', backref='tool', cascade='all, delete-orphan')
    usages = db.relationship('ToolUsage', backref='tool', cascade='all, delete-orphan',
                             order_by='ToolUsage.created_at.desc()')

    @property
    def status_label(self):
        return TOOL_STATUSES.get(self.status, (self.status, 'secondary'))[0]

    @property
    def status_class(self):
        return TOOL_STATUSES.get(self.status, (self.status, 'secondary'))[1]

    @property
    def open_checkouts(self):
        return [u for u in self.usages if u.usage_type == 'checkout' and u.returned_at is None]

    @property
    def available_quantity(self):
        if self.status in ('repair', 'retired') or not self.is_active:
            return 0
        return max(0, (self.quantity or 0) - sum(u.quantity or 1 for u in self.open_checkouts))

    @property
    def calibration_overdue(self):
        return bool(self.requires_calibration and self.calibration_due and
                    self.calibration_due < datetime.utcnow().date())


class ActivityTool(db.Model):
    """Herramienta requerida por una actividad preventiva."""
    __tablename__ = 'activity_tools'

    id = db.Column(db.Integer, primary_key=True)
    activity_id = db.Column(db.Integer, db.ForeignKey('preventive_activities.id', ondelete='CASCADE'),
                            nullable=False)
    tool_id = db.Column(db.Integer, db.ForeignKey('tools.id', ondelete='CASCADE'), nullable=False)
    quantity = db.Column(db.Integer, default=1)
    notes = db.Column(db.String(200))

    activity = db.relationship('PreventiveActivity', backref=db.backref('tool_links', cascade='all, delete-orphan'))

    __table_args__ = (db.UniqueConstraint('activity_id', 'tool_id', name='uq_activity_tool'),)


class ToolUsage(db.Model):
    """Registro de uso: confirmación al ejecutar actividad, préstamo y devolución."""
    __tablename__ = 'tool_usages'

    id = db.Column(db.Integer, primary_key=True)
    tool_id = db.Column(db.Integer, db.ForeignKey('tools.id', ondelete='CASCADE'), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    usage_type = db.Column(db.String(20), nullable=False)  # confirmed | not_available | checkout
    quantity = db.Column(db.Integer, default=1)
    work_order_id = db.Column(db.Integer, db.ForeignKey('work_orders.id'), nullable=True)
    execution_log_id = db.Column(db.Integer, db.ForeignKey('preventive_execution_log.id'), nullable=True)
    notes = db.Column(db.String(300))
    returned_at = db.Column(db.DateTime)
    returned_condition = db.Column(db.String(100))
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    user = db.relationship('User')
    work_order = db.relationship('WorkOrder')

    TYPE_LABELS = {
        'confirmed': 'Confirmada al ejecutar',
        'not_available': 'No disponible al ejecutar',
        'checkout': 'Préstamo',
    }

    @property
    def type_label(self):
        return self.TYPE_LABELS.get(self.usage_type, self.usage_type)
