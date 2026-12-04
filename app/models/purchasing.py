"""Kits de refacciones, compras ligeras y presupuesto de mantenimiento.

* Kit: conjunto de refacciones que se usan juntas (kit de mantenimiento mayor, kit rotativo). Se reserva de un golpe
  para una OT. Justificación: el repuesto en kits rotativos es una práctica del mantenimiento moderno y no cabe en la
  tabla de refacciones por equipo.
* Orden de compra: requisición → ordenada → recibida (parcial o total). La recepción genera las entradas de almacén
  ligadas a la OC («copiar a», como en SAP Business One). Sólo se usa cuando la empresa no compra desde un ERP
  (ajuste ``erp.mode``); con SAP B1 la compra vive en el ERP y SAMI sólo exporta la solicitud.
* Presupuesto: monto por año, alcance (total, centro de costo, ubicación o equipo) y rubro, contra el costo real.
"""
from datetime import datetime

from app import db

PO_STATUSES = {
    'borrador': ('Borrador', 'secondary'), 'solicitada': ('Solicitada', 'info'), 'ordenada': ('Ordenada al proveedor', 'primary'),
    'parcial': ('Recibida parcial', 'warning'), 'recibida': ('Recibida', 'success'), 'cancelada': ('Cancelada', 'dark'),
}
# Flujo de la orden de compra: etapa, quién la mueve y qué acción queda pendiente en cada estado
PO_FLOW = (
    ('borrador', 'Borrador', 'Quien la captura', 'Completar partidas y enviar la solicitud'),
    ('solicitada', 'Solicitada', 'Quien aprueba compras', 'Autorizar y ordenar al proveedor'),
    ('ordenada', 'Ordenada al proveedor', 'Compras / almacén', 'Recibir el material'),
    ('parcial', 'Recibida parcial', 'Almacén', 'Recibir lo pendiente o cerrarlo con el proveedor'),
    ('recibida', 'Recibida', '—', ''),
)
PO_FLOW_KEYS = [k for k, *_ in PO_FLOW]
BUDGET_RUBROS = (('total', 'Todo el mantenimiento'), ('parts', 'Refacciones y consumibles'), ('external', 'Servicios externos'),
                 ('labor', 'Mano de obra'), ('downtime', 'Costo de paro'))
BUDGET_SCOPES = (('total', 'Toda la planta'), ('cost_center', 'Centro de costo'), ('location', 'Ubicación técnica'), ('equipment', 'Equipo'))


class SparePartKit(db.Model):
    __tablename__ = 'spare_part_kits'

    id = db.Column(db.Integer, primary_key=True)
    code = db.Column(db.String(40), unique=True, nullable=False)
    name = db.Column(db.String(150), nullable=False)
    description = db.Column(db.Text)
    equipment_id = db.Column(db.Integer, db.ForeignKey('equipment.id'))          # opcional: kit de un equipo
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    equipment = db.relationship('Equipment')
    items = db.relationship('KitItem', backref='kit', cascade='all, delete-orphan', lazy=True)


class KitItem(db.Model):
    __tablename__ = 'spare_part_kit_items'

    id = db.Column(db.Integer, primary_key=True)
    kit_id = db.Column(db.Integer, db.ForeignKey('spare_part_kits.id'), nullable=False, index=True)
    spare_part_id = db.Column(db.Integer, db.ForeignKey('spare_parts.id'), nullable=False)
    quantity = db.Column(db.Numeric(10, 2), nullable=False, default=1)

    spare_part = db.relationship('SparePart')


