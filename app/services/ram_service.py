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
import math
from collections import Counter
from app.utils.currency_utils import format_amount_advanced, get_user_currency


# ============================================================
# FUNCIONES AUXILIARES DE SEGURIDAD
# ============================================================

def safe_float(value, default=0.0):
    """Convierte a float de forma segura, manejando None, Decimal, str."""
    if value is None:
        return default
    try:
        return float(value)
    except (ValueError, TypeError):
        return default


def safe_decimal_to_float(value, default=0.0):
    """Convierte Decimal a float, o cualquier valor numérico."""
    if value is None:
        return default
    if isinstance(value, Decimal):
        return float(value)
    try:
        return float(value)
    except (ValueError, TypeError):
        return default


def safe_division(numerator, denominator, default=0.0):
    """División segura con manejo de cero y tipos."""
    num = safe_float(numerator)
    den = safe_float(denominator)
    if den == 0:
        return default
    return num / den


# ============================================================
# FUNCIONES DE AGREGACIÓN (optimizadas para IA)
# ============================================================

def get_work_orders_aggregated(equipment_id, target_currency=None):
    """
    Estadísticas agregadas de órdenes de trabajo (sin enviar cada orden individual).
    Retorna promedios, percentiles, top outliers, tendencias.
    """
    equipment = Equipment.query.get(equipment_id)
    if not equipment:
        return None

    # Conversión segura de costos (evita Decimal)
    downtime_cost = safe_float(equipment.downtime_cost)
    currency_code = equipment.currency_code or 'MXN'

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
    # Conversión explícita a float
    downtimes = [safe_float(o.downtime_hours) for o in orders if o.downtime_hours]
    costs = [dt * downtime_cost for dt in downtimes]

    total_downtime = sum(downtimes)
    total_cost = sum(costs)
    avg_downtime = safe_division(total_downtime, n)
    avg_cost = safe_division(total_cost, n)

    # Percentiles (solo si hay datos)
    percentiles = {}
    if downtimes:
        try:
            percentiles = {
                'p10': round(np.percentile(downtimes, 10), 1),
                'p25': round(np.percentile(downtimes, 25), 1),
                'p50': round(np.percentile(downtimes, 50), 1),
                'p75': round(np.percentile(downtimes, 75), 1),
                'p90': round(np.percentile(downtimes, 90), 1),
                'p95': round(np.percentile(downtimes, 95), 1),
                'p99': round(np.percentile(downtimes, 99), 1),
            }
        except Exception:
            percentiles = {f'p{k}': 0.0 for k in [10,25,50,75,90,95,99]}
    else:
        percentiles = {f'p{k}': 0.0 for k in [10,25,50,75,90,95,99]}

    # Top 5 fallas
    sorted_orders = sorted(orders, key=lambda x: safe_float(x.downtime_hours), reverse=True)
    top_5 = sorted_orders[:5]
    top_failures = []
    for o in top_5:
        dt = safe_float(o.downtime_hours)
        cost = dt * downtime_cost
        top_failures.append({
            'number': o.number,
            'downtime': dt,
            'cost': round(cost, 2),
            'cost_formatted': format_amount_advanced(cost, currency_code=currency_code, target_currency=target_currency),
            'failure_type': o.failure_type or 'N/A',
            'date': o.created_at.strftime('%Y-%m-%d') if o.created_at else 'N/A'
        })

    # Tendencia (últimos 12 meses vs anteriores)
    now = datetime.utcnow()
    last_12m_start = now - timedelta(days=365)
    previous_12m_start = now - timedelta(days=730)

    orders_last_12m = [o for o in orders if o.created_at and o.created_at >= last_12m_start]
    orders_previous = [o for o in orders if o.created_at and previous_12m_start <= o.created_at < last_12m_start]

    trend_downtime = 0
    if orders_previous:
        avg_prev = safe_division(sum(safe_float(o.downtime_hours) for o in orders_previous), len(orders_previous))
        avg_current = safe_division(sum(safe_float(o.downtime_hours) for o in orders_last_12m), len(orders_last_12m)) if orders_last_12m else 0
        if avg_prev > 0:
            trend_downtime = ((avg_current - avg_prev) / avg_prev) * 100

    # Fallas por año
    if orders:
        first_date = min(o.created_at for o in orders if o.created_at)
        years = max((now - first_date).days / 365.25, 0.1)
        failures_per_year = n / years
    else:
        failures_per_year = 0

    # Tipos de falla más comunes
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
        'percentiles': percentiles,
        'top_5_failures': top_failures,
        'trend': {
            'change_percent': round(trend_downtime, 1),
            'direction': 'aumentando' if trend_downtime > 5 else 'disminuyendo' if trend_downtime < -5 else 'estable'
        },
        'top_failure_types': top_failure_types,
        'currency_code': currency_code
    }


