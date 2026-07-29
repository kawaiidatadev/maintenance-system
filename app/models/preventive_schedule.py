# app/models/preventive_schedule.py

from app import db
from datetime import datetime, date, timedelta
from dateutil.relativedelta import relativedelta


class PreventiveSchedule(db.Model):
    __tablename__ = 'preventive_schedules'

    id = db.Column(db.Integer, primary_key=True)

    # Relación con grupo (NUEVO, principal)
    group_id = db.Column(db.Integer, db.ForeignKey('frequency_groups.id'), nullable=True)
    group = db.relationship('FrequencyGroup', backref='schedules')

    # Relación con actividad individual (legacy, puede ser null)
    activity_id = db.Column(db.Integer, db.ForeignKey('preventive_activities.id'), nullable=True)
    activity = db.relationship('PreventiveActivity')

    equipment_id = db.Column(db.Integer, db.ForeignKey('equipment.id'), nullable=True)
    equipment = db.relationship('Equipment')

    # ============================================================
    # FECHAS CLAVE
    # ============================================================
    last_execution_date = db.Column(db.DateTime, nullable=True)
    last_execution_notes = db.Column(db.Text)
    next_due_date = db.Column(db.DateTime, nullable=False)

    # Para mantenimiento basado en horas (opcional)
    last_counter_value = db.Column(db.Float, default=0)
    next_due_hours = db.Column(db.Float)

    # Reprogramación
    is_postponed = db.Column(db.Boolean, default=False)
    postpone_reason = db.Column(db.Text)
    postponed_by_id = db.Column(db.Integer, db.ForeignKey('users.id'))
    postponed_by = db.relationship('User')

    status = db.Column(db.String(20), default='pending')
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, onupdate=datetime.utcnow)

    # ============================================================
    # RELACIÓN CON HISTÓRICO
    # ============================================================
    history = db.relationship('ScheduleHistory', backref='schedule', lazy='dynamic', cascade='all, delete-orphan')

    # ============================================================
    # MÉTODOS PRINCIPALES
    # ============================================================

    def compute_next_due(self, real_execution_date=None):
        """
        Calcula la próxima fecha según la frecuencia del grupo (si existe) o de la actividad.

        Args:
            real_execution_date: date o datetime - Fecha base para el cálculo

        Returns:
            datetime - Próxima fecha calculada o None
        """
        base_date = real_execution_date if real_execution_date else self.last_execution_date
        if not base_date:
            return None

        # Si es datetime, extraer solo la fecha (sin hora)
        if isinstance(base_date, datetime):
            base_date = base_date.date()
        elif isinstance(base_date, str):
            base_date = datetime.strptime(base_date, '%Y-%m-%d').date()

        # Obtener frecuencia
        if self.group_id and self.group:
            freq_type = self.group.freq_type
            freq_value = self.group.freq_value
        elif self.activity_id and self.activity:
            freq_type = self.activity.freq_type
            freq_value = self.activity.freq_value
        else:
            return None

        # Calcular nueva fecha
        if freq_type == 'days':
            next_date = base_date + timedelta(days=freq_value)
        elif freq_type == 'weeks':
            next_date = base_date + timedelta(weeks=freq_value)
        elif freq_type == 'months':
            next_date = base_date + relativedelta(months=freq_value)
        elif freq_type == 'years':
            next_date = base_date + relativedelta(years=freq_value)
        else:
            next_date = base_date + timedelta(days=30)

        # Convertir a datetime al inicio del día (sin zona horaria)
        return datetime.combine(next_date, datetime.min.time())

    def update_execution_date(self, new_date, user_id, notes=None, force_next_date=None):
        """
        Actualiza la última fecha de ejecución y recalcula la próxima fecha.
        Registra el cambio en el histórico.
        """
        import logging
        logger = logging.getLogger(__name__)

        # Normalizar new_date a date si es datetime
        if isinstance(new_date, datetime):
            new_date_obj = new_date.date()
        elif isinstance(new_date, date):
            new_date_obj = new_date
        else:
            new_date_obj = datetime.strptime(str(new_date), '%Y-%m-%d').date()

        old_execution_date = self.last_execution_date
        old_next_date = self.next_due_date

        # 🔍 LOG: Valores antes de actualizar
        logger.info(
            f"🔍 update_execution_date - ANTES: last_execution_date={self.last_execution_date}, next_due_date={self.next_due_date}")
        logger.info(f"🔍 update_execution_date - NUEVA FECHA: {new_date_obj}")

        # Guardar como datetime al inicio del día (UTC)
        self.last_execution_date = datetime.combine(new_date_obj, datetime.min.time())

        if notes:
            self.last_execution_notes = notes

        # Calcular nueva próxima fecha
        if force_next_date:
            if isinstance(force_next_date, datetime):
                force_date_obj = force_next_date.date()
            elif isinstance(force_next_date, date):
                force_date_obj = force_next_date
            else:
                force_date_obj = datetime.strptime(str(force_next_date), '%Y-%m-%d').date()
            self.next_due_date = datetime.combine(force_date_obj, datetime.min.time())
        else:
            calculated = self.compute_next_due(new_date_obj)
            self.next_due_date = calculated if calculated else self.next_due_date

        # Actualizar estado
        self.status = 'completed' if self.next_due_date else 'pending'
        self.updated_at = datetime.utcnow()

        # 🔍 LOG: Valores después de actualizar
        logger.info(
            f"🔍 update_execution_date - DESPUÉS: last_execution_date={self.last_execution_date}, next_due_date={self.next_due_date}")

        # Registrar en histórico
        history = ScheduleHistory(
            schedule_id=self.id,
            changed_by_id=user_id,
            old_last_execution_date=old_execution_date,
            new_last_execution_date=self.last_execution_date,
            old_next_date=old_next_date,
            new_next_date=self.next_due_date,
            notes=notes
        )
        db.session.add(history)
        db.session.commit()

        logger.info(f"✅ update_execution_date - HISTÓRICO CREADO: {history.id}")

        return history

    def postpone(self, days, user_id, reason=None):
        """
        Reprograma la próxima fecha sumando días.
        """
        if not self.next_due_date:
            return False

        old_next_date = self.next_due_date
        self.next_due_date = self.next_due_date + timedelta(days=days)
        self.is_postponed = True
        self.postpone_reason = reason or f'Reprogramado {days} días'
        self.postponed_by_id = user_id
        self.updated_at = datetime.utcnow()

        # Registrar en histórico
        history = ScheduleHistory(
            schedule_id=self.id,
            changed_by_id=user_id,
            old_next_date=old_next_date,
            new_next_date=self.next_due_date,
            notes=f'Reprogramado +{days} días. Motivo: {reason or "No especificado"}'
        )
        db.session.add(history)
        db.session.commit()

        return True

    def mark_as_executed(self, user_id, execution_date=None, notes=None):
        """
        Marca la tarea como ejecutada (método simplificado).
        """
        if not execution_date:
            execution_date = datetime.utcnow()

        return self.update_execution_date(execution_date, user_id, notes)

    # ============================================================
    # PROPIEDADES AUXILIARES
    # ============================================================

    @property
    def days_left(self):
        """Días restantes hasta la próxima fecha (redondeados)"""
        if not self.next_due_date:
            return None
        today = datetime.utcnow().date()
        delta = (self.next_due_date.date() - today).days
        return max(0, delta)

    @property
    def is_overdue(self):
        """Verifica si la tarea está vencida"""
        if not self.next_due_date:
            return False
        return datetime.utcnow() > self.next_due_date

    @property
    def is_pending(self):
        """Verifica si la tarea está pendiente"""
        return self.status == 'pending'

    @property
    def is_completed(self):
        """Verifica si la tarea está completada"""
        return self.status == 'completed'

    @property
    def status_class(self):
        """Clase CSS para el estado"""
        if self.is_overdue:
            return 'danger'
        elif self.days_left is not None and self.days_left <= 3:
            return 'warning'
        elif self.days_left is not None and self.days_left <= 7:
            return 'info'
        elif self.is_completed:
            return 'success'
        return 'secondary'

    @property
    def status_text(self):
        """Texto del estado"""
        if self.is_overdue:
            return 'Vencido'
        elif self.days_left is not None and self.days_left <= 3:
            return '¡Próximo!'
        elif self.days_left is not None and self.days_left <= 7:
            return 'Programado'
        elif self.is_completed:
            return 'Completado'
        return 'Pendiente'

    @property
    def last_execution_date_formatted(self):
        """Retorna la última fecha de ejecución formateada"""
        from app.utils import format_datetime
        return format_datetime(self.last_execution_date) if self.last_execution_date else None

    @property
    def next_due_date_formatted(self):
        """Retorna la próxima fecha formateada"""
        from app.utils import format_datetime
        return format_datetime(self.next_due_date) if self.next_due_date else None

    def get_history_count(self):
        """Número de registros en el histórico"""
        return self.history.count()

    def __repr__(self):
        return f'<PreventiveSchedule {self.id} - {self.equipment.code if self.equipment else "Sin equipo"}>'


