"""Detalle de consumo de refacciones/consumibles por actividad, equipo y periodo."""
from datetime import datetime

from app import db


class ConsumptionRecord(db.Model):
    __tablename__ = 'consumption_records'

    id = db.Column(db.Integer, primary_key=True)
    spare_part_id = db.Column(db.Integer, db.ForeignKey('spare_parts.id'), nullable=False, index=True)
    quantity = db.Column(db.Numeric(12, 3), nullable=False)
    activity_id = db.Column(db.Integer, db.ForeignKey('preventive_activities.id', ondelete='SET NULL'), nullable=True)
    group_id = db.Column(db.Integer, db.ForeignKey('frequency_groups.id', ondelete='SET NULL'), nullable=True)
    equipment_id = db.Column(db.Integer, db.ForeignKey('equipment.id', ondelete='SET NULL'), nullable=True)
    execution_log_id = db.Column(db.Integer, db.ForeignKey('preventive_execution_log.id', ondelete='SET NULL'), nullable=True)
    work_order_id = db.Column(db.Integer, db.ForeignKey('work_orders.id', ondelete='SET NULL'), nullable=True)
    work_type = db.Column(db.String(20), default='preventive')  # preventive | corrective
    unit_cost = db.Column(db.Numeric(20, 4))          # precio unitario en la moneda del artículo
    currency_code = db.Column(db.String(3))           # moneda del precio unitario
    rate_to_base = db.Column(db.Numeric(20, 10))      # tasa a moneda base al momento del consumo
    unit_cost_base = db.Column(db.Numeric(20, 4))     # precio unitario en moneda base (None si no había tasa)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'))
    created_at = db.Column(db.DateTime, default=datetime.utcnow, index=True)

    spare_part = db.relationship('SparePart')
    activity = db.relationship('PreventiveActivity')
    group = db.relationship('FrequencyGroup')
    equipment = db.relationship('Equipment')
    work_order = db.relationship('WorkOrder')
    user = db.relationship('User')
