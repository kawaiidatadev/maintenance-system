from app import db
from app.models.equipment import Equipment
from app.models.work_order import WorkOrder
from app.models.user import User
from app.blueprints.spare_parts.models import SparePart, SparePartMovement
from app.blueprints.external_services.models import ExternalService
from app.models.preventive_schedule import PreventiveSchedule
from app.models.frequency_group import FrequencyGroup
from app.models.preventive_activity import PreventiveActivity
from sqlalchemy import func, desc, asc
from datetime import datetime, timedelta
import numpy as np
from decimal import Decimal
from collections import Counter
from app.utils.currency_utils import format_amount_advanced, get_user_currency


def get_work_orders_aggregated(equipment_id, target_currency=None):
    """
    Estadísticas agregadas de órdenes de trabajo (sin enviar cada orden individual).
    Retorna: promedios, percentiles, top outliers, tendencias.
    """
    equipment = Equipment.query.get(equipment_id)
    if not equipment:
        return None

    # 🔥 Usar el nuevo nombre de campo (sin _mxn)
    downtime_cost = equipment.downtime_cost or 0
    currency_code = equipment.currency_code or 'MXN'

    # Si no se especificó moneda destino, usar la del usuario
    if target_currency is None:
        target_currency = get_user_currency()
        if target_currency:
            target_currency = target_currency.code

    orders = WorkOrder.query.filter(
        WorkOrder.equipment_id == equipment_id,
        WorkOrder.work_type == 'corrective',
        WorkOrder.status == 'closed',
        WorkOrder.downtime_hours.isnot(None),
        WorkOrder.downtime_hours > 0
    ).all()

    if not orders:
        return None

    n = len(orders)
    downtimes = [float(o.downtime_hours) for o in orders if o.downtime_hours]
    costs = [dt * downtime_cost for dt in downtimes]

    total_downtime = sum(downtimes)
    total_cost = sum(costs)
    avg_downtime = total_downtime / n if n > 0 else 0
    avg_cost = total_cost / n if n > 0 else 0

    percentiles = {
        'p10': np.percentile(downtimes, 10) if downtimes else 0,
        'p25': np.percentile(downtimes, 25) if downtimes else 0,
        'p50': np.percentile(downtimes, 50) if downtimes else 0,
        'p75': np.percentile(downtimes, 75) if downtimes else 0,
        'p90': np.percentile(downtimes, 90) if downtimes else 0,
        'p95': np.percentile(downtimes, 95) if downtimes else 0,
        'p99': np.percentile(downtimes, 99) if downtimes else 0,
    }

    sorted_orders = sorted(orders, key=lambda x: x.downtime_hours or 0, reverse=True)
    top_5 = sorted_orders[:5]

    top_failures = [{
        'number': o.number,
        'downtime': float(o.downtime_hours or 0),
        'cost': float((o.downtime_hours or 0) * downtime_cost),
        'cost_formatted': format_amount_advanced(
            (o.downtime_hours or 0) * downtime_cost,
            currency_code=currency_code,
            target_currency=target_currency
        ),
        'failure_type': o.failure_type or 'N/A',
        'date': o.created_at.strftime('%Y-%m-%d') if o.created_at else 'N/A'
    } for o in top_5]

    now = datetime.utcnow()
    last_12m_start = now - timedelta(days=365)
    previous_12m_start = now - timedelta(days=730)

    orders_last_12m = [o for o in orders if o.created_at and o.created_at >= last_12m_start]
    orders_previous = [o for o in orders if o.created_at and previous_12m_start <= o.created_at < last_12m_start]

    trend_downtime = 0
    if orders_previous:
        avg_prev = sum(float(o.downtime_hours or 0) for o in orders_previous) / len(orders_previous) if orders_previous else 0
        avg_current = sum(float(o.downtime_hours or 0) for o in orders_last_12m) / len(orders_last_12m) if orders_last_12m else 0
        if avg_prev > 0:
            trend_downtime = ((avg_current - avg_prev) / avg_prev) * 100

    if orders:
        first_date = min(o.created_at for o in orders if o.created_at)
        years = max(1, (now - first_date).days / 365.25)
        failures_per_year = n / years
    else:
        failures_per_year = 0

    failure_types = Counter(o.failure_type for o in orders if o.failure_type)
    top_failure_types = [{'type': k, 'count': v, 'percentage': round(v/n*100, 1)} for k, v in failure_types.most_common(3)]

    return {
        'total_orders': n,
        'total_downtime_hours': round(total_downtime, 1),
        'total_cost': round(total_cost, 2),
        'total_cost_formatted': format_amount_advanced(total_cost, currency_code=currency_code, target_currency=target_currency),
        'avg_downtime': round(avg_downtime, 1),
        'avg_cost': round(avg_cost, 2),
        'avg_cost_formatted': format_amount_advanced(avg_cost, currency_code=currency_code, target_currency=target_currency),
        'downtime_cost_per_hour': downtime_cost,
        'downtime_cost_per_hour_formatted': format_amount_advanced(downtime_cost, currency_code=currency_code, target_currency=target_currency),
        'failures_per_year': round(failures_per_year, 2),
        'percentiles': {k: round(v, 1) for k, v in percentiles.items()},
        'top_5_failures': top_failures,
        'trend': {
            'change_percent': round(trend_downtime, 1),
            'direction': 'aumentando' if trend_downtime > 5 else 'disminuyendo' if trend_downtime < -5 else 'estable'
        },
        'top_failure_types': top_failure_types,
        'currency_code': currency_code
    }


