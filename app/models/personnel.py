"""Costo del personal de mantenimiento (nómina) para cargar la mano de obra a las órdenes de trabajo.

Cada cambio de sueldo es un registro nuevo con su fecha de vigencia: una OT de marzo se valúa con el sueldo de
marzo aunque después haya habido aumento. Costo por hora = (sueldo mensual × (1 + prestaciones %) + otros fijos)
÷ horas pagadas al mes.
"""
from datetime import date, datetime
from decimal import Decimal

from app import db


class PayrollRate(db.Model):
    __tablename__ = 'payroll_rates'

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), index=True)
    person_name = db.Column(db.String(150))            # para quien no tiene usuario (contratista, eventual)
    position = db.Column(db.String(100))               # puesto: Técnico eléctrico A, Supervisor…
    monthly_salary = db.Column(db.Numeric(14, 2), nullable=False)
    currency_code = db.Column(db.String(3))
    burden_pct = db.Column(db.Float, nullable=False, default=35.0)    # prestaciones, seguro social, impuestos
    extra_monthly = db.Column(db.Numeric(14, 2))       # bonos y otros fijos al mes
    hours_per_month = db.Column(db.Float, nullable=False, default=192.0)
    overtime_factor = db.Column(db.Float, nullable=False, default=2.0)
    valid_from = db.Column(db.Date, nullable=False, default=date.today)
    notes = db.Column(db.Text)
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    created_by_id = db.Column(db.Integer, db.ForeignKey('users.id'))
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    user = db.relationship('User', foreign_keys=[user_id])

    @property
    def label(self):
        if self.user:
            return self.user.full_name or self.user.username
        return self.person_name or 'Sin nombre'

    @property
    def monthly_cost(self):
        salary = Decimal(str(self.monthly_salary or 0))
        burden = Decimal(str(self.burden_pct or 0)) / Decimal(100)
        return salary * (1 + burden) + Decimal(str(self.extra_monthly or 0))

    @property
    def hourly_cost(self):
        hours = Decimal(str(self.hours_per_month or 0))
        return (self.monthly_cost / hours) if hours > 0 else Decimal(0)


class WorkOrderLabor(db.Model):
    """Horas de cada técnico en una OT (varias personas, varios días, tiempo extra).

    Justificación: ``labor_hours`` de la OT es un solo número y no dice quién trabajó; con esta tabla la mano de obra
    se valúa con el costo por hora de cada persona y la capacidad se mide por técnico. Si una OT no tiene renglones,
    se sigue usando ``labor_hours`` como hasta ahora."""
    __tablename__ = 'work_order_labor'

    id = db.Column(db.Integer, primary_key=True)
    work_order_id = db.Column(db.Integer, db.ForeignKey('work_orders.id'), nullable=False, index=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False, index=True)
    work_date = db.Column(db.Date, nullable=False, default=date.today)
    hours = db.Column(db.Float, nullable=False)
    overtime = db.Column(db.Boolean, nullable=False, default=False)
    notes = db.Column(db.String(200))
    created_by_id = db.Column(db.Integer, db.ForeignKey('users.id'))
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    user = db.relationship('User', foreign_keys=[user_id])
    work_order = db.relationship('WorkOrder', backref=db.backref('labor_entries', lazy=True, order_by='WorkOrderLabor.work_date'))