# ============================================================
# MODELO DE HISTÓRICO
# ============================================================

class ScheduleHistory(db.Model):
    """Histórico de cambios en las fechas de mantenimiento"""
    __tablename__ = 'schedule_history'

    id = db.Column(db.Integer, primary_key=True)
    schedule_id = db.Column(db.Integer, db.ForeignKey('preventive_schedules.id'), nullable=False)
    changed_by_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    changed_at = db.Column(db.DateTime, default=datetime.utcnow)

    old_last_execution_date = db.Column(db.DateTime, nullable=True)
    new_last_execution_date = db.Column(db.DateTime, nullable=True)
    old_next_date = db.Column(db.DateTime, nullable=True)
    new_next_date = db.Column(db.DateTime, nullable=True)
    notes = db.Column(db.Text, nullable=True)

    changed_by = db.relationship('User')

    @property
    def change_summary(self):
        """Resumen del cambio para mostrar"""
        parts = []
        if self.old_last_execution_date != self.new_last_execution_date:
            old = self.old_last_execution_date.strftime('%d/%m/%Y') if self.old_last_execution_date else 'N/A'
            new = self.new_last_execution_date.strftime('%d/%m/%Y') if self.new_last_execution_date else 'N/A'
            parts.append(f"Última ejecución: {old} → {new}")
        if self.old_next_date != self.new_next_date:
            old = self.old_next_date.strftime('%d/%m/%Y') if self.old_next_date else 'N/A'
            new = self.new_next_date.strftime('%d/%m/%Y') if self.new_next_date else 'N/A'
            parts.append(f"Próxima fecha: {old} → {new}")
        return "; ".join(parts) if parts else "Sin cambios"

    @property
    def changed_by_name(self):
        """Nombre del usuario que hizo el cambio"""
        return self.changed_by.username if self.changed_by else 'Sistema'

    def __repr__(self):
        return f'<ScheduleHistory {self.id} - Schedule {self.schedule_id}>'