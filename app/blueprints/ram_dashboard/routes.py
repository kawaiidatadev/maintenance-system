from flask import render_template, jsonify, request
from flask_login import login_required
from app.models.equipment import Equipment
from app.services.ram_service import calculate_ram_indicators
from app.models.work_order import WorkOrder
from . import ram_dashboard_bp
from datetime import datetime, date, timedelta
import numpy as np


@ram_dashboard_bp.route('/')
@login_required
def index():
    """Página principal del dashboard RAM"""
    equipments = Equipment.query.filter(Equipment.status != 'Fuera de Servicio').all()
    return render_template('ram/dashboard.html', equipments=equipments)


@ram_dashboard_bp.route('/data')
@login_required
def get_data():
    """
    Endpoint JSON con indicadores RAM para todos los equipos.
    Soporta filtro de período: all, 12m, 6m, 90d
    Devuelve también valores del período anterior para calcular tendencias.
    """
    # Obtener parámetro de período
    period = request.args.get('period', 'all')
    equipments = Equipment.query.filter(Equipment.status != 'Fuera de Servicio').all()
    result = []

    # Calcular fechas según el período seleccionado
    now = datetime.utcnow()

    if period == '12m':
        current_start = now - timedelta(days=365)
        previous_start = now - timedelta(days=730)
        previous_end = now - timedelta(days=365)
    elif period == '6m':
        current_start = now - timedelta(days=182)
        previous_start = now - timedelta(days=364)
        previous_end = now - timedelta(days=182)
    elif period == '90d':
        current_start = now - timedelta(days=90)
        previous_start = now - timedelta(days=180)
        previous_end = now - timedelta(days=90)
    else:  # 'all'
        current_start = None
        previous_start = None
        previous_end = None

    for eq in equipments:
        # Calcular indicadores para el período actual
        ram_current = calculate_ram_indicators(eq.id, start_date=current_start, end_date=now)

        if not ram_current or ram_current.get('n', 0) == 0:
            continue

        item = {
            'equipment_id': eq.id,
            'code': eq.code,
            'name': eq.name,
            'mtbf': round(ram_current['mtbf_real'], 1),
            'mttr': round(ram_current['mttr'], 1),
            'availability': round(ram_current['operational_availability'], 2),
            'health_score': round(ram_current['health_score'], 1),
            'failures_per_year': round(ram_current['failures_per_year'], 2),
            'total_downtime': round(ram_current['total_downtime'], 1),
            'last_failure_date': ram_current.get('last_failure_date').isoformat() if ram_current.get('last_failure_date') else None,
        }

        # Calcular valores del período anterior para tendencias
        if previous_start and previous_end:
            ram_previous = calculate_ram_indicators(eq.id, start_date=previous_start, end_date=previous_end)
            if ram_previous and ram_previous.get('n', 0) > 0:
                item['mtbf_prev'] = round(ram_previous['mtbf_real'], 1)
                item['availability_prev'] = round(ram_previous['operational_availability'], 2)
                item['health_prev'] = round(ram_previous['health_score'], 1)
            else:
                item['mtbf_prev'] = None
                item['availability_prev'] = None
                item['health_prev'] = None
        else:
            item['mtbf_prev'] = None
            item['availability_prev'] = None
            item['health_prev'] = None

        result.append(item)

    return jsonify(result)


