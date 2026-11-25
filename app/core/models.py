"""Perfiles, permisos, auditoría e intentos de acceso."""
from datetime import datetime

from app import db


class Profile(db.Model):
    """Perfil de acceso. ``base_role`` es el rol histórico que usan las reglas internas de cada pantalla."""
    __tablename__ = 'profiles'

    id = db.Column(db.Integer, primary_key=True)
    key = db.Column(db.String(40), unique=True, nullable=False)
    name = db.Column(db.String(100), nullable=False)
    description = db.Column(db.String(300))
    base_role = db.Column(db.String(20), nullable=False, default='tecnico')
    color = db.Column(db.String(20), default='secondary')
    is_system = db.Column(db.Boolean, default=False)
    is_active = db.Column(db.Boolean, default=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    permissions = db.relationship('ProfilePermission', backref='profile', cascade='all, delete-orphan')

    def perm_set(self):
        return {(p.module, p.action) for p in self.permissions}


class ProfilePermission(db.Model):
    __tablename__ = 'profile_permissions'

    id = db.Column(db.Integer, primary_key=True)
    profile_id = db.Column(db.Integer, db.ForeignKey('profiles.id', ondelete='CASCADE'), nullable=False)
    module = db.Column(db.String(40), nullable=False)
    action = db.Column(db.String(20), nullable=False)

    __table_args__ = (db.UniqueConstraint('profile_id', 'module', 'action', name='uq_profile_perm'),)


class UserProfile(db.Model):
    """Perfil asignado a un usuario (si no tiene, se usa el perfil de su rol base)."""
    __tablename__ = 'user_profiles'

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id', ondelete='CASCADE'), unique=True, nullable=False)
    profile_id = db.Column(db.Integer, db.ForeignKey('profiles.id', ondelete='CASCADE'), nullable=False)
    assigned_by_id = db.Column(db.Integer, db.ForeignKey('users.id'))
    assigned_at = db.Column(db.DateTime, default=datetime.utcnow)

    user = db.relationship('User', foreign_keys=[user_id], backref=db.backref('profile_link', uselist=False,
                                                                              cascade='all, delete-orphan'))
    profile = db.relationship('Profile')


class AdminSuccessor(db.Model):
    """Personas, en orden, que pueden asumir la administración si el administrador deja la empresa."""
    __tablename__ = 'admin_successors'

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id', ondelete='CASCADE'), unique=True, nullable=False)
    position = db.Column(db.Integer, nullable=False, default=1)
    notes = db.Column(db.String(200))
    created_by_id = db.Column(db.Integer, db.ForeignKey('users.id'))
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    user = db.relationship('User', foreign_keys=[user_id])
    created_by = db.relationship('User', foreign_keys=[created_by_id])


class SyncOperation(db.Model):
    """Operación capturada sin conexión y ya registrada. El identificador único evita duplicados."""
    __tablename__ = 'sync_operations'

    id = db.Column(db.Integer, primary_key=True)
    op_id = db.Column(db.String(40), unique=True, nullable=False)
    kind = db.Column(db.String(30), nullable=False)
    target_table = db.Column(db.String(40), nullable=False)
    target_id = db.Column(db.Integer, nullable=False)
    username = db.Column(db.String(80))
    created_at = db.Column(db.DateTime, default=datetime.utcnow)


class AuditLog(db.Model):
    __tablename__ = 'audit_logs'

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True)
    username = db.Column(db.String(80))
    category = db.Column(db.String(40), index=True)   # security, settings, backup, reset, users…
    action = db.Column(db.String(80), nullable=False)
    details = db.Column(db.Text)
    ip_address = db.Column(db.String(64))
    created_at = db.Column(db.DateTime, default=datetime.utcnow, index=True)

    user = db.relationship('User')


class LoginAttempt(db.Model):
    __tablename__ = 'login_attempts'

    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(120), index=True)
    ip_address = db.Column(db.String(64))
    success = db.Column(db.Boolean, default=False)
    method = db.Column(db.String(20))  # ldap | local
    created_at = db.Column(db.DateTime, default=datetime.utcnow, index=True)
