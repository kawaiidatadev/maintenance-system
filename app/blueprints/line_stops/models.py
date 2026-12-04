# app/blueprints/line_stops/models.py

from app import db
from datetime import datetime, timedelta
from enum import Enum
from app.blueprints.line_stops.membership import ls_role, member_ids  # roles propios del módulo
from app.blueprints.line_stops.catalog import LineStopCause, LineStopPosition  # noqa: F401 (crea las tablas)


class LineStopStatus(Enum):
    PENDING = 'PENDING'
    DISCARDED = 'DISCARDED'
    CONFIRMED = 'CONFIRMED'
    RESOLVED = 'RESOLVED'


class LineStop(db.Model):
    __tablename__ = 'line_stops'
    id = db.Column(db.Integer, primary_key=True)
    area = db.Column(db.String(100), nullable=False)       # Área o línea afectada (texto, por compatibilidad)
    area_id = db.Column(db.Integer, db.ForeignKey('areas.id'), nullable=True)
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

    # Nuevos campos para almacenar horas de paro (downtime)
    downtime_hours = db.Column(db.Float, default=0)  # 🔥 NUEVO: horas de paro calculadas

    # Folio y OT que atendió el paro (v2.20)
    number = db.Column(db.String(20), index=True)
    work_order_id = db.Column(db.Integer, db.ForeignKey('work_orders.id'), nullable=True)
    work_order = db.relationship('WorkOrder', foreign_keys=[work_order_id])

    # Causa y detonante (v2.21): por qué se paró la línea y qué registro de mantenimiento lo provocó
    cause_key = db.Column(db.String(40), index=True)
    is_maintenance = db.Column(db.Boolean)              # la causa compete a mantenimiento
    trigger_type = db.Column(db.String(20))             # equipment | component | tool | spare_part | work_order | incident
    trigger_id = db.Column(db.Integer)
    trigger_label = db.Column(db.String(200))           # código y nombre al momento del paro (por si cambian)
    machine_state = db.Column(db.String(20))            # detenida | con_falla
    incident_id = db.Column(db.Integer, db.ForeignKey('incidents.id'), nullable=True)
    incident = db.relationship('Incident', foreign_keys=[incident_id])

    @property
    def cause(self):
        from app.blueprints.line_stops.catalog import cause_by_key
        return cause_by_key(self.cause_key)

    @property
    def trigger_url(self):
        from app.blueprints.line_stops.causes import trigger_url
        return trigger_url(self.trigger_type, self.trigger_id)

    # Relaciones
    started_by = db.relationship('User', foreign_keys=[started_by_id])
    supervisor = db.relationship('User', foreign_keys=[supervisor_id])
    manager = db.relationship('User', foreign_keys=[manager_id])
    resolved_by = db.relationship('User', foreign_keys=[resolved_by_id])
    area_ref = db.relationship('Area', foreign_keys=[area_id])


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


# ==============================================
# MODELOS PARA ALERTAS PERSONALIZADAS
# ==============================================