def get_external_services_aggregated(equipment_id, target_currency=None):
    """Estadísticas agregadas de servicios externos."""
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
    costs = [safe_float(s.cost) for s in services if s.cost is not None]
    total_cost = sum(costs)
    avg_cost = safe_division(total_cost, n)

    sorted_services = sorted(services, key=lambda x: safe_float(x.cost), reverse=True)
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
            'cost': safe_float(s.cost),
            'cost_formatted': format_amount_advanced(s.cost or 0, currency_code=currency_code, target_currency=target_currency),
            'provider': s.provider_name or 'N/A'
        } for s in top_3],
        'currency_code': currency_code
    }


def get_inventory_aggregated(equipment_id, target_currency=None):
    """Estadísticas agregadas de consumos de refacciones."""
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
            unit_price = safe_float(getattr(spare, 'unit_price', 0))
            qty = safe_float(m.total_quantity)
            cost = qty * unit_price
            total_cost += cost
            spare_currency = getattr(spare, 'currency_code', currency_code) or currency_code
            top_items.append({
                'name': spare.name,
                'code': spare.code,
                'total_used': round(qty, 1),
                'unit_price': round(unit_price, 2),
                'unit_price_formatted': format_amount_advanced(unit_price, currency_code=spare_currency, target_currency=target_currency),
                'total_cost': round(cost, 2),
                'total_cost_formatted': format_amount_advanced(cost, currency_code=spare_currency, target_currency=target_currency)
            })

    total_units = sum(safe_float(m.total_quantity) for m in movements)

    return {
        'total_items_used': len(movements),
        'total_units': round(total_units, 1),
        'total_cost': round(total_cost, 2),
        'total_cost_formatted': format_amount_advanced(total_cost, currency_code=currency_code, target_currency=target_currency),
        'top_items': top_items[:5],
        'currency_code': currency_code
    }


def get_financial_summary_optimized(equipment_id, target_currency=None):
    """Resumen financiero optimizado para IA."""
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
    """Versión optimizada que incluye solo datos agregados para IA."""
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


# ============================================================
# FUNCIONES AUXILIARES (conversión segura)
# ============================================================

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
    if not equipment.equipment_cost:
        return None

    currency_code = equipment.currency_code or 'MXN'

    if target_currency is None:
        target_currency = get_user_currency()
        if target_currency:
            target_currency = target_currency.code

    # Conversión segura
    equipment_cost = safe_float(equipment.equipment_cost)
    repair_cost = safe_float(equipment.repair_cost) or (equipment_cost * 0.5)
    replace_cost = equipment_cost * 1.2
    remaining_life = safe_float(equipment.life_remaining_hours)
    total_life = safe_float(equipment.estimated_life_hours) or 1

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
        'costo_equipo': round(safe_float(equipment.equipment_cost), 2),
        'costo_equipo_formatted': format_amount_advanced(equipment.equipment_cost or 0, currency_code=currency_code, target_currency=target_currency),
        'costo_hora_parada': round(safe_float(equipment.downtime_cost), 2),
        'costo_hora_parada_formatted': format_amount_advanced(equipment.downtime_cost or 0, currency_code=currency_code, target_currency=target_currency),
        'disponibilidad_requerida': equipment.availability_level or 'No definida',
        'modelo_mantenimiento': equipment.maintenance_model or 'No definido',
        'currency_code': currency_code
    }


# ============================================================
# FUNCIÓN PRINCIPAL: calculate_ram_indicators (completamente revisada)
# ============================================================

