"""Vinculación de celulares: QR de un solo uso y dispositivos ligados a un técnico."""
from datetime import datetime

from app import db


class MobilePairing(db.Model):
    """QR de vinculación. Sólo se guarda la huella del código (nunca el código), sirve una vez y caduca."""
    __tablename__ = 'mobile_pairings'

    id = db.Column(db.Integer, primary_key=True)
    token_hash = db.Column(db.String(64), unique=True, nullable=False, index=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)        # técnico que usará el celular
    created_by_id = db.Column(db.Integer, db.ForeignKey('users.id'))
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    expires_at = db.Column(db.DateTime, nullable=False)
    used_at = db.Column(db.DateTime)
    device_id = db.Column(db.Integer, db.ForeignKey('mobile_devices.id'))

    user = db.relationship('User', foreign_keys=[user_id])
    created_by = db.relationship('User', foreign_keys=[created_by_id])

    @property
    def state(self):
        if self.used_at:
            return 'usado'
        return 'vencido' if self.expires_at < datetime.utcnow() else 'vigente'


class MobileDevice(db.Model):
    """Celular ligado a un técnico. La llave sólo vive en el celular; aquí se guarda su huella."""
    __tablename__ = 'mobile_devices'

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False, index=True)
    key_hash = db.Column(db.String(64), unique=True, nullable=False, index=True)
    name = db.Column(db.String(120))
    user_agent = db.Column(db.String(300))
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    last_seen_at = db.Column(db.DateTime)
    last_sync_at = db.Column(db.DateTime)
    synced_ops = db.Column(db.Integer, nullable=False, default=0)
    revoked_at = db.Column(db.DateTime)
    revoked_by_id = db.Column(db.Integer, db.ForeignKey('users.id'))

    user = db.relationship('User', foreign_keys=[user_id])

    @property
    def active(self):
        return self.revoked_at is None
