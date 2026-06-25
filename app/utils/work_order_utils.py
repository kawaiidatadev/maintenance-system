# app/utils/work_order_utils.py
from app import db
from app.models.work_order import WorkOrder
from datetime import datetime


def generate_work_order_number(max_attempts=5):
    """Genera un número de OT único de forma segura con reintentos."""
    year = datetime.now().year
    prefix = f"OT-{year}-"

    for attempt in range(max_attempts):
        # Obtener el último número
        last = WorkOrder.query.filter(
            WorkOrder.number.like(f"{prefix}%")
        ).order_by(WorkOrder.number.desc()).first()

        if last:
            try:
                last_num = int(last.number.replace(prefix, ""))
                new_num = last_num + 1
            except ValueError:
                new_num = 1
        else:
            new_num = 1

        new_number = f"{prefix}{new_num:04d}"

        # Verificar que no exista (evita duplicados por concurrencia)
        exists = WorkOrder.query.filter_by(number=new_number).first()
        if not exists:
            return new_number
        # Si existe, reintentar con el siguiente número
        continue

    raise RuntimeError("No se pudo generar un número único después de varios intentos.")