from datetime import datetime, date
from sqlalchemy import func
from app import db
from app.models.work_order import WorkOrder
from app.models.equipment import Equipment

def get_ram_indicators(equipment_id, start_date=None, end_date=None):
    """
    Calcula MTBF, MTTR y disponibilidad para un equipo.
    Retorna un diccionario con los valores o None si no hay datos.
    """
    # Obtener órdenes correctivas cerradas con tiempo de paro registrado
    query = WorkOrder.query.filter(
        WorkOrder.equipment_id == equipment_id,
        WorkOrder.work_type == 'corrective',
        WorkOrder.status == 'closed',
        WorkOrder.completion_date.isnot(None),
        WorkOrder.downtime_hours.isnot(None),
        WorkOrder.downtime_hours > 0
    )
    if start_date:
        query = query.filter(WorkOrder.closed_at >= start_date)
    if end_date:
        query = query.filter(WorkOrder.closed_at <= end_date)

    orders = query.order_by(WorkOrder.closed_at.asc()).all()
    if not orders:
        return {'mtbf': None, 'mttr': None, 'availability': None, 'failure_count': 0, 'total_downtime': 0}

    # MTTR = promedio de downtime_hours
    total_downtime = sum(o.downtime_hours for o in orders)
    mttr = total_downtime / len(orders)

    # Calcular MTBF: tiempo entre fallas
    equipment = Equipment.query.get(equipment_id)
    times_between = []
    prev_end = None
    for i, order in enumerate(orders):
        if i == 0:
            # Primera falla: tiempo desde commissioning_date o created_at del equipo?
            if equipment and equipment.commissioning_date:
                # Convertir date a datetime si es necesario
                if isinstance(equipment.commissioning_date, date):
                    start_operating = datetime.combine(equipment.commissioning_date, datetime.min.time())
                else:
                    start_operating = equipment.commissioning_date
                # Ajustar: si la orden se cerró antes de la puesta en marcha? no debería
                ttf = (order.closed_at - start_operating).total_seconds() / 3600.0
                if ttf > 0:
                    times_between.append(ttf)
        else:
            tbf = (order.closed_at - prev_end).total_seconds() / 3600.0
            if tbf > 0:
                times_between.append(tbf)
        prev_end = order.closed_at

    if times_between:
        mtbf = sum(times_between) / len(times_between)
    else:
        mtbf = None

    # Disponibilidad = MTBF / (MTBF + MTTR)
    if mtbf and mttr:
        availability = (mtbf / (mtbf + mttr)) * 100
    else:
        availability = None

    return {
        'mtbf': round(mtbf, 1) if mtbf else None,
        'mttr': round(mttr, 1) if mttr else None,
        'availability': round(availability, 1) if availability else None,
        'failure_count': len(orders),
        'total_downtime': round(total_downtime, 1)
    }

def get_ram_for_system(system_id, start_date=None, end_date=None):
    """Calcula RAM agregado para todos los equipos de un sistema."""
    equipments = Equipment.query.filter_by(system_id=system_id).all()
    results = []
    for eq in equipments:
        indicators = get_ram_indicators(eq.id, start_date, end_date)
        if indicators['failure_count'] > 0:
            results.append({
                'equipment': eq,
                'mtbf': indicators['mtbf'],
                'mttr': indicators['mttr'],
                'availability': indicators['availability'],
                'failures': indicators['failure_count']
            })
    # Calcular promedios ponderados? Por simplicidad, promedio simple
    if results:
        avg_mtbf = sum(r['mtbf'] for r in results if r['mtbf']) / len([r for r in results if r['mtbf']])
        avg_mttr = sum(r['mttr'] for r in results if r['mttr']) / len([r for r in results if r['mttr']])
        avg_availability = sum(r['availability'] for r in results if r['availability']) / len([r for r in results if r['availability']])
        total_failures = sum(r['failures'] for r in results)
        return {
            'mtbf': round(avg_mtbf, 1),
            'mttr': round(avg_mttr, 1),
            'availability': round(avg_availability, 1),
            'failures': total_failures,
            'equipment_count': len(results)
        }
    return None