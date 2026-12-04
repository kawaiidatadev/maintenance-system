# app/blueprints/spare_parts/models.py

from app import db
from datetime import datetime
from app.models.mixins import CurrencyMixin
from decimal import Decimal


# ============================================================
# FUNCIONES AUXILIARES DE SEGURIDAD
# ============================================================

def safe_float(value, default=0.0):
    """Convierte a float de forma segura, manejando None, Decimal, str."""
    if value is None:
        return default
    if isinstance(value, Decimal):
        return float(value)
    try:
        return float(value)
    except (ValueError, TypeError):
        return default


def safe_int(value, default=0):
    """Convierte a int de forma segura."""
    if value is None:
        return default
    try:
        return int(value)
    except (ValueError, TypeError):
        return default


# ============================================================
# MODELOS
# ============================================================

# Refacciones de emergencia: piezas que no están en condición de nueva y sólo se usan para salir de una urgencia.
# Criterio: se identifican por su condición, se revisan antes de usarse, su uso queda marcado en el movimiento y
# en la OT, y cada uso deja pendiente el reemplazo definitivo con una pieza en buen estado.
EMERGENCY_CONDITIONS = {
    'usada': ('Usada funcional', 'Retirada de un equipo funcionando; desgaste normal.'),
    'reparada': ('Reparada', 'Tuvo una falla y se reparó (rebobinado, soldadura, cambio de componentes).'),
    'reacondicionada': ('Reacondicionada', 'Se le cambiaron partes de desgaste y se probó.'),
    'recuperada': ('Recuperada de otro equipo', 'Tomada de un equipo dado de baja o en desuso.'),
}


class SparePart(db.Model, CurrencyMixin):
    __tablename__ = 'spare_parts'

    id = db.Column(db.Integer, primary_key=True)
    code = db.Column(db.String(50), unique=True, nullable=False)
    name = db.Column(db.String(200), nullable=False)
    description = db.Column(db.Text)
    item_type = db.Column(db.Enum('spare', 'consumable'), default='spare')
    brand = db.Column(db.String(100))
    model = db.Column(db.String(100))
    serial_number = db.Column(db.String(100))
    supplier = db.Column(db.String(200))
    supplier_part_number = db.Column(db.String(100))
    supplier_id = db.Column(db.Integer, db.ForeignKey('suppliers.id'), nullable=True)
    external_code = db.Column(db.String(60))          # código de artículo en el ERP
    is_discontinued = db.Column(db.Boolean, default=False)   # el fabricante ya no la surte (obsolescencia)
    replacement_part_id = db.Column(db.Integer, db.ForeignKey('spare_parts.id'), nullable=True)
    category = db.Column(db.String(50))
    technical_data = db.Column(db.JSON)
    unit = db.Column(db.String(20), default='pieza')
    criticality = db.Column(db.Enum('low', 'medium', 'high', 'critical'), default='medium')
    purchase_url = db.Column(db.String(500))
    unit_price = db.Column(db.Numeric(20, 10))
    shipping_cost = db.Column(db.Numeric(20, 10))
    estimated_life_hours = db.Column(db.Integer)
    estimated_life_years = db.Column(db.Numeric(5, 2))
    image_path = db.Column(db.String(255))
    barcode = db.Column(db.String(100))

    # ============================================================
    # 🔥 ESTADO Y EMERGENCIA
    # ============================================================
    is_active = db.Column(db.Boolean, default=True)
    stock_class = db.Column(db.String(1))             # A en stock | B localizado | C no se prevé
    part_role = db.Column(db.String(20))
    supply_type = db.Column(db.String(20))
    is_emergency = db.Column(db.Boolean, default=False, comment='Refacción de emergencia (usada/dañada, solo para emergencias)')
    emergency_condition = db.Column(db.String(20))     # usada | reparada | reacondicionada | recuperada (EMERGENCY_CONDITIONS)
    emergency_notes = db.Column(db.String(255))        # por qué se conserva, límites de uso, quién la revisó
    emergency_since = db.Column(db.DateTime)
    emergency_condition = db.Column(db.String(20))     # usada | reparada | reacondicionada | recuperada (EMERGENCY_CONDITIONS)
    emergency_notes = db.Column(db.String(255))        # por qué se conserva, límites de uso, quién la revisó
    emergency_since = db.Column(db.DateTime)

    @property
    def emergency_label(self):
        return EMERGENCY_CONDITIONS.get(self.emergency_condition or 'usada', ('Usada funcional',))[0]

    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, onupdate=datetime.utcnow)

    barcode_image = db.Column(db.String(255), nullable=True)
    qr_image = db.Column(db.String(255), nullable=True)

    # Relaciones
    stocks = db.relationship('InventoryStock', backref='spare_part', lazy='dynamic')
    movements = db.relationship('SparePartMovement', backref='spare_part', lazy='dynamic')
    equipment_links = db.relationship('EquipmentSparePart', backref='spare_part', lazy='dynamic')
    supplier_ref = db.relationship('Supplier', foreign_keys=[supplier_id])                       # maestro de proveedores
    replacement_part = db.relationship('SparePart', remote_side=[id], foreign_keys=[replacement_part_id])

    @property
    def total_unit_cost(self):
        """
        Retorna float en lugar de Decimal.
        """
        unit_price = safe_float(self.unit_price)
        shipping_cost = safe_float(self.shipping_cost)
        return unit_price + shipping_cost

    @property
    def unit_price_float(self):
        """Retorna unit_price como float para cálculos seguros."""
        return safe_float(self.unit_price)

    @property
    def shipping_cost_float(self):
        """Retorna shipping_cost como float para cálculos seguros."""
        return safe_float(self.shipping_cost)

    def get_formatted_price(self, target_currency=None):
        """
        Retorna el precio formateado en la moneda objetivo.
        """
        from app.utils.currency_utils import format_amount_advanced, get_user_currency

        if target_currency is None:
            target_currency = get_user_currency()

        return format_amount_advanced(
            self.unit_price_float,
            currency_code=self.currency_code or 'MXN',
            conversion_mode='current',
            target_currency=target_currency
        )

    def __repr__(self):
        return f'<SparePart {self.code}>'


