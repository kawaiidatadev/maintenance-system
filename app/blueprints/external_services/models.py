from app import db
from datetime import datetime


class ExternalService(db.Model):
    __tablename__ = 'external_services'

    id = db.Column(db.Integer, primary_key=True)
    code = db.Column(db.String(20), unique=True, nullable=False)  # código único (ej. SX-2025-0001)
    title = db.Column(db.String(200), nullable=False)
    description = db.Column(db.Text, nullable=True)

    provider_name = db.Column(db.String(200), nullable=True)
    supplier_id = db.Column(db.Integer, db.ForeignKey('suppliers.id'), nullable=True)
    provider_contact = db.Column(db.String(100), nullable=True)
    cost = db.Column(db.Numeric(20, 16), nullable=True)  # costo total (20 dígitos, 16 decimales)

    # Campos de moneda
    currency_code = db.Column(db.String(3), db.ForeignKey('currencies.code'), nullable=True,
                              comment='Moneda original del costo')
    exchange_rate_to_base = db.Column(db.Numeric(20, 10), nullable=True,
                                      comment='Tasa de cambio de currency_code a moneda base en el momento del registro')
    base_amount = db.Column(db.Numeric(20, 16), nullable=True, comment='Monto convertido a moneda base (opcional)')

    start_date = db.Column(db.Date, nullable=True)
    end_date = db.Column(db.Date, nullable=True)

    affects_ram = db.Column(db.Boolean, default=False)
    equipment_id = db.Column(db.Integer, db.ForeignKey('equipment.id'), nullable=True)

    # ============================================================
    # 🔥 RELACIÓN CON ORDEN DE TRABAJO (mejorada)
    # ============================================================
    work_order_id = db.Column(db.Integer, db.ForeignKey('work_orders.id'), nullable=True)  # OT generada al finalizar
    work_order_generated = db.Column(db.Boolean,
                                     default=False)  # True si se generó automáticamente, False si se vinculó manualmente

    status = db.Column(db.Enum('en_proceso', 'finalizado', name='external_service_status'), default='en_proceso')
    is_deleted = db.Column(db.Boolean, default=False)  # Soft delete

    created_by_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    # Relaciones
    equipment = db.relationship('Equipment', foreign_keys=[equipment_id], backref='external_services')
    work_order = db.relationship('WorkOrder', foreign_keys=[work_order_id], backref='external_service')
    created_by = db.relationship('User', foreign_keys=[created_by_id])

    # Relación con historial
    history_entries = db.relationship('ExternalServiceHistory', backref='service', lazy='dynamic')

    # ============================================================
    # MÉTODOS PARA GESTIONAR LA ORDEN DE TRABAJO
    # ============================================================

    def generate_code(self):
        """Genera un código único basado en el año y un contador"""
        year = datetime.utcnow().year

        # Buscar el último código del año (incluyendo eliminados)
        last = ExternalService.query.filter(
            ExternalService.code.like(f'SX-{year}-%')
        ).order_by(ExternalService.id.desc()).first()

        if last:
            try:
                last_num = int(last.code.split('-')[-1])
                new_num = last_num + 1
            except (ValueError, IndexError):
                new_num = 1
        else:
            new_num = 1

        # Verificar que el código generado no exista ya (por si hay duplicados)
        new_code = f'SX-{year}-{new_num:04d}'

        # Si el código ya existe, incrementar hasta encontrar uno libre
        while ExternalService.query.filter_by(code=new_code).first():
            new_num += 1
            new_code = f'SX-{year}-{new_num:04d}'

        return new_code

    def link_to_work_order(self, work_order, generated=False):
        """
        Vincula una orden de trabajo a este servicio.

        Args:
            work_order: Objeto WorkOrder a vincular
            generated: Booleano que indica si la OT fue generada automáticamente (True) o vinculada manualmente (False)
        """
        if not work_order:
            return False
        self.work_order_id = work_order.id
        self.work_order_generated = generated
        # Cerrar la OT si está en estado abierto o asignado
        if work_order.status in ['open', 'assigned', 'in_progress']:
            work_order.status = 'closed'
            work_order.closed_at = datetime.utcnow()
            # Agregar nota sobre el servicio externo
            note = f"Cerrada por servicio externo: {self.title} (ID {self.id})"
            if work_order.resolution_summary:
                work_order.resolution_summary += f"\n\n{note}"
            else:
                work_order.resolution_summary = note
        db.session.commit()
        return True

    def unlink_work_order(self):
        """Desvincula la orden de trabajo de este servicio (sin eliminarla)"""
        self.work_order_id = None
        self.work_order_generated = False
        db.session.commit()

    @property
    def has_work_order(self):
        """Retorna True si el servicio tiene una OT asociada."""
        return self.work_order_id is not None

    @property
    def work_order_number(self):
        """Retorna el número de la OT asociada, o None."""
        return self.work_order.number if self.work_order else None

    @property
    def is_work_order_generated(self):
        """Retorna True si la OT fue generada automáticamente por el sistema."""
        return self.work_order_generated

    @property
    def is_work_order_linked(self):
        """Retorna True si la OT fue vinculada manualmente (no generada)."""
        return self.has_work_order and not self.work_order_generated

    def __repr__(self):
        return f'<ExternalService {self.code}>'


class ExternalServiceDocument(db.Model):
    __tablename__ = 'external_service_documents'

    id = db.Column(db.Integer, primary_key=True)
    service_id = db.Column(db.Integer, db.ForeignKey('external_services.id', ondelete='CASCADE'), nullable=False)
    document_type = db.Column(db.Enum('cotizacion', 'factura', 'evidencia', 'otros', name='doc_type'), nullable=False)
    filename = db.Column(db.String(255), nullable=False)
    original_filename = db.Column(db.String(255), nullable=False)
    file_path = db.Column(db.String(500), nullable=False)
    file_size = db.Column(db.Integer, nullable=True)
    file_type = db.Column(db.String(100), nullable=True)
    description = db.Column(db.String(500), nullable=True)
    uploaded_by_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    uploaded_at = db.Column(db.DateTime, default=datetime.utcnow)

    service = db.relationship('ExternalService', backref='documents')
    uploaded_by = db.relationship('User', foreign_keys=[uploaded_by_id])

    def __repr__(self):
        return f'<ExternalServiceDocument {self.original_filename}>'


class ExternalServiceHistory(db.Model):
    """Historial de cambios en servicios externos"""
    __tablename__ = 'external_service_history'

    id = db.Column(db.Integer, primary_key=True)
    service_id = db.Column(db.Integer, db.ForeignKey('external_services.id', ondelete='CASCADE'), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    action = db.Column(db.Enum('create', 'update', 'delete', 'restore', name='history_action'), nullable=False)
    field_name = db.Column(db.String(100), nullable=True)
    old_value = db.Column(db.Text, nullable=True)
    new_value = db.Column(db.Text, nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    user = db.relationship('User', foreign_keys=[user_id])

    def __repr__(self):
        return f'<ExternalServiceHistory {self.service_id} - {self.action}>'