def get_external_services_aggregated(equipment_id, target_currency=None):
    """Estadísticas agregadas de servicios externos (sin enviar todos)"""
    equipment = Equipment.query.get(equipment_id)
    currency_code = equipment.currency_code if equipment else 'MXN'

    if target_currency is None:
        target_currency = get_user_currency()
        if target_currency:
            target_currency = target_currency.code

    services = ExternalService.query.filter(
        ExternalService.equipment_id == equipment_id,
        ExternalService.status == 'finalizado'
    ).all()

    if not services:
        return None

    n = len(services)
    costs = [float(s.cost or 0) for s in services if s.cost]
    total_cost = sum(costs)
    avg_cost = total_cost / n if n > 0 else 0

    sorted_services = sorted(services, key=lambda x: x.cost or 0, reverse=True)
    top_3 = sorted_services[:3]

    return {
        'total_services': n,
        'total_cost': round(total_cost, 2),
        'total_cost_formatted': format_amount_advanced(total_cost, currency_code=currency_code, target_currency=target_currency),
        'avg_cost': round(avg_cost, 2),
        'avg_cost_formatted': format_amount_advanced(avg_cost, currency_code=currency_code, target_currency=target_currency),
        'top_3_services': [{
            'code': s.code,
            'title': s.title,
            'cost': float(s.cost or 0),
            'cost_formatted': format_amount_advanced(s.cost or 0, currency_code=currency_code, target_currency=target_currency),
            'provider': s.provider_name or 'N/A'
        } for s in top_3],
        'currency_code': currency_code
    }