class InventoryStock(db.Model):
    __tablename__ = 'inventory_stocks'

    id = db.Column(db.Integer, primary_key=True)
    spare_part_id = db.Column(db.Integer, db.ForeignKey('spare_parts.id'), nullable=False)
    warehouse = db.Column(db.String(50), default='General')
    location_shelf = db.Column(db.String(50))

    # ============================================
    # 🔥 CAMBIADOS A DECIMAL PARA ACEPTAR DECIMALES
    # ============================================
    minimum_stock = db.Column(db.Numeric(10, 2), default=0)
    maximum_stock = db.Column(db.Numeric(10, 2), default=0)
    reorder_point = db.Column(db.Numeric(10, 2), default=0)
    current_stock = db.Column(db.Numeric(10, 2), default=0)

    last_count_date = db.Column(db.Date)

    __table_args__ = (db.UniqueConstraint('spare_part_id', 'warehouse', name='unique_spare_warehouse'),)

    @property
    def current_stock_float(self):
        """Retorna current_stock como float para cálculos seguros."""
        return safe_float(self.current_stock)

    @property
    def minimum_stock_float(self):
        """Retorna minimum_stock como float para cálculos seguros."""
        return safe_float(self.minimum_stock)

    @property
    def maximum_stock_float(self):
        """Retorna maximum_stock como float para cálculos seguros."""
        return safe_float(self.maximum_stock)

    @property
    def reorder_point_float(self):
        """Retorna reorder_point como float para cálculos seguros."""
        return safe_float(self.reorder_point)

    @property
    def is_low_stock(self):
        """Verifica si el stock está por debajo del mínimo."""
        return self.current_stock_float <= self.minimum_stock_float

    @property
    def needs_reorder(self):
        """Verifica si se necesita reordenar."""
        return self.current_stock_float <= self.reorder_point_float

    @property
    def stock_percentage(self):
        """Calcula el porcentaje de stock actual respecto al máximo."""
        max_stock = self.maximum_stock_float
        if max_stock > 0:
            return min(100, (self.current_stock_float / max_stock) * 100)
        return 0