class CustomAlert(db.Model):
    __tablename__ = 'custom_alerts'

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    description = db.Column(db.Text, nullable=True)

    # ==========================================
    # CONFIGURACIÓN DEL PERÍODO DE DATOS A EVALUAR (CANTIDAD)
    # ==========================================
    period_type = db.Column(
        db.Enum('daily', 'weekly', 'monthly', 'custom'),
        nullable=False,
        default='monthly'
    )
    period_days = db.Column(db.Integer, nullable=True)

    # ==========================================
    # FRECUENCIA DE REVISIÓN (INTERVALO DEL SCHEDULER)
    # ==========================================
    review_frequency_unit = db.Column(
        db.Enum('minutes', 'hours', 'days', 'weeks'),
        nullable=False,
        default='hours'
    )
    review_frequency_value = db.Column(
        db.Integer,
        nullable=False,
        default=6
    )

    # ==========================================
    # CONDICIÓN POR CANTIDAD DE PAROS
    # ==========================================
    threshold = db.Column(db.Integer, nullable=False, default=1)
    comparison = db.Column(
        db.Enum('>=', '>', '=', '<='),
        nullable=False,
        default='>='
    )

    # ==========================================
    # CONDICIÓN POR TIEMPO ACUMULADO
    # ==========================================
    condition_type = db.Column(
        db.Enum('count', 'time'),
        nullable=False,
        default='count'
    )

    time_threshold = db.Column(db.Float, nullable=True)  # en horas
    time_comparison = db.Column(
        db.Enum('>=', '>', '=', '<='),
        nullable=True,
        default='>='
    )
    time_period_type = db.Column(
        db.Enum('daily', 'weekly', 'monthly', 'custom'),
        nullable=True,
        default='daily'
    )
    time_period_days = db.Column(db.Integer, nullable=True)

    # ==========================================
    # ÁMBITO DE APLICACIÓN (GLOBAL / ÁREA)
    # ==========================================
    scope_type = db.Column(
        db.Enum('global', 'area'),
        nullable=False,
        default='global'
    )
    scope_id = db.Column(db.Integer, nullable=True)

    # ==========================================
    # ❌ ELIMINADO: custom_days_enabled y custom_days
    # (estos campos no existen en la base de datos)
    # ==========================================

    # ==========================================
    # ESTADO Y CONTROL
    # ==========================================
    is_active = db.Column(db.Boolean, default=True)
    last_notification_at = db.Column(db.DateTime, nullable=True)
    last_evaluated_at = db.Column(db.DateTime, nullable=True)

    last_check_status = db.Column(
        db.Enum('pending', 'success', 'failure'),
        default='pending',
        nullable=False
    )
    last_check_message = db.Column(db.String(255), nullable=True)

    # ==========================================
    # AUDITORÍA
    # ==========================================
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    created_by_id = db.Column(db.Integer, db.ForeignKey('users.id'))

    # ==========================================
    # RELACIONES
    # ==========================================
    recipients = db.relationship(
        'CustomAlertRecipient',
        backref='alert',
        lazy='dynamic',
        cascade='all, delete-orphan'
    )
    created_by = db.relationship('User', foreign_keys=[created_by_id])

    def __repr__(self):
        return f'<CustomAlert {self.name}>'

    def get_review_interval_seconds(self):
        """Calcula los segundos del intervalo de revisión."""
        if self.review_frequency_unit == 'minutes':
            return self.review_frequency_value * 60
        elif self.review_frequency_unit == 'hours':
            return self.review_frequency_value * 3600
        elif self.review_frequency_unit == 'days':
            return self.review_frequency_value * 86400
        elif self.review_frequency_unit == 'weeks':
            return self.review_frequency_value * 604800
        return 21600  # 6 horas por defecto

    def get_review_interval_description(self):
        """Devuelve una descripción legible del intervalo de revisión."""
        unit_map = {
            'minutes': 'minutos',
            'hours': 'horas',
            'days': 'días',
            'weeks': 'semanas'
        }
        unit_text = unit_map.get(self.review_frequency_unit, 'horas')
        return f"cada {self.review_frequency_value} {unit_text}"

    def get_period_start(self, period_type, period_days, end_date):
        """Calcula la fecha de inicio del período según la configuración."""
        if isinstance(end_date, datetime):
            end_date = end_date.replace(hour=23, minute=59, second=59, microsecond=999999)

        if period_type == 'daily':
            return end_date.replace(hour=0, minute=0, second=0, microsecond=0)
        elif period_type == 'weekly':
            return end_date - timedelta(days=end_date.weekday())
        elif period_type == 'monthly':
            return end_date.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        elif period_type == 'custom' and period_days:
            return end_date - timedelta(days=period_days)
        return end_date - timedelta(days=30)

    def get_active_period_config(self):
        """Retorna la configuración de período activa según el tipo de condición."""
        if self.condition_type == 'time':
            return {
                'period_type': self.time_period_type or 'daily',
                'period_days': self.time_period_days
            }
        return {
            'period_type': self.period_type,
            'period_days': self.period_days
        }

    def get_active_threshold(self):
        """Retorna el umbral activo según el tipo de condición."""
        if self.condition_type == 'time':
            return self.time_threshold or 0
        return self.threshold or 0

    def get_active_comparison(self):
        """Retorna la comparación activa según el tipo de condición."""
        if self.condition_type == 'time':
            return self.time_comparison or '>='
        return self.comparison

    def get_metric_label(self):
        """Retorna la etiqueta de la métrica activa."""
        if self.condition_type == 'time':
            return 'horas'
        return 'paros'

    def get_metric_unit(self):
        """Retorna la unidad de la métrica activa."""
        if self.condition_type == 'time':
            return 'h'
        return 'paros'

    def get_scope_display(self):
        """Retorna una descripción legible del alcance."""
        if self.scope_type == 'global':
            return '🌍 Global (todas las áreas)'
        elif self.scope_type == 'area' and self.scope_id:
            from app.models.areas import Area
            area = Area.query.get(self.scope_id)
            return f'📍 Área: {area.name if area else "Desconocida"}'
        return 'No definido'

    def get_recipients_for_scope(self):
        """
        🔥 Obtiene los usuarios destinatarios según el alcance de la alerta.
        - Si es global: retorna todos los usuarios con roles de supervisión/gerencia.
        - Si es área: retorna supervisores y gerentes del área y sus subáreas.
        """
        from app.models.user import User
        from app.models.areas import Area, AreaResponsible

        if self.scope_type == 'global':
            # Usuarios con roles de supervisión o gerencia (activos)
            return User.query.filter(
                User.is_active == True,
                User.id.in_(member_ids(['supervisor', 'manager', 'admin']) or [0])
            ).all()

        elif self.scope_type == 'area' and self.scope_id:
            # Obtener supervisores y gerentes del área (incluyendo subáreas)
            from app.blueprints.line_stops.services import get_supervisors_by_area, get_managers_by_area_hierarchy

            supervisors = get_supervisors_by_area(self.scope_id)
            managers = get_managers_by_area_hierarchy(self.scope_id)

            # Combinar y eliminar duplicados
            all_users = set(supervisors) | set(managers)
            return [u for u in all_users if u.is_active]

        return []

    def should_notify(self):
        """
        🔥 Verifica si debe notificar según el intervalo de revisión y el último envío.
        """
        if not self.is_active:
            return False

        if not self.last_notification_at:
            return True

        # Calcular el intervalo de revisión en segundos
        interval_seconds = self.get_review_interval_seconds()
        time_since_last = (datetime.utcnow() - self.last_notification_at).total_seconds()

        return time_since_last >= interval_seconds


class CustomAlertRecipient(db.Model):
    __tablename__ = 'custom_alert_recipients'

    id = db.Column(db.Integer, primary_key=True)
    alert_id = db.Column(db.Integer, db.ForeignKey('custom_alerts.id'), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)

    user = db.relationship('User', foreign_keys=[user_id])

    __table_args__ = (db.UniqueConstraint('alert_id', 'user_id', name='uq_alert_recipient'),)

    def __repr__(self):
        return f'<CustomAlertRecipient alert={self.alert_id} user={self.user_id}>'