def get_inventory_aggregated(equipment_id, target_currency=None):
    """Estadísticas agregadas de consumos de refacciones (sin enviar todos)"""
    equipment = Equipment.query.get(equipment_id)
    currency_code = equipment.currency_code if equipment else 'MXN'

    if target_currency is None:
        target_currency = get_user_currency()
        if target_currency:
            target_currency = target_currency.code

    movements = db.session.query(
        SparePartMovement.spare_part_id,
        func.sum(SparePartMovement.quantity).label('total_quantity'),
        func.count(SparePartMovement.id).label('movement_count')
    ).join(WorkOrder, SparePartMovement.work_order_id == WorkOrder.id)\
     .filter(
         WorkOrder.equipment_id == equipment_id,
         SparePartMovement.movement_type == 'out'
     )\
     .group_by(SparePartMovement.spare_part_id)\
     .order_by(func.sum(SparePartMovement.quantity).desc())\
     .limit(10).all()

    if not movements:
        return None

    total_cost = 0
    top_items = []
    for m in movements:
        spare = SparePart.query.get(m.spare_part_id)
        if spare:
            unit_price = getattr(spare, 'unit_price', 0) or 0
            cost = (m.total_quantity or 0) * unit_price
            total_cost += cost
            spare_currency = getattr(spare, 'currency_code', currency_code) or currency_code
            top_items.append({
                'name': spare.name,
                'code': spare.code,
                'total_used': round(float(m.total_quantity or 0), 1),
                'unit_price': round(unit_price, 2),
                'unit_price_formatted': format_amount_advanced(unit_price, currency_code=spare_currency, target_currency=target_currency),
                'total_cost': round(cost, 2),
                'total_cost_formatted': format_amount_advanced(cost, currency_code=spare_currency, target_currency=target_currency)
            })

    total_units = sum(m.total_quantity or 0 for m in movements)

    return {
        'total_items_used': len(movements),
        'total_units': round(float(total_units), 1),
        'total_cost': round(total_cost, 2),
        'total_cost_formatted': format_amount_advanced(total_cost, currency_code=currency_code, target_currency=target_currency),
        'top_items': top_items[:5],
        'currency_code': currency_code
    }


def get_financial_summary_optimized(equipment_id, target_currency=None):
    """
    Resumen financiero optimizado para IA.
    No envía datos uno por uno, solo estadísticas agregadas y outliers.
    """
    equipment = Equipment.query.get(equipment_id)
    if not equipment:
        return None

    currency_code = equipment.currency_code or 'MXN'

    if target_currency is None:
        target_currency = get_user_currency()
        if target_currency:
            target_currency = target_currency.code

    work_orders = get_work_orders_aggregated(equipment_id, target_currency)
    external_services = get_external_services_aggregated(equipment_id, target_currency)
    inventory = get_inventory_aggregated(equipment_id, target_currency)

    total_work_order_cost = work_orders['total_cost'] if work_orders else 0
    total_external_cost = external_services['total_cost'] if external_services else 0
    total_inventory_cost = inventory['total_cost'] if inventory else 0
    grand_total = total_work_order_cost + total_external_cost + total_inventory_cost

    annualized_cost = 0
    if work_orders and work_orders['failures_per_year'] > 0:
        avg_cost_per_failure = work_orders['avg_cost'] if work_orders['total_orders'] > 0 else 0
        annualized_cost = avg_cost_per_failure * work_orders['failures_per_year']

    total = grand_total if grand_total > 0 else 1
    distribution = {
        'ordenes_trabajo': round((total_work_order_cost / total) * 100, 1),
        'servicios_externos': round((total_external_cost / total) * 100, 1),
        'refacciones': round((total_inventory_cost / total) * 100, 1)
    }

    return {
        'work_orders': work_orders,
        'external_services': external_services,
        'inventory': inventory,
        'grand_total': round(grand_total, 2),
        'grand_total_formatted': format_amount_advanced(grand_total, currency_code=currency_code, target_currency=target_currency),
        'annualized_cost': round(annualized_cost, 2),
        'annualized_cost_formatted': format_amount_advanced(annualized_cost, currency_code=currency_code, target_currency=target_currency),
        'cost_distribution': distribution,
        'cost_per_failure': round(work_orders['avg_cost'], 2) if work_orders else 0,
        'cost_per_failure_formatted': format_amount_advanced(work_orders['avg_cost'] if work_orders else 0, currency_code=currency_code, target_currency=target_currency),
        'currency_code': currency_code
    }


