# app/services/ram_service.py
from datetime import datetime, date, timedelta
from app.models.work_order import WorkOrder
from app.models.equipment import Equipment
import numpy as np
from collections import Counter


def calculate_ram_indicators(equipment_id, start_date=None, end_date=None):
    """
    Calcula indicadores RAM con enfoque de diagnóstico.
    Retorna diccionario con variables base, indicadores, tendencias, ranking, Pareto, health score, etc.

    Parámetros:
        equipment_id: ID del equipo
        start_date: Fecha de inicio para filtrar órdenes (datetime)
        end_date: Fecha de fin para filtrar órdenes (datetime)
    """
    equipment = Equipment.query.get(equipment_id)
    if not equipment:
        return None

    # -----------------------------------------------------------------
    # 1. Obtener órdenes correctivas cerradas en el período
    # -----------------------------------------------------------------
    query = WorkOrder.query.filter(
        WorkOrder.equipment_id == equipment_id,
        WorkOrder.work_type == 'corrective',
        WorkOrder.status == 'closed',
        WorkOrder.completion_date.isnot(None),
        WorkOrder.downtime_hours.isnot(None)
    )
    if start_date:
        query = query.filter(WorkOrder.closed_at >= start_date)
    if end_date:
        query = query.filter(WorkOrder.closed_at <= end_date)

    orders = query.order_by(WorkOrder.created_at).all()
    n = len(orders)
    if n == 0:
        return None

    # Última fecha de falla
    last_failure_date = max(o.created_at for o in orders)

    # -----------------------------------------------------------------
    # 2. Variables base
    # -----------------------------------------------------------------
    total_downtime = sum(o.downtime_hours for o in orders)
    downtime_cost_per_hour = equipment.downtime_cost_mxn or 0
    first_failure_date = min(o.created_at for o in orders)
    commissioning_date = equipment.commissioning_date

    # Horas operadas en el período
    start_ref = start_date if start_date else commissioning_date
    end_ref = end_date if end_date else datetime.utcnow()
    if isinstance(start_ref, date) and not isinstance(start_ref, datetime):
        start_ref = datetime.combine(start_ref, datetime.min.time())
    if isinstance(end_ref, date) and not isinstance(end_ref, datetime):
        end_ref = datetime.combine(end_ref, datetime.min.time())
    if equipment.operating_time_method == 'manual_fixed' and commissioning_date:
        hours_at_end = equipment.calculate_operating_hours(reference_date=end_ref)
        hours_at_start = equipment.calculate_operating_hours(reference_date=start_ref)
        period_operating_hours = max(0, hours_at_end - hours_at_start)
    else:
        period_operating_hours = equipment.total_operating_hours or 0

    # -----------------------------------------------------------------
    # 3. MTTR con mediana, desviación, outliers
    # -----------------------------------------------------------------
    downtimes = [o.downtime_hours for o in orders]
    mttr = np.mean(downtimes)
    mttr_median = np.median(downtimes)
    mttr_std = np.std(downtimes)
    mttr_max = max(downtimes)
    mttr_min = min(downtimes)

    q1 = np.percentile(downtimes, 25)
    q3 = np.percentile(downtimes, 75)
    iqr = q3 - q1
    lower_bound = q1 - 1.5 * iqr
    upper_bound = q3 + 1.5 * iqr
    outlier_count = sum(1 for dt in downtimes if dt < lower_bound or dt > upper_bound)

    # -----------------------------------------------------------------
    # 4. TTF y MTBF real (intervalos entre fallas consecutivas)
    # -----------------------------------------------------------------
    intervals = []
    ttf = None
    prev_time = None
    for i, order in enumerate(orders):
        if i == 0:
            if commissioning_date:
                start_time = commissioning_date
                if isinstance(start_time, date):
                    start_time = datetime.combine(start_time, datetime.min.time())
                ttf = (order.created_at - start_time).total_seconds() / 3600.0
                ttf = max(ttf, 0)
        else:
            interval = (order.created_at - prev_time).total_seconds() / 3600.0
            intervals.append(max(interval, 0))
        prev_time = order.created_at

    mtbf_real = np.mean(intervals) if intervals else 0
    mtbf_median = np.median(intervals) if intervals else 0
    mtbf_std = np.std(intervals) if intervals else 0
    if intervals:
        q1_mtbf = np.percentile(intervals, 25)
        q3_mtbf = np.percentile(intervals, 75)
        iqr_mtbf = q3_mtbf - q1_mtbf
        lower_mtbf = q1_mtbf - 1.5 * iqr_mtbf
        upper_mtbf = q3_mtbf + 1.5 * iqr_mtbf
        mtbf_outlier_count = sum(1 for i in intervals if i < lower_mtbf or i > upper_mtbf)
    else:
        mtbf_outlier_count = 0

    # -----------------------------------------------------------------
    # 5. MTBF aproximado
    # -----------------------------------------------------------------
    mtbf_approx = period_operating_hours / n if period_operating_hours > 0 else 0

    # -----------------------------------------------------------------
    # 6. Disponibilidades
    # -----------------------------------------------------------------
    inherent_availability = (mtbf_real / (mtbf_real + mttr)) * 100 if (mtbf_real + mttr) > 0 else 0
    operational_availability = (period_operating_hours / (period_operating_hours + total_downtime)) * 100 if (period_operating_hours + total_downtime) > 0 else 0

    # -----------------------------------------------------------------
    # 7. Tasa de fallas y confiabilidad exponencial
    # -----------------------------------------------------------------
    failure_rate = 1 / mtbf_real if mtbf_real > 0 else 0
    failures_per_year = failure_rate * 8760 if failure_rate > 0 else 0

    def reliability_exp(t_hours):
        return np.exp(-t_hours / mtbf_real) * 100 if mtbf_real > 0 else 0

    horizontes = [100, 250, 500, 720, 1000, 2000]
    reliability_values = {f'R_{h}': reliability_exp(h) for h in horizontes}
    pm_interval = getattr(equipment, 'pm_interval_hours', None)
    if pm_interval and pm_interval > 0:
        reliability_values[f'R_PM_{pm_interval}'] = reliability_exp(pm_interval)

    # -----------------------------------------------------------------
    # 8. Costos
    # -----------------------------------------------------------------
    total_downtime_cost = total_downtime * downtime_cost_per_hour
    avg_failure_cost = total_downtime_cost / n if n > 0 else 0
    expected_annual_failure_cost = failures_per_year * avg_failure_cost

    # -----------------------------------------------------------------
    # 9. Impacto económico
    # -----------------------------------------------------------------
    impacto_economico = failures_per_year * downtime_cost_per_hour
    if impacto_economico < 5000:
        nivel_impacto = "Bajo"
    elif impacto_economico < 20000:
        nivel_impacto = "Medio"
    else:
        nivel_impacto = "Alto"

    # -----------------------------------------------------------------
    # 10. Tendencia temporal
    # -----------------------------------------------------------------
    today = datetime.utcnow()
    last_12m_start = today - timedelta(days=365)
    orders_last_12m = [o for o in orders if o.created_at >= last_12m_start]
    orders_previous = [o for o in orders if o.created_at < last_12m_start]

    mtbf_12m = 0
    mtbf_prev = 0
    if len(orders_last_12m) > 1:
        intervals_12m = []
        prev = None
        for o in orders_last_12m:
            if prev:
                intervals_12m.append((o.created_at - prev).total_seconds() / 3600.0)
            prev = o.created_at
        mtbf_12m = np.mean(intervals_12m) if intervals_12m else 0
    if len(orders_previous) > 1:
        intervals_prev = []
        prev = None
        for o in orders_previous:
            if prev:
                intervals_prev.append((o.created_at - prev).total_seconds() / 3600.0)
            prev = o.created_at
        mtbf_prev = np.mean(intervals_prev) if intervals_prev else 0

    tendencia = ""
    if mtbf_prev > 0 and mtbf_12m > 0:
        cambio = (mtbf_12m - mtbf_prev) / mtbf_prev * 100
        if cambio > 5:
            tendencia = f"↑ Mejora {cambio:.1f}%"
        elif cambio < -5:
            tendencia = f"↓ Empeora {abs(cambio):.1f}%"
        else:
            tendencia = "→ Estable"

    # -----------------------------------------------------------------
    # 11. Top 5 peores fallas
    # -----------------------------------------------------------------
    worst_failures = sorted(orders, key=lambda x: x.downtime_hours, reverse=True)[:5]
    top_failures = [{'id': o.id, 'number': o.number, 'downtime': o.downtime_hours} for o in worst_failures]

    # -----------------------------------------------------------------
    # 12. Pareto (con porcentaje acumulado para el frontend)
    # -----------------------------------------------------------------
    failure_type_counts = Counter(o.failure_type for o in orders if o.failure_type)
    failure_type_pareto = [{'tipo': k, 'count': v, 'porcentaje': round(v / n * 100, 1)} for k, v in failure_type_counts.most_common()]

    # Calcular porcentaje acumulado para Pareto
    cumulative = 0
    for item in failure_type_pareto:
        cumulative += item['porcentaje']
        item['porcentaje_acumulado'] = round(cumulative, 1)

    root_cause_counts = Counter(o.root_cause for o in orders if o.root_cause)
    root_cause_pareto = [{'causa': k, 'count': v, 'porcentaje': round(v / n * 100, 1)} for k, v in root_cause_counts.most_common()]

    cumulative = 0
    for item in root_cause_pareto:
        cumulative += item['porcentaje']
        item['porcentaje_acumulado'] = round(cumulative, 1)

    # -----------------------------------------------------------------
    # 13. Disponibilidad por períodos (opcional)
    # -----------------------------------------------------------------
    def availability_in_period(period_start, period_end):
        period_orders = [o for o in orders if period_start <= o.created_at <= period_end]
        if not period_orders:
            return None
        period_downtime = sum(o.downtime_hours for o in period_orders)
        period_hours = (period_end - period_start).total_seconds() / 3600.0
        if period_hours <= 0:
            return None
        disponibilidad = max(0, (period_hours - period_downtime) / period_hours * 100)
        return {
            'valor': disponibilidad,
            'advertencia': 'Basado en tiempo calendario (24/7). Si el equipo opera menos horas al día, este valor puede no reflejar la disponibilidad real.'
        }

    now = datetime.utcnow()
    availability_12m = availability_in_period(now - timedelta(days=365), now)
    availability_90d = availability_in_period(now - timedelta(days=90), now)
    availability_2025 = availability_in_period(datetime(2025, 1, 1), datetime(2025, 12, 31)) if now.year >= 2025 else None
    availability_2024 = availability_in_period(datetime(2024, 1, 1), datetime(2024, 12, 31))

    # -----------------------------------------------------------------
    # 14. Health Score
    # -----------------------------------------------------------------
    score_availability = min(1, operational_availability / 95) * 40 if operational_availability else 0
    score_mtbf = min(1, mtbf_real / 1000) * 30 if mtbf_real else 0
    score_mttr = min(1, 8 / mttr) * 20 if mttr > 0 else 0
    score_cost = min(1, 5000 / avg_failure_cost) * 10 if avg_failure_cost > 0 else 0
    health_score = score_availability + score_mtbf + score_mttr + score_cost
    health_score = min(100, max(0, health_score))

    if health_score >= 85:
        health_status = "🟢 Excelente"
    elif health_score >= 70:
        health_status = "🟢 Buena"
    elif health_score >= 50:
        health_status = "🟡 Aceptable"
    elif health_score >= 30:
        health_status = "🟠 Deficiente"
    else:
        health_status = "🔴 Crítica"

    # -----------------------------------------------------------------
    # 15. Interpretación
    # -----------------------------------------------------------------
    def interpret_mtbf(value):
        if value < 100:
            return "⚠️ Confiabilidad baja. Fallas frecuentes."
        elif value < 500:
            return "⚠️ Confiabilidad media. Puede mejorar."
        else:
            return "✅ Confiabilidad alta."

    def interpret_mttr(value):
        if value < 2:
            return "✅ Tiempo de reparación excelente."
        elif value < 12:
            return "✅ Tiempo de reparación aceptable."
        else:
            return "⚠️ Tiempo de reparación elevado."

    def interpret_availability(value):
        if value < 90:
            return "🔴 Disponibilidad crítica."
        elif value < 95:
            return "🟡 Disponibilidad aceptable."
        else:
            return "🟢 Disponibilidad excelente."

    # -----------------------------------------------------------------
    # 16. Resumen ejecutivo
    # -----------------------------------------------------------------
    general_score = (operational_availability / 100 * 40 +
                     min(100, mtbf_real / 1000 * 30) +
                     min(100, 12 / mttr * 20) +
                     min(100, 10000 / avg_failure_cost * 10)) if avg_failure_cost > 0 else 0
    general_score = min(100, max(0, general_score))

    if general_score >= 80:
        resumen_nivel = "Excelente"
        resumen_color = "🟢"
    elif general_score >= 60:
        resumen_nivel = "Buena"
        resumen_color = "🟢"
    elif general_score >= 40:
        resumen_nivel = "Aceptable"
        resumen_color = "🟡"
    elif general_score >= 20:
        resumen_nivel = "Deficiente"
        resumen_color = "🟠"
    else:
        resumen_nivel = "Crítica"
        resumen_color = "🔴"

    resumen = f"""
    {resumen_color} <strong>Diagnóstico general: {resumen_nivel}</strong> (puntuación {general_score:.1f}/100)

    • <strong>Disponibilidad operacional:</strong> {operational_availability:.2f}% → {interpret_availability(operational_availability)}
    • <strong>Confiabilidad (MTBF):</strong> {mtbf_real:.0f} h → {interpret_mtbf(mtbf_real)}
    • <strong>Mantenibilidad (MTTR):</strong> {mttr:.1f} h → {interpret_mttr(mttr)}

    • <strong>Impacto económico:</strong> {nivel_impacto} (índice {impacto_economico:.0f} = fallas/año × costo/hora)
    • <strong>Tendencia de confiabilidad:</strong> {tendencia if tendencia else "No hay datos suficientes"}
    • <strong>Salud del activo:</strong> {health_status} ({health_score:.1f}/100)

    • <strong>Costo anual esperado de fallas:</strong> ${expected_annual_failure_cost:,.2f} MXN
    • <strong>Top 3 fallas más largas:</strong> {', '.join([f"OT #{f['number']} ({f['downtime']:.1f}h)" for f in top_failures[:3]])}
    • <strong>Falla más frecuente:</strong> {failure_type_pareto[0]['tipo'] if failure_type_pareto else 'N/A'} ({failure_type_pareto[0]['porcentaje']:.1f}%)
    • <strong>Causa raíz principal:</strong> {root_cause_pareto[0]['causa'] if root_cause_pareto else 'N/A'}

    📊 <strong>Recomendación:</strong>
    """
    if mtbf_real < 100:
        resumen += " Priorizar reducción de frecuencia de fallas mediante análisis de causas raíz y rediseño de mantenimiento."
    elif mttr > 12:
        resumen += " Enfocar esfuerzos en reducir el tiempo de reparación: optimizar repuestos, procedimientos y capacitación."
    else:
        resumen += " Mantener la estrategia actual y monitorear tendencias."

    # -----------------------------------------------------------------
    # 17. Resultado final
    # -----------------------------------------------------------------
    result = {
        # Variables base
        'n': n,
        'total_downtime': total_downtime,
        'period_operating_hours': period_operating_hours,
        'downtime_cost_per_hour': downtime_cost_per_hour,
        'first_failure_date': first_failure_date,
        'last_failure_date': last_failure_date,
        'commissioning_date': commissioning_date,
        'ttf': ttf,
        # MTTR
        'mttr': mttr,
        'mttr_median': mttr_median,
        'mttr_std': mttr_std,
        'mttr_max': mttr_max,
        'mttr_min': mttr_min,
        'outlier_count': outlier_count,
        # MTBF
        'mtbf_real': mtbf_real,
        'mtbf_median': mtbf_median,
        'mtbf_std': mtbf_std,
        'mtbf_outlier_count': mtbf_outlier_count,
        'mtbf_approx': mtbf_approx,
        # Disponibilidades
        'inherent_availability': inherent_availability,
        'operational_availability': operational_availability,
        'availability_12m': availability_12m,
        'availability_90d': availability_90d,
        'availability_2025': availability_2025,
        'availability_2024': availability_2024,
        # Tasa de fallas y confiabilidad
        'failure_rate': failure_rate,
        'failures_per_year': failures_per_year,
        'reliability': reliability_values,
        'expected_annual_failure_cost': expected_annual_failure_cost,
        # Costos
        'total_downtime_cost': total_downtime_cost,
        'avg_failure_cost': avg_failure_cost,
        # Impacto económico
        'impacto_economico': {
            'indice': impacto_economico,
            'nivel': nivel_impacto,
            'descripcion': 'Índice = fallas/año × costo hora parada. No incluye seguridad, medio ambiente ni calidad.'
        },
        'tendencia': tendencia,
        'top_failures': top_failures,
        'failure_type_pareto': failure_type_pareto,
        'root_cause_pareto': root_cause_pareto,
        'health_score': health_score,
        'health_status': health_status,
        'interpretacion': {
            'mtbf': interpret_mtbf(mtbf_real),
            'mttr': interpret_mttr(mttr),
            'disponibilidad': interpret_availability(operational_availability),
        },
        'resumen_ejecutivo': resumen,
        'detalles_calculo': {
            'mttr': {'formula': 'MTTR = ΣDT / n', 'sustitucion': f'MTTR = {total_downtime:.2f} / {n}', 'resultado': f'{mttr:.2f} h'},
            'mtbf_real': {'formula': 'MTBF = promedio(intervalos entre fallas consecutivas)', 'sustitucion': f'Basado en {len(intervals)} intervalos', 'resultado': f'{mtbf_real:.2f} h'},
            'disponibilidad_inherente': {'formula': 'Ai = MTBF / (MTBF + MTTR)', 'sustitucion': f'Ai = {mtbf_real:.2f} / ({mtbf_real:.2f} + {mttr:.2f})', 'resultado': f'{inherent_availability:.2f}%'},
        }
    }
    return result