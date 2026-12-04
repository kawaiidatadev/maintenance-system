# app/models/work_order.py

from app import db
from datetime import datetime
from sqlalchemy import event
import logging

logger = logging.getLogger(__name__)


class WorkOrder(db.Model):
    __tablename__ = 'work_orders'

    id = db.Column(db.Integer, primary_key=True)
    number = db.Column(db.String(20), unique=True, nullable=False)

    # Fase 1: Creación
    equipment_id = db.Column(db.Integer, db.ForeignKey('equipment.id'), nullable=True)
    equipment = db.relationship('Equipment', backref='work_orders')
    problem_description = db.Column(db.Text, nullable=False)
    created_by_id = db.Column(db.Integer, db.ForeignKey('users.id'))
    created_by = db.relationship('User', foreign_keys=[created_by_id])
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    # Fase 2: Asignación
    assigned_to_id = db.Column(db.Integer, db.ForeignKey('users.id'))
    assigned_to = db.relationship('User', foreign_keys=[assigned_to_id])
    assigned_at = db.Column(db.DateTime)

    # Fase 3 y 4: Técnico
    failure_type = db.Column(db.String(50))
    root_cause = db.Column(db.Text)
    work_performed = db.Column(db.Text)
    parts_used = db.Column(db.Text)
    start_date = db.Column(db.DateTime)
    completion_date = db.Column(db.DateTime)

    # Fase 5: Cierre
    resolution_summary = db.Column(db.Text)
    downtime_hours = db.Column(db.Float, default=0)
    downtime_started_at = db.Column(db.DateTime)    # cuándo dejó de operar el equipo (v2.16)
    downtime_ended_at = db.Column(db.DateTime)      # cuándo volvió a estar disponible
    labor_hours = db.Column(db.Float)                 # horas hombre reales (mano de obra)
    estimated_hours = db.Column(db.Float)             # horas hombre estimadas (capacidad)
    cost_center = db.Column(db.String(40))            # centro de costo (se hereda del equipo)
    failure_mode_id = db.Column(db.Integer, db.ForeignKey('catalog_values.id'), nullable=True)   # modo de falla del catálogo
    closed_by_id = db.Column(db.Integer, db.ForeignKey('users.id'))
    closed_by = db.relationship('User', foreign_keys=[closed_by_id])
    closed_at = db.Column(db.DateTime)

    # Para equipos no registrados
    temporary_location = db.Column(db.String(200))
    temporary_description = db.Column(db.String(200))
    needs_equipment_registration = db.Column(db.Boolean, default=False)

    # Estado
    status = db.Column(db.String(20), default='open')

    # Método de gestión integral (prioridad asignada, pendientes, cierre y causa del fallo)
    priority_level = db.Column(db.String(4))          # P0 P1 P2 P3 P4 SEG ESP
    priority_estimated = db.Column(db.String(20))     # urgencia estimada por el solicitante
    priority_due_at = db.Column(db.DateTime)
    pending_reason = db.Column(db.String(20))         # repuesto | parada | otras
    completion_state = db.Column(db.String(20))       # total | provisional | pendiente
    cause_category = db.Column(db.String(30))         # material | operacion | mantenimiento | externa
    failure_mechanism = db.Column(db.String(30))
    detected_at = db.Column(db.DateTime)
    back_in_service_at = db.Column(db.DateTime)
    maintenance_window_id = db.Column(db.Integer)

    # manejo de correos sin internet
    email_sent = db.Column(db.Boolean, default=False)
    email_failed_at = db.Column(db.DateTime, nullable=True)

    # ============================================
    # NUEVOS CAMPOS PARA MANTENIMIENTO PREVENTIVO
    # ============================================
    work_type = db.Column(db.String(20), default='corrective')
    preventive_schedule_id = db.Column(db.Integer, db.ForeignKey('preventive_schedules.id'), nullable=True)
    preventive_schedule = db.relationship(
        'PreventiveSchedule',
        foreign_keys=[preventive_schedule_id],
        backref='work_orders'
    )

    measurements = db.Column(db.JSON, nullable=True)
    # Documento de origen (v2.20): OT preventiva (u otra) en la que se encontró la falla que dio pie a esta OT
    origin_work_order_id = db.Column(db.Integer, db.ForeignKey('work_orders.id'), nullable=True)
    origin_work_order = db.relationship('WorkOrder', remote_side='WorkOrder.id', foreign_keys=[origin_work_order_id],
                                        backref=db.backref('derived_orders', lazy='dynamic'))
    # Evidencias vigentes (las quitadas se conservan, pero no se muestran)
    attachments = db.relationship('Attachment', viewonly=True, lazy=True, order_by='Attachment.uploaded_at',
                                  primaryjoin='and_(WorkOrder.id == Attachment.work_order_id, '
                                              'or_(Attachment.is_deleted.is_(None), Attachment.is_deleted.is_(False)))')

    # ============================================
    # RELACIÓN CON LOG PREVENTIVO (USANDO back_populates)
    # ============================================
    preventive_execution_log = db.relationship(
        'PreventiveExecutionLog',
        uselist=False,
        back_populates='work_order',
        foreign_keys='PreventiveExecutionLog.work_order_id'
    )

    # ============================================
    # NOTA: La relación 'report' ya está definida en WorkOrderReport
    # mediante backref, por lo que NO se declara aquí.
    # ============================================

    # Métodos de permisos
    def can_edit(self, user):
        if user.role in ['admin', 'supervisor']:
            return True
        if self.status == 'in_progress' and self.assigned_to_id == user.id:
            return True
        return False

    def inherit_from_equipment(self):
        if self.equipment is not None and not self.cost_center:
            self.cost_center = self.equipment.cost_center

    def can_start(self, user):
        return self.status == 'assigned' and self.assigned_to_id == user.id

    def can_complete(self, user):
        return self.status == 'in_progress' and self.assigned_to_id == user.id

    def can_close(self, user):
        # Las órdenes preventivas no requieren cierre manual
        if self.work_type == 'preventive':
            return False
        return self.status == 'completed' and user.role in ['admin', 'supervisor']

    @staticmethod
    def generate_number():
        """Siguiente folio de la serie OT (por el número más alto usado, no por conteo: no repite tras huecos)."""
        from app.utils.work_order_utils import generate_work_order_number
        return generate_work_order_number()

    # ============================================================
    # 🔥 VALIDACIÓN DE FECHAS
    # ============================================================

    def validate_dates(self):
        """
        Valida que las fechas sean consistentes entre sí.
        Retorna una lista de errores (vacía si todo está bien).
        """
        errors = []

        # Validación 1: start_date no puede ser anterior a created_at
        if self.start_date and self.created_at and self.start_date < self.created_at:
            errors.append("La fecha de inicio no puede ser anterior a la fecha de creación.")

        # Validación 2: completion_date no puede ser anterior a start_date
        if self.completion_date and self.start_date and self.completion_date < self.start_date:
            errors.append("La fecha de completado no puede ser anterior a la fecha de inicio.")

        # Validación 3: closed_at no puede ser anterior a completion_date
        if self.closed_at and self.completion_date and self.closed_at < self.completion_date:
            errors.append("La fecha de cierre no puede ser anterior a la fecha de completado.")

        # Validación 4: closed_at no puede ser anterior a created_at
        if self.closed_at and self.created_at and self.closed_at < self.created_at:
            errors.append("La fecha de cierre no puede ser anterior a la fecha de creación.")

        # Validación 5: completion_date no puede ser anterior a created_at
        if self.completion_date and self.created_at and self.completion_date < self.created_at:
            errors.append("La fecha de completado no puede ser anterior a la fecha de creación.")

        return errors

    def validate_dates_with_exception(self):
        """
        Valida las fechas y lanza ValueError si hay errores.
        """
        errors = self.validate_dates()
        if errors:
            raise ValueError(" | ".join(errors))

    def before_save(self):
        """
        Se llama antes de insertar/actualizar para validar fechas.
        Lanza ValueError si hay errores.
        """
        self.validate_dates_with_exception()

    def __repr__(self):
        return f'<WorkOrder {self.number}>'


# ============================================================
# 🔥 EVENTOS SQLAlchemy para validación automática
# ============================================================

@event.listens_for(WorkOrder, 'before_insert')
@event.listens_for(WorkOrder, 'before_update')
def validate_work_order_dates(mapper, connection, target):
    """
    Valida las fechas automáticamente antes de insertar o actualizar.
    Si hay errores, lanza ValueError que debe ser capturado en la ruta.
    """
    errors = target.validate_dates()
    if errors:
        error_msg = " | ".join(errors)
        logger.error(f"Validación de fechas fallida para WorkOrder {target.id or 'Nuevo'}: {error_msg}")
        raise ValueError(error_msg)


from sqlalchemy import event as _event


@_event.listens_for(WorkOrder, 'before_insert')
def _wo_cost_center(mapper, connection, target):
    """Una OT nueva toma el centro de costo de su equipo (para cargar el costo donde corresponde)."""
    if target.cost_center or not target.equipment_id:
        return
    from sqlalchemy import text
    row = connection.execute(text('SELECT cost_center FROM equipment WHERE id = :i'), {'i': target.equipment_id}).first()
    if row and row[0]:
        target.cost_center = row[0]