def get_full_equipment_context(equipment_id, target_currency=None):
    """Versión optimizada que incluye solo datos agregados para IA"""
    equipment = Equipment.query.get(equipment_id)
    if not equipment:
        return {}

    if target_currency is None:
        target_currency = get_user_currency()
        if target_currency:
            target_currency = target_currency.code

    context = {
        'equipo': {
            'codigo': equipment.code,
            'nombre': equipment.name,
            'criticidad': equipment.criticality,
            'modelo_mto': equipment.maintenance_model,
            'estado': equipment.status,
            'currency_code': equipment.currency_code or 'MXN'
        },
        'preventivo': get_preventive_summary(equipment_id),
        'carcas': get_carcas_analysis(equipment, target_currency),
        'tecnicos': get_technician_summary(equipment_id),
        'costos_base': get_criticality_and_costs(equipment, target_currency),
        'finanzas': get_financial_summary_optimized(equipment_id, target_currency)
    }
    return context


# ============================================
# FUNCIONES AUXILIARES (actualizadas)
# ============================================

def get_preventive_summary(equipment_id):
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


def get_carcas_analysis(equipment, target_currency=None):
    # 🔥 Usar nuevos nombres de campos (sin _mxn)
    if not equipment.equipment_cost:
        return None

    currency_code = equipment.currency_code or 'MXN'

    if target_currency is None:
        target_currency = get_user_currency()
        if target_currency:
            target_currency = target_currency.code

    repair_cost = equipment.repair_cost or (equipment.equipment_cost * 0.5)
    replace_cost = equipment.equipment_cost * 1.2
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
        'costo_reparacion_formatted': format_amount_advanced(repair_cost, currency_code=currency_code, target_currency=target_currency),
        'costo_sustitucion': round(replace_cost, 2),
        'costo_sustitucion_formatted': format_amount_advanced(replace_cost, currency_code=currency_code, target_currency=target_currency),
        'vida_util_remanente': round(remaining_life, 0),
        'decision_sugerida': decision,
        'currency_code': currency_code
    }


def get_technician_summary(equipment_id):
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


def get_criticality_and_costs(equipment, target_currency=None):
    currency_code = equipment.currency_code or 'MXN'

    if target_currency is None:
        target_currency = get_user_currency()
        if target_currency:
            target_currency = target_currency.code

    return {
        'criticidad': equipment.criticality or 'No definida',
        'costo_equipo': round(equipment.equipment_cost or 0, 2),
        'costo_equipo_formatted': format_amount_advanced(equipment.equipment_cost or 0, currency_code=currency_code, target_currency=target_currency),
        'costo_hora_parada': round(equipment.downtime_cost or 0, 2),
        'costo_hora_parada_formatted': format_amount_advanced(equipment.downtime_cost or 0, currency_code=currency_code, target_currency=target_currency),
        'disponibilidad_requerida': equipment.availability_level or 'No definida',
        'modelo_mantenimiento': equipment.maintenance_model or 'No definido',
        'currency_code': currency_code
    }


# ============================================
# FUNCIÓN PRINCIPAL calculate_ram_indicators (actualizada)
# ============================================

