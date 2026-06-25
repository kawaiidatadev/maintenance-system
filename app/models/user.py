from app import db
from flask_login import UserMixin
from datetime import datetime
from werkzeug.security import generate_password_hash, check_password_hash


class User(UserMixin, db.Model):
    __tablename__ = 'users'

    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False)
    email = db.Column(db.String(120), unique=True, nullable=False)
    password_hash = db.Column(db.String(200), nullable=False)
    role = db.Column(db.String(20), default='tecnico')

    # Datos personales
    full_name = db.Column(db.String(150), nullable=True, comment='Nombre completo del usuario')
    phone = db.Column(db.String(20), nullable=True, comment='Teléfono fijo')
    mobile_phone = db.Column(db.String(20), nullable=True, comment='Teléfono móvil')
    department = db.Column(db.String(100), nullable=True, comment='Departamento')

    # Fechas importantes (RH)
    hire_date = db.Column(db.Date, nullable=True, comment='Fecha de ingreso a la empresa')
    birth_date = db.Column(db.Date, nullable=True, comment='Fecha de nacimiento')

    # 🔥 Foto de perfil
    profile_picture = db.Column(db.String(200), nullable=True, comment='Ruta de la foto de perfil')

    # 🔥 Último acceso
    last_login = db.Column(db.DateTime, nullable=True, comment='Última fecha y hora de inicio de sesión')

    # Área (relación con áreas)
    area = db.Column(db.String(100), nullable=True, comment='Área o línea de producción (texto libre)')
    area_id = db.Column(db.Integer, db.ForeignKey('areas.id'), nullable=True, comment='Área normalizada (jerárquica)')

    # Estado
    is_active = db.Column(db.Boolean, default=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    # Relación con área normalizada (opcional)
    assigned_area = db.relationship('Area', foreign_keys=[area_id], backref='users')

    # ============================================
    # RELACIÓN CON PREFERENCIAS DE MONEDA (CORREGIDO)
    # 🔥 Cambiado: backref='user' → backref='user_pref'
    # ============================================

    def set_password(self, password):
        """Establece la contraseña hasheada"""
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        """Verifica la contraseña"""
        return check_password_hash(self.password_hash, password)

    @property
    def role_display(self):
        """Retorna el nombre legible del rol"""
        roles = {
            'admin': 'Administrador',
            'supervisor': 'Supervisor',
            'manager': 'Gerente',
            'line_leader': 'Líder de Línea',
            'tecnico': 'Técnico',
            'viewer': 'Visualizador'
        }
        return roles.get(self.role, self.role)

    @property
    def role_icon(self):
        """Retorna un ícono para cada rol"""
        icons = {
            'admin': 'fas fa-crown',
            'supervisor': 'fas fa-user-check',
            'manager': 'fas fa-user-tie',
            'line_leader': 'fas fa-hard-hat',
            'tecnico': 'fas fa-wrench',
            'viewer': 'fas fa-eye'
        }
        return icons.get(self.role, 'fas fa-user')

    @property
    def has_profile_picture(self):
        """Verifica si el usuario tiene foto de perfil"""
        return bool(self.profile_picture)

    def get_profile_picture_url(self):
        """Retorna la URL de la foto de perfil o None si no tiene"""
        if self.profile_picture:
            from flask import url_for
            return url_for('static', filename=self.profile_picture)
        return None

    def __repr__(self):
        return f'<User {self.username} ({self.full_name or self.username})>'