from flask import render_template, jsonify, request
from flask_login import login_required
from app.models.equipment import Equipment
from app.services.ram_service import calculate_ram_indicators
from app.models.work_order import WorkOrder
from . import ram_dashboard_bp
from datetime import datetime, date, timedelta
import numpy as np
import requests
import json

# Configuración de Ollama
# OLLAMA_URL = "http://localhost:11434/api/generate"
OLLAMA_URL = "http://host.docker.internal:11434/api/generate"
OLLAMA_MODEL = "llama3.2:3b"

# Importar funciones de contexto ampliado para IA
from app.services.ram_ai_context import (
    get_preventive_summary,
    get_carcas_analysis,
    get_technician_summary,
    get_criticality_and_costs,
    get_full_equipment_context
)

# Importar utilidades de moneda
from app.utils.currency_utils import format_amount, get_system_base_currency, get_user_currency


@ram_dashboard_bp.route('/')
@login_required
def index():
    """Página principal del dashboard RAM"""
    equipments = Equipment.query.filter(Equipment.status != 'Fuera de Servicio').all()
    return render_template('ram/dashboard.html', equipments=equipments)


@ram_dashboard_bp.route('/data')
@login_required
def get_data():
    """Endpoint JSON con indicadores RAM para todos los equipos."""
    period = request.args.get('period', 'all')
    equipments = Equipment.query.filter(Equipment.status != 'Fuera de Servicio').all()
    result = []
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
    else:
        current_start = None
        previous_start = None
        previous_end = None

    if not equipments:
        return jsonify({
            'data': [],
            'has_data': False,
            'message': 'No hay equipos registrados en el sistema',
            'total_equipments': 0,
            'total_with_data': 0
        })

    for eq in equipments:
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
            'last_failure_date': ram_current.get('last_failure_date').isoformat() if ram_current.get(
                'last_failure_date') else None,
            'datos_insuficientes': ram_current.get('datos_insuficientes', False),
            'razon': ram_current.get('razon', '')
        }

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

    return jsonify({
        'data': result,
        'has_data': len(result) > 0,
        'message': f'{len(result)} equipos con datos RAM' if result else 'No hay datos suficientes para el período seleccionado',
        'total_equipments': len(equipments),
        'total_with_data': len(result)
    })


@ram_dashboard_bp.route('/equipment/<int:equipment_id>')
@login_required
def get_equipment_detail(equipment_id):
    """Datos detallados de un equipo para gráficos interactivos"""
    period = request.args.get('period', 'all')
    now = datetime.utcnow()

    if period == '12m':
        start_date = now - timedelta(days=365)
    elif period == '6m':
        start_date = now - timedelta(days=182)
    elif period == '90d':
        start_date = now - timedelta(days=90)
    else:
        start_date = None

    ram = calculate_ram_indicators(equipment_id, start_date=start_date, end_date=now)

    if not ram or ram.get('n', 0) == 0:
        return jsonify({
            'error': f'No hay datos suficientes para el período seleccionado ({period})',
            'has_data': False,
            'message': 'Este equipo no tiene órdenes de trabajo correctivas cerradas en el período seleccionado.'
        }), 404

    pareto_failure_types = ram.get('failure_type_pareto', [])
    if pareto_failure_types:
        cumulative = 0
        for item in pareto_failure_types:
            porcentaje = item.get('porcentaje', 0)
            cumulative += porcentaje
            item['porcentaje_acumulado'] = round(cumulative, 1)

    pareto_root_causes = ram.get('root_cause_pareto', [])
    if pareto_root_causes:
        cumulative = 0
        for item in pareto_root_causes:
            porcentaje = item.get('porcentaje', 0)
            cumulative += porcentaje
            item['porcentaje_acumulado'] = round(cumulative, 1)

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

    eq = Equipment.query.get_or_404(equipment_id)

    return jsonify({
        'equipment': {
            'id': eq.id,
            'code': eq.code,
            'name': eq.name,
            'datos_insuficientes': ram.get('datos_insuficientes', False),
            'razon': ram.get('razon', '')
        },
        'has_data': True,
        'ram': {
            'mtbf': ram.get('mtbf_real', 0),
            'mttr': ram.get('mttr', 0),
            'availability': ram.get('operational_availability', 0),
            'health_score': ram.get('health_score', 0),
            'failures_per_year': ram.get('failures_per_year', 0),
            'total_downtime': ram.get('total_downtime', 0),
            'datos_insuficientes': ram.get('datos_insuficientes', False)
        },
        'timeline': timeline,
        'pareto_failure_types': pareto_failure_types,
        'pareto_root_causes': pareto_root_causes
    })


