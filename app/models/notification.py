from app import db
from datetime import datetime

class Notification(db.Model):
    __tablename__ = 'notifications'

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    user = db.relationship('User', foreign_keys=[user_id])
    rule_id = db.Column(db.Integer, db.ForeignKey('notification_rules.id'))
    rule = db.relationship('NotificationRule', foreign_keys=[rule_id])
    title = db.Column(db.String(200), nullable=False)
    message = db.Column(db.Text, nullable=False)
    is_read = db.Column(db.Boolean, default=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    link = db.Column(db.String(500))
    related_id = db.Column(db.Integer)
    last_sent_at = db.Column(db.DateTime)
    in_app = db.Column(db.Boolean, default=True)   # v2.21: False = sólo se envió por correo (no va a la campanita)

    def mark_as_read(self):
        self.is_read = True
        db.session.commit()

    def __repr__(self):
        return f'<Notification {self.title}>'


class NotificationDigestItem(db.Model):
    """Aviso que espera el resumen diario por correo (v2.21)."""
    __tablename__ = 'notification_digest_items'

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False, index=True)
    rule_id = db.Column(db.Integer, db.ForeignKey('notification_rules.id'))
    title = db.Column(db.String(200), nullable=False)
    message = db.Column(db.Text)
    link = db.Column(db.String(500))
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    sent_at = db.Column(db.DateTime, index=True)

    user = db.relationship('User', foreign_keys=[user_id])
    rule = db.relationship('NotificationRule', foreign_keys=[rule_id])
