from app import db
from datetime import datetime


class ExternalService(db.Model):
    __tablename__ = 'external_services'

    id = db.Column(db.Integer, primary_key=True)
    code = db.Column(db.String(20), unique=True, nullable=False)  # código único (ej. SX-2025-0001)
    title = db.Column(db.String(200), nullable=False)
    description = db.Column(db.Text, nullable=True)

    provider_name = db.Column(db.String(200), nullable=True)
    provider_contact = db.Column(db.String(100), nullable=True)
    cost = db.Column(db.Numeric(20, 16), nullable=True)  # costo total (20 dígitos, 16 decimales para soportar monedas)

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

    work_order_id = db.Column(db.Integer, db.ForeignKey('work_orders.id'), nullable=True)  # OT generada al finalizar

    status = db.Column(db.Enum('en_proceso', 'finalizado', name='external_service_status'), default='en_proceso')

    created_by_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    # Relaciones
    equipment = db.relationship('Equipment', foreign_keys=[equipment_id], backref='external_services')
    work_order = db.relationship('WorkOrder', foreign_keys=[work_order_id], backref='external_service')
    created_by = db.relationship('User', foreign_keys=[created_by_id])

    def generate_code(self):
        """Genera un código único basado en el año y un contador"""
        year = datetime.utcnow().year
        last = ExternalService.query.filter(
            ExternalService.code.like(f'SX-{year}-%')
        ).order_by(ExternalService.id.desc()).first()
        if last:
            last_num = int(last.code.split('-')[-1])
            new_num = last_num + 1
        else:
            new_num = 1
        return f'SX-{year}-{new_num:04d}'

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