@ram_dashboard_bp.route('/bathtub/<int:equipment_id>')
@login_required
def bathtub_data(equipment_id):
    """Devuelve tasas de falla por período para la curva de bañera"""
    equipment = Equipment.query.get(equipment_id)
    if not equipment:
        return jsonify({'error': 'Equipo no encontrado'}), 404

    commissioning_date = equipment.commissioning_date
    if not commissioning_date:
        return jsonify({'error': 'Equipo sin fecha de puesta en marcha'}), 400

    if isinstance(commissioning_date, date):
        start_date = datetime.combine(commissioning_date, datetime.min.time())
    else:
        start_date = commissioning_date

    orders = WorkOrder.query.filter(
        WorkOrder.equipment_id == equipment_id,
        WorkOrder.work_type == 'corrective',
        WorkOrder.status == 'closed',
        WorkOrder.created_at.isnot(None)
    ).order_by(WorkOrder.created_at).all()

    if not orders:
        return jsonify({
            'periods': [],
            'failure_rates': [],
            'current_failure_rate': 0,
            'total_operating_hours': 0,
            'has_data': False,
            'message': 'No hay datos de fallas para generar la curva de bañera'
        })

    now = datetime.utcnow()
    total_seconds = (now - start_date).total_seconds()
    total_months = total_seconds / (30.44 * 24 * 3600)
    num_periods = max(4, int(np.ceil(total_months / 3)))
    periods = []
    failure_rates = []

    for i in range(num_periods):
        period_start = start_date + timedelta(days=i * 91.25)
        period_end = start_date + timedelta(days=(i + 1) * 91.25)

        count = sum(1 for o in orders if period_start <= o.created_at < period_end)

        hours_at_end = equipment.calculate_operating_hours(reference_date=period_end)
        hours_at_start = equipment.calculate_operating_hours(reference_date=period_start)
        operating_hours_in_period = max(0, hours_at_end - hours_at_start)

        if operating_hours_in_period <= 0:
            period_hours = (period_end - period_start).total_seconds() / 3600.0
            operating_hours_in_period = period_hours if period_hours > 0 else 1

        failure_rate = (count / operating_hours_in_period) * 8760 if operating_hours_in_period > 0 else 0

        periods.append(f"Trimestre {i + 1}")
        failure_rates.append(round(failure_rate, 2))

    total_operating_hours = equipment.calculate_operating_hours(
        reference_date=now) - equipment.calculate_operating_hours(reference_date=start_date)
    current_failure_rate = round((len(orders) / total_operating_hours) * 8760, 2) if total_operating_hours > 0 else 0

    return jsonify({
        'periods': periods,
        'failure_rates': failure_rates,
        'current_failure_rate': current_failure_rate,
        'total_operating_hours': round(total_operating_hours, 0),
        'has_data': True
    })


# ============================================
# ANÁLISIS CON IA
# ============================================
@ram_dashboard_bp.route('/smart-summary/<int:equipment_id>')
@login_required
def smart_summary(equipment_id):
    from app.services.ram_smart_summary import generate_smart_summary
    summary = generate_smart_summary(equipment_id)
    return jsonify({'summary': summary})


