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
    # Costos, calibración y desgaste (v2.16)
    purchase_cost = db.Column(db.Numeric(14, 2))
    currency_code = db.Column(db.String(3))
    purchase_date = db.Column(db.Date)
    useful_life_months = db.Column(db.Integer)
    calibration_interval_months = db.Column(db.Integer)   # vacío = calibración no recurrente
    wear_pct = db.Column(db.Float)                        # desgaste estimado 0–100
    replace_at_wear_pct = db.Column(db.Float, default=80)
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


class ToolCalibration(db.Model):
    """Calibración realizada: fecha, vigencia, proveedor, costo, resultado y certificado."""
    __tablename__ = 'tool_calibrations'

    id = db.Column(db.Integer, primary_key=True)
    tool_id = db.Column(db.Integer, db.ForeignKey('tools.id'), nullable=False, index=True)
    performed_on = db.Column(db.Date, nullable=False)
    due_on = db.Column(db.Date)
    provider = db.Column(db.String(150))
    cost = db.Column(db.Numeric(14, 2))
    currency_code = db.Column(db.String(3))
    result = db.Column(db.String(20), default='aprobada')     # aprobada | ajustada | rechazada
    certificate_path = db.Column(db.String(300))
    notes = db.Column(db.String(300))
    created_by_id = db.Column(db.Integer, db.ForeignKey('users.id'))
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    tool = db.relationship('Tool', backref=db.backref('calibrations', lazy=True, order_by='ToolCalibration.performed_on.desc()'))


class ToolCostEvent(db.Model):
    """Reparación, revisión de desgaste o reemplazo de una herramienta, con su costo."""
    __tablename__ = 'tool_cost_events'

    id = db.Column(db.Integer, primary_key=True)
    tool_id = db.Column(db.Integer, db.ForeignKey('tools.id'), nullable=False, index=True)
    kind = db.Column(db.String(20), nullable=False, default='reparacion')   # reparacion | desgaste | reemplazo | otro
    occurred_on = db.Column(db.Date, nullable=False)
    cost = db.Column(db.Numeric(14, 2))
    currency_code = db.Column(db.String(3))
    wear_pct = db.Column(db.Float)
    notes = db.Column(db.String(300))
    created_by_id = db.Column(db.Integer, db.ForeignKey('users.id'))
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    tool = db.relationship('Tool', backref=db.backref('cost_events', lazy=True, order_by='ToolCostEvent.occurred_on.desc()'))


EVENT_KINDS = {'reparacion': 'Reparación', 'desgaste': 'Revisión de desgaste', 'reemplazo': 'Reemplazo', 'otro': 'Otro gasto'}
CAL_RESULTS = {'aprobada': ('Aprobada', 'success'), 'ajustada': ('Ajustada', 'warning'), 'rechazada': ('Rechazada', 'danger')}


def tool_economics(tool):
    """Costo total, anual y por uso; próxima calibración y si conviene reemplazarla (con la razón)."""
    from datetime import date
    from dateutil.relativedelta import relativedelta
    from app.services.money import base_code, convert
    base = base_code()

    def to_base(amount, code, when):
        if amount in (None, 0):
            return 0.0
        conv = convert(amount, code or base, base, on_date=when)
        return float(conv.amount) if conv.ok else 0.0
    purchase = to_base(tool.purchase_cost, tool.currency_code, tool.purchase_date)
    calibrations = sum(to_base(c.cost, c.currency_code, c.performed_on) for c in tool.calibrations)
    events = sum(to_base(e.cost, e.currency_code, e.occurred_on) for e in tool.cost_events)
    total = purchase + calibrations + events
    months = None
    if tool.purchase_date:
        today = date.today()
        months = max(1, (today.year - tool.purchase_date.year) * 12 + today.month - tool.purchase_date.month)
    per_year = total / months * 12 if months else None
    uses = len(tool.usages or [])
    last = tool.calibrations[0] if tool.calibrations else None
    next_due = tool.calibration_due
    if last and tool.calibration_interval_months:
        next_due = last.performed_on + relativedelta(months=tool.calibration_interval_months)
    reasons = []
    if tool.wear_pct is not None and tool.wear_pct >= (tool.replace_at_wear_pct or 80):
        reasons.append(f'desgaste de {tool.wear_pct:.0f} % (límite {tool.replace_at_wear_pct or 80:.0f} %)')
    if months and tool.useful_life_months and months >= tool.useful_life_months:
        reasons.append(f'cumplió su vida útil ({tool.useful_life_months} meses)')
    if purchase and events >= 0.5 * purchase:
        reasons.append('las reparaciones ya suman la mitad de lo que costó')
    if last and last.result == 'rechazada':
        reasons.append('su última calibración fue rechazada')
    return {'currency': base, 'purchase': purchase, 'calibrations': calibrations, 'events': events, 'total': total,
            'per_year': per_year, 'uses': uses, 'per_use': (total / uses) if uses else None, 'months': months,
            'next_calibration': next_due, 'replace': reasons}
