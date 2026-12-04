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

    # Foto de perfil
    profile_picture = db.Column(db.String(200), nullable=True, comment='Ruta de la foto de perfil')

    # Datos que entregó el directorio (bloqueados en SAMI) y cuándo
    ldap_fields = db.Column(db.String(200), nullable=True)
    ldap_synced_at = db.Column(db.DateTime, nullable=True)

    # Cuenta retirada por un administrador: conserva su historial pero no aparece ni puede entrar
    deleted_at = db.Column(db.DateTime, nullable=True)

    # Último acceso
    last_login = db.Column(db.DateTime, nullable=True, comment='Última fecha y hora de inicio de sesión')
    last_seen_at = db.Column(db.DateTime, nullable=True)     # última pantalla pedida (monitoreo de conexiones)
    last_seen_ip = db.Column(db.String(45))
    last_seen_device = db.Column(db.String(20))

    # Área (relación con áreas)
    area = db.Column(db.String(100), nullable=True, comment='Área o línea de producción (texto libre)')
    area_id = db.Column(db.Integer, db.ForeignKey('areas.id'), nullable=True, comment='Área normalizada (jerárquica)')
    shift = db.Column(db.String(30), nullable=True)          # turno (capacidad)
    skills = db.Column(db.String(300), nullable=True)        # especialidades, separadas por coma
    weekly_hours = db.Column(db.Float, nullable=True)        # horas disponibles por semana

    # Estado
    is_active = db.Column(db.Boolean, default=True)

    # ============================================
    # LICENCIA Y SUSCRIPCIÓN
    # ============================================
    license_type = db.Column(db.String(20), default='free', comment='free / unlimited')
    license_expires_at = db.Column(db.DateTime, nullable=True, comment='Fecha de expiración de la licencia ilimitada')

    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    # Relación con área normalizada (opcional)
    assigned_area = db.relationship('Area', foreign_keys=[area_id], backref='users')

    # ============================================
    # RELACIÓN CON PREFERENCIAS DE MONEDA
    # ============================================
    # (Si tienes relación con user_currency_preferences, descomenta esta línea)
    # currency_preference = db.relationship('UserCurrencyPreference', backref='user_pref', uselist=False)

    def set_password(self, password):
        """Sólo para pruebas y desarrollo: la aplicación instalada no usa contraseñas propias."""
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        """Verifica la contraseña"""
        return check_password_hash(self.password_hash, password)

    # ============================================
    # PROPIEDADES DE ROL
    # ============================================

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

    # ============================================
    # PROPIEDADES DE FOTO DE PERFIL
    # ============================================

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

    # ============================================
    # PROPIEDADES DE LICENCIA
    # ============================================

    @property
    def has_unlimited_license(self):
        """
        Verifica si el usuario tiene licencia ilimitada activa.
        Retorna True si:
        - license_type es 'unlimited'
        - license_expires_at no es None
        - license_expires_at es mayor a la fecha actual
        """
        if self.license_type != 'unlimited':
            return False
        if self.license_expires_at is None:
            return False
        return self.license_expires_at > datetime.utcnow()

    @property
    def license_status(self):
        """
        Retorna el estado de la licencia:
        - 'active': licencia ilimitada activa
        - 'expired': licencia expirada
        - 'free': usuario gratuito
        """
        if self.license_type == 'free':
            return 'free'
        if self.license_expires_at and self.license_expires_at > datetime.utcnow():
            return 'active'
        return 'expired'

    @property
    def license_days_left(self):
        """
        Retorna los días restantes de licencia.
        Retorna None si:
        - license_type es 'free'
        - license_expires_at es None
        - license_expires_at ya expiró
        """
        if self.license_type == 'free':
            return None
        if self.license_expires_at is None:
            return None
        delta = self.license_expires_at - datetime.utcnow()
        if delta.total_seconds() <= 0:
            return None
        return delta.days

    @property
    def license_is_expired(self):
        """Retorna True si la licencia está expirada."""
        return self.license_status == 'expired'

    @property
    def license_is_warning(self):
        """
        Retorna True si la licencia está activa pero faltan menos de 7 días.
        Útil para mostrar advertencias en el dashboard.
        """
        if self.license_status != 'active':
            return False
        days = self.license_days_left
        return days is not None and days <= 7

    @property
    def license_formatted_expiry(self):
        """
        Retorna la fecha de expiración formateada para mostrar en templates.
        """
        if self.license_expires_at:
            return self.license_expires_at.strftime('%d/%m/%Y')
        return None

    def activate_unlimited_license(self, days=30):
        """
        Activa la licencia ilimitada por la cantidad de días especificada.
        Args:
            days: int - Número de días de vigencia (por defecto 30)
        """
        self.license_type = 'unlimited'
        self.license_expires_at = datetime.utcnow() + timedelta(days=days)

    def extend_license(self, days=30):
        """
        Extiende la licencia actual sumando días a la fecha de expiración.
        Si no tiene licencia activa, la activa por los días especificados.
        Args:
            days: int - Número de días a extender (por defecto 30)
        """
        from datetime import timedelta
        if self.license_type == 'unlimited' and self.license_expires_at:
            # Si ya está activa, sumar días
            self.license_expires_at = self.license_expires_at + timedelta(days=days)
        else:
            # Si no está activa, activarla
            self.license_type = 'unlimited'
            self.license_expires_at = datetime.utcnow() + timedelta(days=days)

    def deactivate_license(self):
        """Desactiva la licencia (vuelve a modo gratuito)"""
        self.license_type = 'free'
        self.license_expires_at = None

    # ============================================
    # REPRESENTACIÓN
    # ============================================

    def __repr__(self):
        return f'<User {self.username} ({self.full_name or self.username})>'