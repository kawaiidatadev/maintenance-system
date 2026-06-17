# app/blueprints/line_stops/models.py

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
    # 🔥 NUEVA: CONDICIÓN POR TIEMPO ACUMULADO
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
    # ÁMBITO DE APLICACIÓN
    # ==========================================
    scope_type = db.Column(
        db.Enum('global', 'area', 'line'),
        nullable=False,
        default='global'
    )
    scope_id = db.Column(db.Integer, nullable=True)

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
        return 21600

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


class CustomAlertRecipient(db.Model):
    __tablename__ = 'custom_alert_recipients'

    id = db.Column(db.Integer, primary_key=True)
    alert_id = db.Column(db.Integer, db.ForeignKey('custom_alerts.id'), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)

    user = db.relationship('User', foreign_keys=[user_id])

    __table_args__ = (db.UniqueConstraint('alert_id', 'user_id', name='uq_alert_recipient'),)