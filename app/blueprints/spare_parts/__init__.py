# app/blueprints/spare_parts/__init__.py
from flask import Blueprint

spare_parts_bp = Blueprint('spare_parts', __name__, url_prefix='/spare-parts')

from . import reservations  # noqa: E402,F401  (reservas y faltantes)
from . import masters_routes  # noqa: E402,F401  (conteo físico y kits)


def _active_kits():
    try:
        from app.models.purchasing import SparePartKit
        return SparePartKit.query.filter_by(is_active=True).order_by(SparePartKit.code).all()
    except Exception:   # noqa: BLE001
        return []


@spare_parts_bp.app_context_processor
def _reservation_helpers():
    def order_reservations(order):
        from flask_login import current_user
        from app.blueprints.spare_parts.models import SparePart
        items = reservations.MaterialReservation.query.filter_by(work_order_id=order.id).order_by(reservations.MaterialReservation.id).all()
        return {'rows': items, 'short': {r.id for r, _ in reservations.shortages_for_order(order)}, 'statuses': reservations.STATUSES,
                'parts': SparePart.query.filter_by(is_active=True).order_by(SparePart.code).all(),
                'kits': _active_kits(),
                'can_edit': current_user.can('spare_parts', 'crear') or current_user.can('work_orders', 'editar')}
    return {'order_reservations': order_reservations}

try:
    from . import routes
    print("✅ Rutas de spare_parts importadas correctamente")
except Exception as e:
    print(f"❌ Error al importar rutas de spare_parts: {e}")
    import traceback
    traceback.print_exc()