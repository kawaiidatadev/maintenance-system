"""Maestro de proveedores: a quién se compran refacciones y quién da servicios externos.

Reemplaza el texto libre que había en refacciones (``supplier``) y servicios externos (``provider_name``); esos textos
se conservan como respaldo y se ligan a un proveedor con «Crear proveedores desde los textos». Como en SAP Business One,
un proveedor con movimientos no se borra: se inactiva. ``external_code`` liga con el socio de negocios del ERP.
"""
from datetime import datetime

from app import db


class Supplier(db.Model):
    __tablename__ = 'suppliers'

    id = db.Column(db.Integer, primary_key=True)
    code = db.Column(db.String(30), unique=True, nullable=False)
    name = db.Column(db.String(200), nullable=False)
    tax_id = db.Column(db.String(30))                  # RFC u otra identificación fiscal
    contact_name = db.Column(db.String(120))
    email = db.Column(db.String(120))
    phone = db.Column(db.String(40))
    supplies = db.Column(db.String(200))               # qué surte: refacciones eléctricas, servicio de compresores…
    lead_time_days = db.Column(db.Integer)             # días de entrega típicos
    currency_code = db.Column(db.String(3))
    external_code = db.Column(db.String(60))           # código del socio de negocios en el ERP
    notes = db.Column(db.Text)
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    def usage(self):
        """Cuántos registros lo usan (refacciones, servicios externos, órdenes de compra)."""
        from app.blueprints.external_services.models import ExternalService
        from app.blueprints.spare_parts.models import SparePart
        out = {'refacciones': SparePart.query.filter_by(supplier_id=self.id).count(),
               'servicios externos': ExternalService.query.filter_by(supplier_id=self.id).count()}
        try:
            from app.models.purchasing import PurchaseOrder
            out['órdenes de compra'] = PurchaseOrder.query.filter_by(supplier_id=self.id).count()
        except Exception:   # noqa: BLE001
            db.session.rollback()
        return {k: v for k, v in out.items() if v}