@ram_dashboard_bp.route('/equipment/<int:equipment_id>')
@login_required
def get_equipment_detail(equipment_id):
    """
    Datos detallados de un equipo para gráficos interactivos.
    Soporta filtro de período a través del parámetro 'period'.
    """
    # Obtener período del request
    period = request.args.get('period', 'all')
    now = datetime.utcnow()

    # Calcular fechas según período
    if period == '12m':
        start_date = now - timedelta(days=365)
    elif period == '6m':
        start_date = now - timedelta(days=182)
    elif period == '90d':
        start_date = now - timedelta(days=90)
    else:
        start_date = None

    # Calcular RAM con filtro de fechas
    ram = calculate_ram_indicators(equipment_id, start_date=start_date, end_date=now)

    if not ram or ram.get('n', 0) == 0:
        return jsonify({
            'error': f'No hay datos suficientes para el período seleccionado ({period})'
        }), 404

    # ==========================
    # Pareto de tipos de falla (con acumulado)
    # ==========================
    pareto_failure_types = ram.get('failure_type_pareto', [])

    if pareto_failure_types:
        cumulative = 0
        for item in pareto_failure_types:
            porcentaje = item.get('porcentaje', 0)
            cumulative += porcentaje
            item['porcentaje_acumulado'] = round(cumulative, 1)

    # ==========================
    # Pareto de causas raíz (con acumulado)
    # ==========================
    pareto_root_causes = ram.get('root_cause_pareto', [])

    if pareto_root_causes:
        cumulative = 0
        for item in pareto_root_causes:
            porcentaje = item.get('porcentaje', 0)
            cumulative += porcentaje
            item['porcentaje_acumulado'] = round(cumulative, 1)

    # ==========================
    # Histórico de fallas (filtrado por período)
    # ==========================
    query = WorkOrder.query.filter(
        WorkOrder.equipment_id == equipment_id,
        WorkOrder.work_type == 'corrective',
        WorkOrder.status == 'closed',
        WorkOrder.downtime_hours.isnot(None)
    )

    if start_date:
        query = query.filter(WorkOrder.created_at >= start_date)

    orders = query.order_by(WorkOrder.created_at.desc()).all()

    timeline = [
        {
            'date': o.created_at.isoformat(),
            'downtime': o.downtime_hours,
            'failure_type': o.failure_type,
            'order_id': o.id,
            'order_number': o.number
        }
        for o in orders
    ]

    # ==========================
    # Información del equipo
    # ==========================
    eq = Equipment.query.get_or_404(equipment_id)

    # ==========================
    # Respuesta JSON
    # ==========================
    return jsonify({
        'equipment': {
            'id': eq.id,
            'code': eq.code,
            'name': eq.name
        },
        'ram': {
            'mtbf': ram.get('mtbf_real', 0),
            'mttr': ram.get('mttr', 0),
            'availability': ram.get('operational_availability', 0),
            'health_score': ram.get('health_score', 0),
            'failures_per_year': ram.get('failures_per_year', 0),
            'total_downtime': ram.get('total_downtime', 0)
        },
        'timeline': timeline,
        'pareto_failure_types': pareto_failure_types,
        'pareto_root_causes': pareto_root_causes
    })


@ram_dashboard_bp.route('/bathtub/<int:equipment_id>')
@login_required
def bathtub_data(equipment_id):
    """
    Devuelve tasas de falla por período (trimestres) para dibujar la curva de bañera.
    Utiliza horas de operación reales cuando están disponibles, o tiempo calendario como fallback.
    """
    equipment = Equipment.query.get(equipment_id)
    if not equipment:
        return jsonify({'error': 'Equipo no encontrado'}), 404

    # Obtener fecha de puesta en marcha
    commissioning_date = equipment.commissioning_date
    if not commissioning_date:
        return jsonify({'error': 'Equipo sin fecha de puesta en marcha'}), 400

    # Convertir a datetime si es date
    if isinstance(commissioning_date, date):
        start_date = datetime.combine(commissioning_date, datetime.min.time())
    else:
        start_date = commissioning_date

    # Obtener todas las órdenes correctivas cerradas
    orders = WorkOrder.query.filter(
        WorkOrder.equipment_id == equipment_id,
        WorkOrder.work_type == 'corrective',
        WorkOrder.status == 'closed',
        WorkOrder.created_at.isnot(None)
    ).order_by(WorkOrder.created_at).all()

    if not orders:
        return jsonify({'error': 'No hay datos de fallas'}), 404

    # Determinar el período a analizar
    now = datetime.utcnow()

    # Dividir la vida en períodos (trimestrales, mínimo 4 períodos)
    total_seconds = (now - start_date).total_seconds()
    total_months = total_seconds / (30.44 * 24 * 3600)
    num_periods = max(4, int(np.ceil(total_months / 3)))
    periods = []
    failure_rates = []

    for i in range(num_periods):
        period_start = start_date + timedelta(days=i * 91.25)  # ~3 meses
        period_end = start_date + timedelta(days=(i + 1) * 91.25)

        # Contar fallas en este período
        count = sum(1 for o in orders if period_start <= o.created_at < period_end)

        # Calcular horas operadas en el período usando el método del equipo
        hours_at_end = equipment.calculate_operating_hours(reference_date=period_end)
        hours_at_start = equipment.calculate_operating_hours(reference_date=period_start)
        operating_hours_in_period = max(0, hours_at_end - hours_at_start)

        if operating_hours_in_period <= 0:
            # Fallback: usar tiempo calendario
            period_hours = (period_end - period_start).total_seconds() / 3600.0
            operating_hours_in_period = period_hours if period_hours > 0 else 1

        # Tasa de fallas = fallas / hora * 8760 (fallas por año)
        failure_rate = (count / operating_hours_in_period) * 8760 if operating_hours_in_period > 0 else 0

        periods.append(f"Trimestre {i + 1}")
        failure_rates.append(round(failure_rate, 2))

    # Calcular tasa de fallas actual (global)
    total_operating_hours = equipment.calculate_operating_hours(
        reference_date=now) - equipment.calculate_operating_hours(reference_date=start_date)
    if total_operating_hours > 0:
        current_failure_rate = round((len(orders) / total_operating_hours) * 8760, 2)
    else:
        current_failure_rate = 0

    return jsonify({
        'periods': periods,
        'failure_rates': failure_rates,
        'current_failure_rate': current_failure_rate,
        'total_operating_hours': round(total_operating_hours, 0)
    })