class PurchaseOrder(db.Model):
    __tablename__ = 'purchase_orders'

    id = db.Column(db.Integer, primary_key=True)
    number = db.Column(db.String(30), unique=True, nullable=False)
    supplier_id = db.Column(db.Integer, db.ForeignKey('suppliers.id'))
    status = db.Column(db.String(20), nullable=False, default='borrador')
    currency_code = db.Column(db.String(3))
    work_order_id = db.Column(db.Integer, db.ForeignKey('work_orders.id'))     # compra para una OT (opcional)
    cost_center = db.Column(db.String(40))
    expected_date = db.Column(db.Date)
    external_doc = db.Column(db.String(60))          # folio del documento en el ERP, si existe
    notes = db.Column(db.Text)
    requested_by_id = db.Column(db.Integer, db.ForeignKey('users.id'))
    ordered_by_id = db.Column(db.Integer, db.ForeignKey('users.id'))       # quien la ordenó al proveedor
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    ordered_at = db.Column(db.DateTime)
    closed_at = db.Column(db.DateTime)

    supplier = db.relationship('Supplier')
    work_order = db.relationship('WorkOrder')
    requested_by = db.relationship('User', foreign_keys=[requested_by_id])
    ordered_by = db.relationship('User', foreign_keys=[ordered_by_id])
    lines = db.relationship('PurchaseOrderLine', backref='order', cascade='all, delete-orphan', lazy=True, order_by='PurchaseOrderLine.id')
    events = db.relationship('PurchaseOrderEvent', backref='order', cascade='all, delete-orphan', lazy=True,
                             order_by='PurchaseOrderEvent.created_at')

    @property
    def status_info(self):
        return PO_STATUSES.get(self.status, (self.status, 'secondary'))

    @property
    def total(self):
        return sum(float(l.quantity or 0) * float(l.unit_price or 0) for l in self.lines)

    @property
    def editable(self):
        return self.status in ('borrador', 'solicitada')

    # ---- flujo y tarjetas
    @property
    def stage_index(self):
        return PO_FLOW_KEYS.index(self.status) if self.status in PO_FLOW_KEYS else -1

    @property
    def pending_action(self):
        if self.status == 'ordenada' and self.is_late:
            return 'Material atrasado: confirmar fecha con el proveedor y recibir'
        for key, _label, _who, action in PO_FLOW:
            if key == self.status:
                return action
        return ''

    @property
    def responsible(self):
        """Quién tiene la orden en sus manos en este momento."""
        if self.status in ('ordenada', 'parcial') and self.ordered_by:
            return self.ordered_by
        return self.requested_by

    @property
    def is_late(self):
        from datetime import date
        return bool(self.expected_date and self.status in ('ordenada', 'parcial') and self.expected_date < date.today())

    @property
    def received_pct(self):
        total = sum(float(l.quantity or 0) for l in self.lines)
        return round(100 * sum(min(float(l.received_qty or 0), float(l.quantity or 0)) for l in self.lines) / total) if total else 0

    def tags(self):
        """Etiquetas dinámicas de la tarjeta: (texto, color, ícono)."""
        out = [(self.status_info[0], self.status_info[1], 'fa-circle-dot')]
        if self.is_late:
            out.append(('Atrasada', 'danger', 'fa-clock'))
        if self.work_order_id:
            out.append(('Para OT', 'info', 'fa-screwdriver-wrench'))
        if self.external_doc:
            out.append(('En ERP', 'secondary', 'fa-link'))
        if not self.supplier_id and self.status not in ('cancelada', 'recibida'):
            out.append(('Sin proveedor', 'warning', 'fa-truck'))
        return out

    def history(self):
        """Historial de cambios: eventos registrados y, para órdenes anteriores, los que se deducen de sus fechas."""
        if self.events:
            return [(e.created_at, PO_STATUSES.get(e.status, (e.status,))[0], e.user, e.note) for e in self.events]
        out = []
        if self.created_at:
            out.append((self.created_at, 'Creada', self.requested_by, None))
        if self.ordered_at:
            out.append((self.ordered_at, 'Ordenada al proveedor', self.ordered_by, self.external_doc))
        if self.closed_at:
            out.append((self.closed_at, self.status_info[0], None, None))
        return out

    def log(self, status, user_id=None, note=None):
        self.events.append(PurchaseOrderEvent(status=status, user_id=user_id, note=(note or '')[:250] or None))


class PurchaseOrderEvent(db.Model):
    """Historial de la orden de compra: cada cambio de etapa con quién y cuándo."""
    __tablename__ = 'purchase_order_events'

    id = db.Column(db.Integer, primary_key=True)
    order_id = db.Column(db.Integer, db.ForeignKey('purchase_orders.id'), nullable=False, index=True)
    status = db.Column(db.String(20), nullable=False)
    note = db.Column(db.String(250))
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'))
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    user = db.relationship('User')


class PurchaseOrderLine(db.Model):
    __tablename__ = 'purchase_order_lines'

    id = db.Column(db.Integer, primary_key=True)
    order_id = db.Column(db.Integer, db.ForeignKey('purchase_orders.id'), nullable=False, index=True)
    spare_part_id = db.Column(db.Integer, db.ForeignKey('spare_parts.id'))
    description = db.Column(db.String(200))
    quantity = db.Column(db.Numeric(12, 2), nullable=False)
    unit_price = db.Column(db.Numeric(16, 4))
    received_qty = db.Column(db.Numeric(12, 2), nullable=False, default=0)
    warehouse = db.Column(db.String(50), default='General')

    spare_part = db.relationship('SparePart')

    @property
    def pending(self):
        return max(0.0, float(self.quantity or 0) - float(self.received_qty or 0))


class Budget(db.Model):
    __tablename__ = 'maintenance_budgets'

    id = db.Column(db.Integer, primary_key=True)
    year = db.Column(db.Integer, nullable=False, index=True)
    scope = db.Column(db.String(20), nullable=False, default='total')       # total | cost_center | location | equipment
    scope_value = db.Column(db.String(60))                                   # centro de costo, id de ubicación o de equipo
    rubro = db.Column(db.String(20), nullable=False, default='total')
    amount = db.Column(db.Numeric(16, 2), nullable=False)
    currency_code = db.Column(db.String(3))
    notes = db.Column(db.String(300))
    created_by_id = db.Column(db.Integer, db.ForeignKey('users.id'))
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