@ram_dashboard_bp.route('/ai-analysis/<int:equipment_id>')
@login_required
def ai_analysis(equipment_id):
    """Genera un análisis completo del equipo usando IA (Ollama)."""
    print("\n" + "=" * 80)
    print("🤖 ANÁLISIS CON IA - INICIO")
    print(f"📊 Equipo ID: {equipment_id}")
    print("=" * 80)

    # 1. Obtener datos RAM del equipo
    print("📡 Obteniendo datos RAM del equipo...")
    ram = calculate_ram_indicators(equipment_id, start_date=None, end_date=None)

    if not ram or ram.get('n', 0) == 0:
        print("❌ Error: No hay datos suficientes para analizar este equipo")
        return jsonify({'error': 'No hay datos suficientes para analizar este equipo'}), 400

    print(f"✅ Datos RAM obtenidos: {ram['n']} fallas registradas")

    # 2. Obtener datos del equipo
    equipment = Equipment.query.get(equipment_id)
    print(f"✅ Equipo: {equipment.code if equipment else 'N/A'} - {equipment.name if equipment else 'N/A'}")

    # 3. Obtener contexto completo
    print("📡 Obteniendo contexto ampliado optimizado...")
    context = get_full_equipment_context(equipment_id)

    finanzas = context.get('finanzas')
    preventive = context.get('preventivo', [])
    carcas = context.get('carcas')
    technicians = context.get('tecnicos', [])
    costos_base = context.get('costos_base', {})

    print(f"   - Finanzas: {'✅ disponible' if finanzas else '❌ sin datos'}")
    print(f"   - Preventivo: {len(preventive)} grupos")
    print(f"   - Técnicos: {len(technicians)} técnicos")

    # 4. Construir textos resumidos (SIN format_amount_advanced)
    finanzas_text = ""
    if finanzas:
        work_orders = finanzas.get('work_orders')
        external = finanzas.get('external_services')
        inventory = finanzas.get('inventory')

        # Función simple para formatear montos
        def fmt(amount):
            if amount is None:
                return 'N/A'
            return f"${amount:,.2f} MXN"

        # Work Orders
        wo_text = ""
        if work_orders:
            total_orders = work_orders.get('total_orders', 0)
            total_downtime = work_orders.get('total_downtime_hours', 0)
            total_cost = work_orders.get('total_cost', 0)
            failures_per_year = work_orders.get('failures_per_year', 0)
            percentiles = work_orders.get('percentiles', {})
            top_failures = work_orders.get('top_5_failures', [])
            top_types = work_orders.get('top_failure_types', [])

            wo_text = f"""
    DETALLE DE ÓRDENES DE TRABAJO:
      • Total de órdenes: {total_orders}
      • Total downtime: {total_downtime} horas
      • Costo total de paro: {fmt(total_cost)}
      • Fallas por año: {failures_per_year}

      Percentiles de downtime:
        • P10: {percentiles.get('p10', 0)}h | P50: {percentiles.get('p50', 0)}h | P90: {percentiles.get('p90', 0)}h

      Top 5 fallas más costosas:
    """
            if top_failures:
                for f in top_failures:
                    wo_text += f"    • OT #{f['number']}: {f['downtime']}h → {fmt(f['cost'])} ({f['failure_type']})\n"
            else:
                wo_text += "    • No hay datos\n"

            wo_text += "\n  Tipos de falla más comunes:\n"
            if top_types:
                for t in top_types:
                    wo_text += f"    • {t['type']}: {t['count']} fallas ({t['percentage']}%)\n"
            else:
                wo_text += "    • No hay datos\n"
        else:
            wo_text = "  • No hay órdenes de trabajo registradas\n"

        # External Services
        ext_text = ""
        if external:
            total_services = external.get('total_services', 0)
            total_cost_ext = external.get('total_cost', 0)
            avg_cost_ext = external.get('avg_cost', 0)
            top_services = external.get('top_3_services', [])

            ext_text = f"""
    SERVICIOS EXTERNOS:
      • Total servicios: {total_services}
      • Costo total: {fmt(total_cost_ext)}
      • Costo promedio: {fmt(avg_cost_ext)}

      Top 3 servicios más costosos:
    """
            if top_services:
                for s in top_services:
                    ext_text += f"    • {s['code']}: {s['title']} → {fmt(s['cost'])} ({s['provider']})\n"
            else:
                ext_text += "    • No hay datos\n"
        else:
            ext_text = "  • No hay servicios externos registrados\n"

        # Inventory
        inv_text = ""
        if inventory:
            total_items = inventory.get('total_items_used', 0)
            total_units = inventory.get('total_units', 0)
            total_cost_inv = inventory.get('total_cost', 0)
            top_items = inventory.get('top_items', [])

            inv_text = f"""
    REFACCIONES Y CONSUMIBLES:
      • Ítems diferentes usados: {total_items}
      • Total unidades: {total_units}
      • Costo total: {fmt(total_cost_inv)}

      Top 5 refacciones más usadas:
    """
            if top_items:
                for item in top_items:
                    inv_text += f"    • {item['name']} ({item['code']}): {item['total_used']} uds → {fmt(item['total_cost'])}\n"
            else:
                inv_text += "    • No hay datos\n"
        else:
            inv_text = "  • No hay consumos de refacciones registrados\n"

        grand_total = finanzas.get('grand_total', 0)
        annualized_cost = finanzas.get('annualized_cost', 0)
        cost_per_failure = finanzas.get('cost_per_failure', 0)
        cost_dist = finanzas.get('cost_distribution', {})

        finanzas_text = f"""
    === RESUMEN FINANCIERO AGREGADO ===
    Costo total acumulado: {fmt(grand_total)}
    Costo anualizado estimado: {fmt(annualized_cost)}/año
    Costo por falla (promedio): {fmt(cost_per_failure)}

    Distribución de costos:
      • Órdenes de trabajo: {cost_dist.get('ordenes_trabajo', 0)}%
      • Servicios externos: {cost_dist.get('servicios_externos', 0)}%
      • Refacciones: {cost_dist.get('refacciones', 0)}%

    {wo_text}
    {ext_text}
    {inv_text}
    """
    else:
        finanzas_text = "⚠️ No hay datos financieros disponibles para este equipo."

    # Texto de preventivo
    prev_text = ""
    if preventive:
        prev_text = "\n".join(
            [f"- Grupo '{p['grupo']}' (cada {p['frecuencia']}) - Próxima: {p['proxima_fecha']}" for p in preventive])
    else:
        prev_text = "No hay mantenimiento preventivo registrado."

    # Texto de técnicos
    tech_text = ""
    if technicians:
        tech_text = "\n".join([f"- {t['nombre']}: {t['ordenes_completadas']} órdenes completadas" for t in technicians])
    else:
        tech_text = "Sin técnicos asignados históricamente."

    # Texto de CAR/CAS
    carcas_text = ""
    if carcas:
        carcas_text = f"""
- Costo estimado de reparación: ${carcas['costo_reparacion']:,.2f}
- Costo estimado de sustitución: ${carcas['costo_sustitucion']:,.2f}
- Vida útil remanente: {carcas['vida_util_remanente']:.0f} horas
- Decisión sugerida: {carcas['decision_sugerida']}
"""
    else:
        carcas_text = "No hay datos para análisis CAR/CAS."

    # Texto de costos base
    criticidad_text = f"""
- Nivel de criticidad: {costos_base.get('criticidad', 'No definida')}
- Costo del equipo: ${costos_base.get('costo_equipo', 0):,.2f}
- Costo hora de parada: ${costos_base.get('costo_hora_parada', 0):,.2f}
- Disponibilidad requerida: {costos_base.get('disponibilidad_requerida', 'No definida')}
- Modelo de mantenimiento: {costos_base.get('modelo_mantenimiento', 'No definido')}
"""

    # 5. Obtener valores seguros para todas las claves
    mtbf_real = ram.get('mtbf_real', 0)
    mtbf_approx = mtbf_real if mtbf_real > 0 else 0
    mttr_std = ram.get('mttr_std', 0)
    tendencia = ram.get('tendencia', 'Sin datos')
    failure_type_pareto = ram.get('failure_type_pareto', [])
    root_cause_pareto = ram.get('root_cause_pareto', [])
    n_fallas = ram.get('n', 0)
    datos_insuficientes = ram.get('datos_insuficientes', False)
    razon = ram.get('razon', '')

    # 6. Construir prompt completo (con valores seguros)
    print("📝 Construyendo prompt para IA...")

    # ============================================================
    # ADAPTACIÓN PARA POCOS DATOS
    # ============================================================
    if datos_insuficientes or n_fallas < 3:
        # Instrucción específica para cuando hay pocos datos
        prompt = f"""
Eres un experto en confiabilidad industrial y mantenimiento. El siguiente equipo TIENE MUY POCOS DATOS HISTÓRICOS de fallas.

**IMPORTANTE:** 
- El equipo tiene SOLO {n_fallas} falla(s) registrada(s) desde su puesta en marcha en {equipment.commissioning_date if equipment.commissioning_date else 'fecha desconocida'}.
- Esto NO es suficiente para hacer un análisis estadístico confiable.
- NO inventes datos ni recomendaciones sin base.
- Sé HONESTO sobre la falta de información.
- Enfócate en qué datos se necesitan recolectar para futuro.

=== DATOS DEL EQUIPO ===
Código: {equipment.code if equipment else 'N/A'}
Nombre: {equipment.name if equipment else 'N/A'}
Estado: {equipment.status if equipment else 'N/A'}
Ubicación: {equipment.location or 'No especificada'}
Categoría: {equipment.category or 'No especificada'}
Fecha de puesta en marcha: {equipment.commissioning_date if equipment.commissioning_date else 'No registrada'}
Vida útil estimada: {equipment.estimated_life_hours or 0} horas
Horas totales operadas: {ram.get('period_operating_hours', 0):.0f} horas

=== INDICADORES DE MANTENIMIENTO ===
Número total de fallas: {n_fallas}
Tiempo total de paro acumulado: {ram.get('total_downtime', 0):.1f} horas

=== DATOS DISPONIBLES ===
Razón de datos insuficientes: {razon}

=== LO QUE SABEMOS ===
- El equipo lleva {equipment.commissioning_date and (2026 - equipment.commissioning_date.year) or 'N/A'} años en operación.
- Solo ha tenido {n_fallas} falla(s) registrada(s) en todo ese tiempo.
- Esto podría significar que el equipo es confiable O que no se han registrado correctamente las fallas.

=== TAREAS SOLICITADAS ===
Genera un informe HONESTO que incluya:

1. **DIAGNÓSTICO DE DATOS**
   - Advertir claramente que los datos son insuficientes.
   - Explicar que con {n_fallas} falla(s) NO se pueden calcular indicadores confiables.
   - Recomendar cuántas fallas se necesitan (mínimo 10-15 para estadística básica).

2. **RECOMENDACIONES PARA COLECTAR DATOS**
   - Qué información adicional se debe registrar.
   - Cómo mejorar el registro de fallas.
   - Frecuencia recomendada de monitoreo.

3. **CONCLUSIÓN**
   - El equipo NO puede ser evaluado correctamente con los datos actuales.
   - Priorizar la recolección de datos antes de tomar decisiones.

**IMPORTANTE:** No inventes análisis de confiabilidad, MTBF, disponibilidad ni recomendaciones específicas. Sé claro en que NO HAY DATOS SUFICIENTES.
"""
    else:
        # ============================================================
        # PROMPT COMPLETO PARA DATOS SUFICIENTES
        # ============================================================
        prompt = f"""
Eres un experto en confiabilidad industrial y mantenimiento. Analiza el siguiente equipo a fondo y genera un informe ejecutivo detallado.

=== DATOS DEL EQUIPO ===
Código: {equipment.code if equipment else 'N/A'}
Nombre: {equipment.name if equipment else 'N/A'}
Estado: {equipment.status if equipment else 'N/A'}
Ubicación: {equipment.location or 'No especificada'}
Categoría: {equipment.category or 'No especificada'}
Fecha de puesta en marcha: {equipment.commissioning_date if equipment.commissioning_date else 'No registrada'}
Vida útil estimada: {equipment.estimated_life_hours or 0} horas
Horas totales operadas: {ram.get('period_operating_hours', 0):.0f} horas

=== INDICADORES DE MANTENIMIENTO ===
Número total de fallas: {n_fallas}
Tiempo total de paro acumulado: {ram.get('total_downtime', 0):.1f} horas

=== CONFIABILIDAD ===
MTBF real: {mtbf_real:.1f} horas
MTBF aproximado: {mtbf_approx:.1f} horas
Tasa de fallas (λ): {ram.get('failure_rate', 0):.6f} fallas/hora
Fallas por año: {ram.get('failures_per_year', 0):.2f}

=== MANTENIBILIDAD ===
MTTR promedio: {ram.get('mttr', 0):.1f} horas
MTTR máximo: {ram.get('mttr_max', 0):.1f} horas
MTTR mínimo: {ram.get('mttr_min', 0):.1f} horas
Desviación estándar MTTR: {mttr_std:.2f} horas

=== DISPONIBILIDAD ===
Disponibilidad inherente: {ram.get('inherent_availability', 0):.2f}%
Disponibilidad operacional: {ram.get('operational_availability', 0):.2f}%

=== INDICADORES DE DIAGNÓSTICO ===
Health Score: {ram.get('health_score', 0):.1f}/100 ({ram.get('health_status', 'Sin datos')})
Tendencia de confiabilidad: {tendencia}

=== ANÁLISIS DE FALLAS ===
Tipos de falla más frecuentes (Pareto):
{chr(10).join([f"- {f['tipo']}: {f['count']} fallas ({f['porcentaje']:.1f}%)" for f in failure_type_pareto[:5]]) if failure_type_pareto else "- No hay datos suficientes"}

Causas raíz principales:
{chr(10).join([f"- {c['causa']}: {c['count']} fallas ({c['porcentaje']:.1f}%)" for c in root_cause_pareto[:5]]) if root_cause_pareto else "- No hay datos suficientes"}

=== DATOS FINANCIEROS AGREGADOS ===
{finanzas_text}

=== CONTEXTO OPERATIVO ===
**Mantenimiento preventivo programado:**
{prev_text}

**Técnicos que más han intervenido:**
{tech_text}

**Análisis Reparar vs. Sustituir (CAR/CAS):**
{carcas_text}

**Datos de criticidad y costos base:**
{criticidad_text}

=== TAREAS SOLICITADAS ===
Genera un informe estructurado con las siguientes secciones:

1. **DIAGNÓSTICO GENERAL DE SALUD**
   - Resumen ejecutivo del estado del equipo
   - Puntuación de salud y su interpretación

2. **ANÁLISIS DE CONFIABILIDAD**
   - Interpretación del MTBF
   - Evaluación de la frecuencia de fallas
   - Confiabilidad exponencial y riesgos

3. **ANÁLISIS DE MANTENIBILIDAD**
   - Eficiencia de las reparaciones
   - Detección de fallas atípicas

4. **IMPACTO ECONÓMICO** (basado en datos agregados)
   - Costo total acumulado del equipo
   - Desglose por tipo de costo (órdenes, servicios externos, refacciones)
   - Costo anualizado y proyección a futuro
   - Identificar los mayores generadores de costo

5. **CAUSAS RAÍZ Y RECOMENDACIONES PRIORIZADAS**
   - Principales causas de fallas identificadas
   - 3 acciones concretas: corto plazo (1-3 meses), mediano plazo (3-6 meses), largo plazo (6-12 meses)
   - Estimación de retorno de inversión esperado

6. **CONCLUSIÓN Y SEGUIMIENTO RECOMENDADO**
   - Decisión: ¿Reparar, reemplazar o continuar con mantenimiento actual?
   - Próximos pasos sugeridos
   - Incorporar hallazgos del análisis CAR/CAS

Formato: texto claro, con viñetas y subsecciones. Sé específico y cuantifica cuando sea posible.
"""

    print(f"📏 Longitud del prompt: {len(prompt)} caracteres")

    # 7. Llamar a Ollama
    print(f"🔄 Conectando a Ollama en {OLLAMA_URL}")
    print(f"🤖 Modelo: {OLLAMA_MODEL}")
    print("⏳ Enviando prompt a la IA... (esto puede tomar 15-45 segundos)")

    try:
        response = requests.post(
            OLLAMA_URL,
            json={
                "model": OLLAMA_MODEL,
                "prompt": prompt,
                "stream": False,
                "options": {
                    "temperature": 0.3,
                    "num_predict": 4096
                }
            },
            timeout=180
        )

        if response.status_code != 200:
            return jsonify({'error': f'Ollama respondió con error {response.status_code}'}), 500

        result = response.json()
        analysis = result.get('response', 'No se pudo generar el análisis.')

        print(f"✅ Análisis generado exitosamente")
        print(f"📏 Longitud del análisis: {len(analysis)} caracteres")

    except requests.exceptions.ConnectionError as e:
        print(f"❌ Error de conexión: No se pudo conectar a Ollama")
        return jsonify({'error': 'No se pudo conectar a Ollama. ¿Está ejecutándose?'}), 500
    except requests.exceptions.Timeout as e:
        print(f"❌ Timeout: El análisis tomó demasiado tiempo")
        return jsonify({'error': 'El análisis tomó demasiado tiempo.'}), 500
    except Exception as e:
        print(f"❌ Error inesperado: {str(e)}")
        import traceback
        traceback.print_exc()
        return jsonify({'error': f'Error inesperado: {str(e)}'}), 500

    print("=" * 80)
    print("🤖 ANÁLISIS CON IA - FINALIZADO")
    print("=" * 80)

    return jsonify({
        'analysis': analysis,
        'model': OLLAMA_MODEL,
        'equipment_code': equipment.code if equipment else 'N/A',
        'equipment_name': equipment.name if equipment else 'N/A'
    })