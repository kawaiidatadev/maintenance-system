from flask import render_template, jsonify, request
from flask_login import login_required
from app.models.equipment import Equipment
from app.services.ram_service import calculate_ram_indicators
from app.models.work_order import WorkOrder
from . import ram_dashboard_bp


@ram_dashboard_bp.route('/')
@login_required
def index():
    """Página principal del dashboard RAM"""
    # Cambiar filter_by(is_active=True) por status != 'Fuera de Servicio'
    equipments = Equipment.query.filter(Equipment.status != 'Fuera de Servicio').all()
    return render_template('ram/dashboard.html', equipments=equipments)


@ram_dashboard_bp.route('/data')
@login_required
def get_data():
    """Endpoint JSON con indicadores RAM para todos los equipos"""
    # Cambiar filter_by(is_active=True) por status != 'Fuera de Servicio'
    equipments = Equipment.query.filter(Equipment.status != 'Fuera de Servicio').all()
    result = []
    for eq in equipments:
        ram = calculate_ram_indicators(eq.id)
        if ram and ram.get('n', 0) > 0:
            result.append({
                'equipment_id': eq.id,
                'code': eq.code,
                'name': eq.name,
                'mtbf': round(ram['mtbf_real'], 1),
                'mttr': round(ram['mttr'], 1),
                'availability': round(ram['operational_availability'], 2),
                'health_score': round(ram['health_score'], 1),
                'failures_per_year': round(ram['failures_per_year'], 2),
                'total_downtime': round(ram['total_downtime'], 1),
                'last_failure_date': ram.get('last_failure_date').isoformat() if ram.get('last_failure_date') else None,
            })
    return jsonify(result)


@ram_dashboard_bp.route('/equipment/<int:equipment_id>')
@login_required
def get_equipment_detail(equipment_id):
    """Datos detallados de un equipo para gráficos interactivos"""
    ram = calculate_ram_indicators(equipment_id)
    if not ram or ram.get('n', 0) == 0:
        return jsonify({'error': 'No hay datos suficientes'}), 404

    # Obtener histórico de fallas
    orders = WorkOrder.query.filter(
        WorkOrder.equipment_id == equipment_id,
        WorkOrder.work_type == 'corrective',
        WorkOrder.status == 'closed',
        WorkOrder.downtime_hours.isnot(None)
    ).order_by(WorkOrder.created_at).all()

    timeline = [{
        'date': o.created_at.isoformat(),
        'downtime': o.downtime_hours,
        'failure_type': o.failure_type,
        'order_id': o.id,
        'order_number': o.number
    } for o in orders]

    # Obtener el equipo para código/nombre
    eq = Equipment.query.get(equipment_id)

    return jsonify({
        'equipment': {
            'id': eq.id,
            'code': eq.code,
            'name': eq.name
        },
        'ram': {
            'mtbf': ram['mtbf_real'],
            'mttr': ram['mttr'],
            'availability': ram['operational_availability'],
            'health_score': ram['health_score'],
            'failures_per_year': ram['failures_per_year'],
            'total_downtime': ram['total_downtime']
        },
        'timeline': timeline,
        'pareto_failure_types': ram.get('failure_type_pareto', []),
        'pareto_root_causes': ram.get('root_cause_pareto', [])
    })