def calculate_ram_indicators(equipment_id, start_date=None, end_date=None):
    """
    Calcula indicadores RAM para un equipo.
    Retorna un diccionario completo con todos los indicadores requeridos por la vista.
    Incluye manejo de casos sin datos y conversión segura de tipos.
    """
    equipment = Equipment.query.get(equipment_id)
    if not equipment:
        return None

    # -------- 1. Datos base con conversión segura --------
    downtime_cost = safe_float(equipment.downtime_cost)
    currency_code = equipment.currency_code or 'MXN'
    target_currency = get_user_currency()
    target_currency_code = target_currency.code if target_currency else None

    # -------- 2. Obtener órdenes correctivas cerradas --------
    query = WorkOrder.query.filter(
        WorkOrder.equipment_id == equipment_id,
        WorkOrder.work_type == 'corrective',
        WorkOrder.status == 'closed'
    )

    if start_date:
        query = query.filter(WorkOrder.closed_at >= start_date)
    if end_date:
        query = query.filter(WorkOrder.closed_at <= end_date)

    orders = query.order_by(WorkOrder.closed_at).all()

    # -------- 3. Valores por defecto (para cuando no hay órdenes) --------
    default_reliability = {
        'R_100': 0.0,
        'R_250': 0.0,
        'R_500': 0.0,
        'R_720': 0.0,
        'R_1000': 0.0,
        'R_2000': 0.0,
        'R_PM': 0.0
    }

    default_interpretacion = {
        'mttr': 'Sin datos',
        'mtbf': 'Sin datos',
        'disponibilidad': 'Sin datos'
    }

    default_impacto = {
        'nivel': 'Bajo',
        'indice': 0.0
    }

    # -------- 4. Caso sin órdenes --------
    if not orders:
        return {
            'n': 0,
            'mtbf_real': 0.0,
            'mttr': 0.0,
            'inherent_availability': 0.0,
            'operational_availability': 0.0,
            'failures_per_year': 0.0,
            'health_score': 0.0,
            'health_status': 'Sin datos',
            'total_downtime': 0.0,
            'period_operating_hours': safe_float(equipment.total_operating_hours),
            'downtime_cost_per_hour': downtime_cost,
            'downtime_cost_per_hour_formatted': format_amount_advanced(downtime_cost, currency_code=currency_code, target_currency=target_currency_code),
            'commissioning_date': equipment.commissioning_date,
            'first_failure_date': None,
            'mttr_max': 0.0,
            'mttr_min': 0.0,
            'failure_rate': 0.0,
            'interpretacion': default_interpretacion,
            'impacto_economico': default_impacto,
            'currency_code': currency_code,
            'reliability': default_reliability,
            'datos_insuficientes': True,
            'razon': 'Sin fallas registradas'
        }

    # -------- 5. Cálculo con datos --------
    try:
        # 5.1 MTTR y total downtime
        downtimes = [safe_float(o.downtime_hours) for o in orders if o.downtime_hours is not None]
        total_downtime = sum(downtimes)
        mttr = safe_division(total_downtime, len(downtimes))

        # 5.2 MTBF real (intervalos entre fallas)
        intervals = []
        prev_date = None
        for order in orders:
            if order.closed_at:
                if prev_date:
                    interval = (order.closed_at - prev_date).total_seconds() / 3600
                    intervals.append(interval)
                prev_date = order.closed_at

        mtbf_real = safe_division(sum(intervals), len(intervals))

        # 5.3 Disponibilidades
        inherent_availability = safe_division(mtbf_real, (mtbf_real + mttr)) * 100
        operating_hours = safe_float(equipment.total_operating_hours)
        operational_availability = safe_division(operating_hours, (operating_hours + total_downtime)) * 100

        # 5.4 Fallas por año
        if orders:
            first_date = orders[0].closed_at or orders[0].created_at
            last_date = orders[-1].closed_at or orders[-1].created_at
            if first_date and last_date:
                days = (last_date - first_date).days
                years = max(days / 365.25, 0.1)
                failures_per_year = len(orders) / years
                first_failure_date = first_date
            else:
                failures_per_year = 0.0
                first_failure_date = None
        else:
            failures_per_year = 0.0
            first_failure_date = None

        # 5.5 Tasa de fallas
        failure_rate = 1 / mtbf_real if mtbf_real > 0 else 0.0

        # 5.6 Máximo y mínimo MTTR
        mttr_max = max(downtimes) if downtimes else 0.0
        mttr_min = min(downtimes) if downtimes else 0.0

        # 5.7 Confiabilidad exponencial
        reliability = default_reliability.copy()
        if mtbf_real > 0:
            try:
                reliability = {
                    'R_100': round(math.exp(-100 / mtbf_real) * 100, 2),
                    'R_250': round(math.exp(-250 / mtbf_real) * 100, 2),
                    'R_500': round(math.exp(-500 / mtbf_real) * 100, 2),
                    'R_720': round(math.exp(-720 / mtbf_real) * 100, 2),
                    'R_1000': round(math.exp(-1000 / mtbf_real) * 100, 2),
                    'R_2000': round(math.exp(-2000 / mtbf_real) * 100, 2),
                    'R_PM': round(math.exp(-500 / mtbf_real) * 100, 2)
                }
            except Exception:
                reliability = default_reliability

        # ============================================================
        # NUEVA LÓGICA: DETECTAR DATOS INSUFICIENTES (menos de 3 fallas)
        # ============================================================
        datos_insuficientes = False
        razon = None

        if len(orders) < 3:
            datos_insuficientes = True
            razon = f'Solo {len(orders)} falla(s) registrada(s). Se necesitan al menos 3 para indicadores confiables.'
            # Si no hay intervalos pero hay horas de operación, usamos una estimación
            if mtbf_real == 0 and operating_hours > 0:
                mtbf_estimado = operating_hours / len(orders)
                # Mostramos este valor como referencia, pero lo marcamos como estimado
                mtbf_real = mtbf_estimado
            # Para el Health Score, en lugar de puntaje bajo, asignamos "En monitoreo"
            health_score = 0.0
            health_status = 'En monitoreo'
        else:
            # Cálculo normal del Health Score (solo si hay >= 3 fallas)
            if inherent_availability > 0 and mtbf_real > 0 and mttr > 0:
                availability_score = min(40, (inherent_availability / 95) * 40)
                reliability_score = min(30, (mtbf_real / 1000) * 30)
                maintainability_score = min(20, (8 / mttr) * 20)
                avg_cost = safe_division((downtime_cost * total_downtime), len(orders))
                cost_score = min(10, (5000 / avg_cost) * 10) if avg_cost > 0 else 0
                health_score = availability_score + reliability_score + maintainability_score + cost_score
                health_score = min(100, health_score)
            else:
                health_score = 0.0

            # Estado de salud (solo si hay datos suficientes)
            if health_score >= 80:
                health_status = 'Excelente'
            elif health_score >= 70:
                health_status = 'Buena'
            elif health_score >= 50:
                health_status = 'Aceptable'
            elif health_score >= 30:
                health_status = 'Deficiente'
            else:
                health_status = 'Critica'

        # 5.8 Interpretación
        interpretacion = {}
        if mttr < 2:
            interpretacion['mttr'] = 'Excelente (reparación rápida)'
        elif mttr < 6:
            interpretacion['mttr'] = 'Bueno (tiempo de reparación aceptable)'
        elif mttr < 12:
            interpretacion['mttr'] = 'Regular (puede mejorar)'
        else:
            interpretacion['mttr'] = 'Deficiente (reparación lenta)'

        if mtbf_real > 1000:
            interpretacion['mtbf'] = 'Excelente (alta confiabilidad)'
        elif mtbf_real > 500:
            interpretacion['mtbf'] = 'Bueno (confiabilidad aceptable)'
        elif mtbf_real > 200:
            interpretacion['mtbf'] = 'Regular (puede mejorar)'
        else:
            interpretacion['mtbf'] = 'Deficiente (baja confiabilidad)'

        if operational_availability >= 95:
            interpretacion['disponibilidad'] = 'Excelente (alta disponibilidad)'
        elif operational_availability >= 90:
            interpretacion['disponibilidad'] = 'Bueno (disponibilidad aceptable)'
        elif operational_availability >= 80:
            interpretacion['disponibilidad'] = 'Regular (puede mejorar)'
        else:
            interpretacion['disponibilidad'] = 'Deficiente (baja disponibilidad)'

        # 5.9 Impacto económico
        indice_impacto = failures_per_year * safe_float(downtime_cost)
        if indice_impacto > 50000:
            nivel_impacto = 'Alto'
        elif indice_impacto > 10000:
            nivel_impacto = 'Medio'
        else:
            nivel_impacto = 'Bajo'

        impacto_economico = {
            'nivel': nivel_impacto,
            'indice': round(indice_impacto, 2)
        }

    except Exception as e:
        # Si algo falla, retornamos valores seguros
        return {
            'n': len(orders),
            'mtbf_real': 0.0,
            'mttr': 0.0,
            'inherent_availability': 0.0,
            'operational_availability': 0.0,
            'failures_per_year': 0.0,
            'health_score': 0.0,
            'health_status': 'Error en cálculo',
            'total_downtime': 0.0,
            'period_operating_hours': safe_float(equipment.total_operating_hours),
            'downtime_cost_per_hour': downtime_cost,
            'downtime_cost_per_hour_formatted': format_amount_advanced(downtime_cost, currency_code=currency_code, target_currency=target_currency_code),
            'commissioning_date': equipment.commissioning_date,
            'first_failure_date': None,
            'mttr_max': 0.0,
            'mttr_min': 0.0,
            'failure_rate': 0.0,
            'interpretacion': default_interpretacion,
            'impacto_economico': default_impacto,
            'currency_code': currency_code,
            'reliability': default_reliability,
            'datos_insuficientes': True,
            'razon': 'Error en el cálculo'
        }

    # -------- 6. Construir respuesta final --------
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
        'period_operating_hours': safe_float(equipment.total_operating_hours),
        'downtime_cost_per_hour': downtime_cost,
        'downtime_cost_per_hour_formatted': format_amount_advanced(downtime_cost, currency_code=currency_code, target_currency=target_currency_code),
        'commissioning_date': equipment.commissioning_date,
        'first_failure_date': first_failure_date,
        'mttr_max': round(mttr_max, 2),
        'mttr_min': round(mttr_min, 2),
        'failure_rate': round(failure_rate, 5),
        'interpretacion': interpretacion,
        'impacto_economico': impacto_economico,
        'currency_code': currency_code,
        'reliability': reliability,
        'datos_insuficientes': datos_insuficientes,
        'razon': razon
    }