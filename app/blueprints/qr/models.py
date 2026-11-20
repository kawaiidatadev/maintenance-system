"""Códigos QR por equipo: token de autenticación de presencia física y bitácora de escaneos."""
import secrets
from datetime import datetime

from app import db


class EquipmentQRToken(db.Model):
    __tablename__ = 'equipment_qr_tokens'

    id = db.Column(db.Integer, primary_key=True)
    equipment_id = db.Column(db.Integer, db.ForeignKey('equipment.id', ondelete='CASCADE'), nullable=False, index=True)
    token = db.Column(db.String(64), unique=True, nullable=False)
    is_active = db.Column(db.Boolean, default=True, nullable=False)
    created_by_id = db.Column(db.Integer, db.ForeignKey('users.id'))
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    revoked_at = db.Column(db.DateTime)

    equipment = db.relationship('Equipment')

    @staticmethod
    def new_token():
        return secrets.token_urlsafe(18)


class QRScanLog(db.Model):
    __tablename__ = 'qr_scan_logs'

    id = db.Column(db.Integer, primary_key=True)
    equipment_id = db.Column(db.Integer, db.ForeignKey('equipment.id', ondelete='CASCADE'), nullable=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    token = db.Column(db.String(64))
    valid = db.Column(db.Boolean, default=True)
    source = db.Column(db.String(20))  # camera_app | web_scanner
    ip_address = db.Column(db.String(64))
    user_agent = db.Column(db.String(300))
    scanned_at = db.Column(db.DateTime, default=datetime.utcnow, index=True)

    equipment = db.relationship('Equipment')
    user = db.relationship('User')
