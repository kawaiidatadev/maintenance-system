from app import db
from datetime import datetime
from enum import Enum

class LineStopStatus(Enum):
    PENDING = 'PENDING'
    DISCARDED = 'DISCARDED'
    CONFIRMED = 'CONFIRMED'
    RESOLVED = 'RESOLVED'

class LineStop(db.Model):
    __tablename__ = 'line_stops'
    id = db.Column(db.Integer, primary_key=True)
    area = db.Column(db.String(100), nullable=False)       # Área o línea afectada (texto, por compatibilidad)
    area_id = db.Column(db.Integer, db.ForeignKey('areas.id'), nullable=True)  # NUEVO
    started_by_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    started_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    initial_comment = db.Column(db.Text)
    status = db.Column(db.Enum(LineStopStatus), default=LineStopStatus.PENDING, nullable=False)

    # Decisiones
    supervisor_decision = db.Column(db.Boolean)
    supervisor_comment = db.Column(db.Text)
    supervisor_decided_at = db.Column(db.DateTime)
    supervisor_id = db.Column(db.Integer, db.ForeignKey('users.id'))

    manager_decision = db.Column(db.Boolean)
    manager_comment = db.Column(db.Text)
    manager_decided_at = db.Column(db.DateTime)
    manager_id = db.Column(db.Integer, db.ForeignKey('users.id'))

    resolved_at = db.Column(db.DateTime)
    resolved_by_id = db.Column(db.Integer, db.ForeignKey('users.id'))
    resolution_comment = db.Column(db.Text)

    total_duration_seconds = db.Column(db.Integer)

    # Relaciones
    started_by = db.relationship('User', foreign_keys=[started_by_id])
    supervisor = db.relationship('User', foreign_keys=[supervisor_id])
    manager = db.relationship('User', foreign_keys=[manager_id])
    resolved_by = db.relationship('User', foreign_keys=[resolved_by_id])
    area_ref = db.relationship('Area', foreign_keys=[area_id])  # NUEVO


class LineStopHistory(db.Model):
    __tablename__ = 'line_stop_history'
    id = db.Column(db.Integer, primary_key=True)
    line_stop_id = db.Column(db.Integer, db.ForeignKey('line_stops.id'), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    user_role = db.Column(db.String(20))
    action = db.Column(db.String(50), nullable=False)
    decision = db.Column(db.Boolean)
    comment = db.Column(db.Text)
    timestamp = db.Column(db.DateTime, default=datetime.utcnow)
    elapsed_seconds = db.Column(db.Integer)

    line_stop = db.relationship('LineStop', backref='history')
    user = db.relationship('User', foreign_keys=[user_id])