class SparePartMovement(db.Model):
    __tablename__ = 'spare_part_movements'

    id = db.Column(db.Integer, primary_key=True)
    spare_part_id = db.Column(db.Integer, db.ForeignKey('spare_parts.id'), nullable=False)
    warehouse = db.Column(db.String(50), default='General')
    movement_type = db.Column(db.Enum('in', 'out'), nullable=False)
    quantity = db.Column(db.Numeric(10, 2), nullable=False)
    reference_number = db.Column(db.String(100))
    description = db.Column(db.Text)
    performed_by_id = db.Column(db.Integer, db.ForeignKey('users.id'))
    work_order_id = db.Column(db.Integer, db.ForeignKey('work_orders.id'), nullable=True)
    reversal_of_id = db.Column(db.Integer, db.ForeignKey('spare_part_movements.id'), nullable=True)   # movimiento que revierte
    preventive_execution_log_id = db.Column(db.Integer, db.ForeignKey('preventive_execution_log.id'), nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    number = db.Column(db.String(20), index=True)      # folio MOV-año-##### (v2.20)
    purchase_order_id = db.Column(db.Integer, db.ForeignKey('purchase_orders.id'), nullable=True)   # entrada por OC

    performed_by = db.relationship('User', foreign_keys=[performed_by_id])
    work_order = db.relationship('WorkOrder', foreign_keys=[work_order_id])
    preventive_log = db.relationship('PreventiveExecutionLog', foreign_keys=[preventive_execution_log_id])

    @property
    def quantity_float(self):
        """Retorna quantity como float para cálculos seguros."""
        return safe_float(self.quantity)

    @property
    def is_entry(self):
        """Retorna True si es entrada."""
        return self.movement_type == 'in'

    @property
    def is_exit(self):
        """Retorna True si es salida."""
        return self.movement_type == 'out'


class EquipmentSparePart(db.Model):
    __tablename__ = 'equipment_spare_parts'

    id = db.Column(db.Integer, primary_key=True)
    equipment_id = db.Column(db.Integer, db.ForeignKey('equipment.id'), nullable=False)
    spare_part_id = db.Column(db.Integer, db.ForeignKey('spare_parts.id'), nullable=False)
    quantity_required = db.Column(db.Numeric(10, 2), default=1)
    notes = db.Column(db.Text)

    equipment = db.relationship('Equipment', backref='spare_parts_links')

    __table_args__ = (db.UniqueConstraint('equipment_id', 'spare_part_id', name='unique_equipment_spare'),)

    @property
    def quantity_required_float(self):
        """Retorna quantity_required como float para cálculos seguros."""
        return safe_float(self.quantity_required)

    @property
    def spare_part(self):
        """Obtiene la refacción asociada."""
        from app.blueprints.spare_parts.models import SparePart
        return SparePart.query.get(self.spare_part_id)


class ActivitySparePart(db.Model):
    __tablename__ = 'activity_spare_parts'

    id = db.Column(db.Integer, primary_key=True)
    preventive_activity_id = db.Column(db.Integer, db.ForeignKey('preventive_activities.id'))
    spare_part_id = db.Column(db.Integer, db.ForeignKey('spare_parts.id'))
    quantity_required = db.Column(db.Numeric(10, 2), default=1)

    preventive_activity = db.relationship('PreventiveActivity', back_populates='spare_parts_links')

    @property
    def quantity_required_float(self):
        """Retorna quantity_required como float para cálculos seguros."""
        return safe_float(self.quantity_required)

    @property
    def spare_part(self):
        """Obtiene la refacción asociada."""
        from app.blueprints.spare_parts.models import SparePart
        return SparePart.query.get(self.spare_part_id)


class StockAlert(db.Model):
    __tablename__ = 'stock_alerts'

    id = db.Column(db.Integer, primary_key=True)
    spare_part_id = db.Column(db.Integer, db.ForeignKey('spare_parts.id'), nullable=False)
    warehouse = db.Column(db.String(50))
    alert_type = db.Column(db.Enum('low_stock', 'reorder', 'expired'), nullable=False)
    triggered_at = db.Column(db.DateTime, default=datetime.utcnow)
    resolved_at = db.Column(db.DateTime)
    resolved_by_id = db.Column(db.Integer, db.ForeignKey('users.id'))

    spare_part = db.relationship('SparePart', backref='alerts')
    resolved_by = db.relationship('User', foreign_keys=[resolved_by_id])

    @property
    def is_resolved(self):
        """Verifica si la alerta está resuelta."""
        return self.resolved_at is not None

    @property
    def time_to_resolve(self):
        """Calcula el tiempo para resolver la alerta."""
        if self.resolved_at and self.triggered_at:
            return (self.resolved_at - self.triggered_at).total_seconds()
        return None


class SparePartDocument(db.Model):
    __tablename__ = 'spare_part_documents'

    id = db.Column(db.Integer, primary_key=True)
    spare_part_id = db.Column(db.Integer, db.ForeignKey('spare_parts.id'), nullable=False)
    filename = db.Column(db.String(255), nullable=False)
    stored_filename = db.Column(db.String(255), nullable=False)
    file_path = db.Column(db.String(500), nullable=False)
    file_size = db.Column(db.Integer)
    mime_type = db.Column(db.String(100))
    description = db.Column(db.Text)
    uploaded_by_id = db.Column(db.Integer, db.ForeignKey('users.id'))
    uploaded_at = db.Column(db.DateTime, default=datetime.utcnow)

    spare_part = db.relationship('SparePart', backref='documents')
    uploaded_by = db.relationship('User')

    @property
    def file_size_kb(self):
        """Retorna el tamaño del archivo en KB."""
        return safe_float(self.file_size) / 1024 if self.file_size else 0

    @property
    def file_size_mb(self):
        """Retorna el tamaño del archivo en MB."""
        return self.file_size_kb / 1024 if self.file_size_kb > 0 else 0

    def get_file_size_formatted(self):
        """Retorna el tamaño formateado (KB o MB)."""
        size = safe_float(self.file_size)
        if size > 1024 * 1024:
            return f"{size / (1024 * 1024):.2f} MB"
        elif size > 1024:
            return f"{size / 1024:.2f} KB"
        return f"{size:.0f} bytes"