# app/utils/work_order_utils.py
from app import db
from app.models.work_order import WorkOrder
from datetime import datetime


def generate_work_order_number(max_attempts=5, kind='OT'):
    """Siguiente folio de la serie ``kind`` (OT = correctivas y demás, PRE = preventivas): ``OT-2026-0001``.
    Toma el número más alto de la serie (ignora folios escritos a mano fuera de ella) y salta los ocupados.
    Usar con ``app.services.folios.insert_with_folio`` para que dos PCs no tomen el mismo."""
    from app.core.record_codes import next_in_series
    return next_in_series(WorkOrder, WorkOrder.number, f"{kind}-{datetime.now().year}-", 4)