def calculate_ram_indicators(equipment_id, start_date=None, end_date=None):
    """
    Calcula indicadores RAM para un equipo.
    Retorna diccionario con todos los indicadores.
    """
    equipment = Equipment.query.get(equipment_id)
    if not equipment:
        return None

    # 🔥 Usar nuevos nombres de campo
    downtime_cost = equipment.downtime_cost or 0
    currency_code = equipment.currency_code or 'MXN'
    target_currency = get_user_currency()
    target_currency_code = target_currency.code if target_currency else None

    # Consultar órdenes correctivas cerradas
    query = WorkOrder.query.filter(
        WorkOrder.equipment_id == equipment_id,
        WorkOrder.work_type == 'corrective',
        WorkOrder.status == 'closed'
    )

    # 🔥 CORREGIDO: usar start_date y end_date (nombres correctos)
    if start_date:
        query = query.filter(WorkOrder.closed_at >= start_date)
    if end_date:
        query = query.filter(WorkOrder.closed_at <= end_date)

    orders = query.order_by(WorkOrder.closed_at).all()

    if not orders:
        return {
            'n': 0,
            'mtbf_real': 0,
            'mttr': 0,
            'inherent_availability': 0,
            'operational_availability': 0,
            'failures_per_year': 0,
            'health_score': 0,
            'health_status': 'Sin datos',
            'downtime_cost_per_hour': downtime_cost,
            'downtime_cost_per_hour_formatted': format_amount_advanced(downtime_cost, currency_code=currency_code, target_currency=target_currency_code),
            'currency_code': currency_code
        }

    # Calcular MTTR
    downtimes = [o.downtime_hours or 0 for o in orders]
    total_downtime = sum(downtimes)
    mttr = total_downtime / len(orders) if len(orders) > 0 else 0

    # Calcular MTBF real (intervalos entre fallas)
    intervals = []
    prev_date = None
    for order in orders:
        if order.closed_at:
            if prev_date:
                interval = (order.closed_at - prev_date).total_seconds() / 3600
                intervals.append(interval)
            prev_date = order.closed_at

    mtbf_real = sum(intervals) / len(intervals) if intervals else 0

    # Disponibilidad inherente
    inherent_availability = (mtbf_real / (mtbf_real + mttr)) * 100 if (mtbf_real + mttr) > 0 else 0

    # Disponibilidad operacional
    operating_hours = equipment.total_operating_hours or 0
    operational_availability = (operating_hours / (operating_hours + total_downtime)) * 100 if (operating_hours + total_downtime) > 0 else 0

    # Fallas por año
    if orders:
        first_date = orders[0].closed_at or orders[0].created_at
        last_date = orders[-1].closed_at or orders[-1].created_at
        days = (last_date - first_date).days if first_date and last_date else 1
        years = max(days / 365.25, 0.1)
        failures_per_year = len(orders) / years
    else:
        failures_per_year = 0

    # Health Score
    health_score = 0
    if inherent_availability > 0 and mtbf_real > 0 and mttr > 0:
        # Componente de disponibilidad (40%)
        availability_score = min(40, (inherent_availability / 95) * 40)
        # Componente de confiabilidad (30%)
        reliability_score = min(30, (mtbf_real / 1000) * 30)
        # Componente de mantenibilidad (20%)
        maintainability_score = min(20, (8 / mttr) * 20)
        # Componente de costo (10%)
        avg_cost = (downtime_cost * total_downtime) / len(orders) if len(orders) > 0 else 0
        cost_score = min(10, (5000 / avg_cost) * 10) if avg_cost > 0 else 0
        health_score = availability_score + reliability_score + maintainability_score + cost_score
        health_score = min(100, health_score)

    # Estado de salud
    if health_score >= 80:
        health_status = 'Excelente'
    elif health_score >= 70:
        health_status = 'Buena'
    elif health_score >= 50:
        health_status = 'Aceptable'
    elif health_score >= 30:
        health_status = 'Deficiente'
    else:
        health_status = 'Crítica'

    return {
        'n': len(orders),
        'mtbf_real': round(mtbf_real, 2),
        'mttr': round(mttr, 2),
        'inherent_availability': round(inherent_availability, 2),
        'operational_availability': round(operational_availability, 2),
        'failures_per_year': round(failures_per_year, 2),
        'health_score': round(health_score, 1),
        'health_status': health_status,
        'total_downtime': round(total_downtime, 1),
        'total_downtime_formatted': format_amount_advanced(total_downtime, currency_code=currency_code, target_currency=target_currency_code),
        'downtime_cost_per_hour': downtime_cost,
        'downtime_cost_per_hour_formatted': format_amount_advanced(downtime_cost, currency_code=currency_code, target_currency=target_currency_code),
        'currency_code': currency_code
    }