# app/models/activity_responsible.py
from app import db
from datetime import datetime

class ActivityResponsible(db.Model):
    __tablename__ = 'activity_responsibles'

    id = db.Column(db.Integer, primary_key=True)
    activity_id = db.Column(db.Integer, db.ForeignKey('preventive_activities.id', ondelete='CASCADE'), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id', ondelete='CASCADE'), nullable=False)
    assigned_at = db.Column(db.DateTime, default=datetime.utcnow)
    assigned_by_id = db.Column(db.Integer, db.ForeignKey('users.id'))

    # Relaciones
    activity = db.relationship('PreventiveActivity', back_populates='responsibles')
    user = db.relationship('User', foreign_keys=[user_id])
    assigned_by = db.relationship('User', foreign_keys=[assigned_by_id])

    __table_args__ = (
        db.UniqueConstraint('activity_id', 'user_id', name='uq_activity_responsible'),
    )