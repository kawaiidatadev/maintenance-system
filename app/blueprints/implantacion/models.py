from datetime import datetime

from app import db


class ImplStep(db.Model):
    """Seguimiento manual de un paso de la ruta (responsable, fecha, evidencia, cierre)."""
    __tablename__ = 'implementation_steps'

    id = db.Column(db.Integer, primary_key=True)
    step_key = db.Column(db.String(40), unique=True, nullable=False)
    status = db.Column(db.String(10))            # done | na | None (automático)
    responsible = db.Column(db.String(120))
    due_date = db.Column(db.Date)
    notes = db.Column(db.Text)
    updated_by_id = db.Column(db.Integer, db.ForeignKey('users.id'))
    updated_by = db.relationship('User')
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class MaintenanceAudit(db.Model):
    """Auditoría de mantenimiento: respuestas, calificación por área y línea base de indicadores."""
    __tablename__ = 'maintenance_audits'

    id = db.Column(db.Integer, primary_key=True)
    answers = db.Column(db.JSON)
    scores = db.Column(db.JSON)
    total = db.Column(db.Float)
    baseline = db.Column(db.JSON)
    notes = db.Column(db.Text)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'))
    user = db.relationship('User')
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
