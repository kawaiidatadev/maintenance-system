# app/services/ram_ai_context.py
from app import db
from app.models.equipment import Equipment
from app.models.work_order import WorkOrder
from app.models.user import User
from app.blueprints.spare_parts.models import SparePart, SparePartMovement
from app.models.preventive_schedule import PreventiveSchedule
from app.models.frequency_group import FrequencyGroup
from app.models.preventive_activity import PreventiveActivity
from sqlalchemy import func
from datetime import datetime


def get_inventory_summary(equipment_id, limit=5):
    """
    Resumen de refacciones y consumibles usados en órdenes de este equipo.
    Calcula el costo total como (cantidad * precio de la refacción).
    """
    # Obtener movimientos de tipo 'out' (salidas) relacionados con órdenes del equipo
    movements = db.session.query(
        SparePartMovement.spare_part_id,
        func.sum(SparePartMovement.quantity).label('total_quantity')
    ).join(WorkOrder, SparePartMovement.work_order_id == WorkOrder.id)\
     .filter(
         WorkOrder.equipment_id == equipment_id,
         SparePartMovement.movement_type == 'out'
     )\
     .group_by(SparePartMovement.spare_part_id)\
     .order_by(func.sum(SparePartMovement.quantity).desc())\
     .limit(limit).all()

    if not movements:
        return []

    summary = []
    for m in movements:
        spare = SparePart.query.get(m.spare_part_id)
        if spare:
            # Calcular costo total: cantidad * precio_unitario (asumiendo que existe unit_price)
            unit_price = getattr(spare, 'unit_price', 0) or getattr(spare, 'price', 0) or 0
            total_cost = (m.total_quantity or 0) * unit_price
            summary.append({
                'nombre': spare.name,
                'codigo': spare.code,
                'total_usado': round(float(m.total_quantity), 1) if m.total_quantity else 0,
                'costo_total': round(total_cost, 2)
            })
    return summary


def get_preventive_summary(equipment_id):
    """
    Grupos preventivos que incluyen este equipo y sus actividades.
    """
    schedules = PreventiveSchedule.query.filter_by(equipment_id=equipment_id).all()
    if not schedules:
        return []

    summary = []
    for s in schedules:
        group = FrequencyGroup.query.get(s.group_id) if s.group_id else None
        if not group:
            continue
        activities = PreventiveActivity.query.filter_by(group_id=group.id).all()
        summary.append({
            'grupo': group.name,
            'frecuencia': f"{group.freq_value} {group.freq_type}",
            'proxima_fecha': s.next_due_date.strftime('%Y-%m-%d') if s.next_due_date else 'No definida',
            'actividades': [{'nombre': act.name, 'instrucciones': (act.instructions[:50] if act.instructions else '')} for act in activities[:3]]
        })
    return summary[:3]


def get_carcas_analysis(equipment):
    """
    Análisis Reparar vs Sustituir (CAR/CAS) basado en datos del equipo.
    """
    if not equipment.equipment_cost_mxn:
        return None

    repair_cost = equipment.repair_cost_mxn or (equipment.equipment_cost_mxn * 0.5)
    replace_cost = equipment.equipment_cost_mxn * 1.2
    remaining_life = equipment.life_remaining_hours or 0
    total_life = equipment.estimated_life_hours or 1

    if remaining_life < total_life * 0.2:
        decision = "Sustituir (vida útil agotada)"
    elif repair_cost > replace_cost * 0.7:
        decision = "Sustituir (costo de reparación elevado)"
    else:
        decision = "Reparar"

    return {
        'costo_reparacion': round(repair_cost, 2),
        'costo_sustitucion': round(replace_cost, 2),
        'vida_util_remanente': round(remaining_life, 0),
        'decision_sugerida': decision
    }


def get_technician_summary(equipment_id):
    """
    Técnicos que más han trabajado en este equipo (basado en órdenes cerradas).
    """
    tech_counts = db.session.query(
        WorkOrder.assigned_to_id,
        func.count(WorkOrder.id).label('total_orders')
    ).filter(
        WorkOrder.equipment_id == equipment_id,
        WorkOrder.work_type == 'corrective',
        WorkOrder.status == 'closed',
        WorkOrder.assigned_to_id.isnot(None)
    ).group_by(WorkOrder.assigned_to_id).order_by(func.count(WorkOrder.id).desc()).limit(3).all()

    if not tech_counts:
        return []

    result = []
    for tech_id, count in tech_counts:
        user = User.query.get(tech_id)
        if user:
            result.append({
                'nombre': user.username,
                'ordenes_completadas': count
            })
    return result


def get_criticality_and_costs(equipment):
    """
    Datos de criticidad y costos económicos del equipo.
    """
    return {
        'criticidad': equipment.criticality or 'No definida',
        'costo_equipo': round(equipment.equipment_cost_mxn or 0, 2),
        'costo_hora_parada': round(equipment.downtime_cost_mxn or 0, 2),
        'disponibilidad_requerida': equipment.availability_level or 'No definida',
        'modelo_mantenimiento': equipment.maintenance_model or 'No definido'
    }


def get_last_movements_summary(equipment_id, limit=5):
    """
    Últimos movimientos de inventario relacionados con este equipo (solo salidas).
    """
    movements = SparePartMovement.query.join(
        WorkOrder, SparePartMovement.work_order_id == WorkOrder.id
    ).filter(
        WorkOrder.equipment_id == equipment_id,
        SparePartMovement.movement_type == 'out'
    ).order_by(SparePartMovement.created_at.desc()).limit(limit).all()

    if not movements:
        return []

    summary = []
    for m in movements:
        spare = SparePart.query.get(m.spare_part_id)
        summary.append({
            'fecha': m.created_at.strftime('%Y-%m-%d') if m.created_at else 'N/A',
            'refaccion': spare.name if spare else 'N/A',
            'cantidad': m.quantity,
            'usuario': m.performed_by.username if hasattr(m, 'performed_by') and m.performed_by else 'Sistema'
        })
    return summary

def get_full_equipment_context(equipment_id):
    """
    Obtiene todo el contexto de un equipo para análisis inteligente.
    Retorna un diccionario con todas las secciones.
    """
    equipment = Equipment.query.get(equipment_id)
    if not equipment:
        return {}

    context = {
        'equipo': {
            'codigo': equipment.code,
            'nombre': equipment.name,
            'criticidad': equipment.criticality,
            'modelo_mto': equipment.maintenance_model
        },
        'inventario': get_inventory_summary(equipment_id),
        'preventivo': get_preventive_summary(equipment_id),
        'carcas': get_carcas_analysis(equipment),
        'tecnicos': get_technician_summary(equipment_id),
        'costos': get_criticality_and_costs(equipment),
        'ultimos_movimientos': get_last_movements_summary(equipment_id)
    }
    return context