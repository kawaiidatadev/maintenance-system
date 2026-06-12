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
OLLAMA_URL = "http://localhost:11434/api/generate"
OLLAMA_MODEL = "llama3.2:3b"  # el modelo que descargaste

# Importar funciones de contexto ampliado para IA
from app.services.ram_ai_context import (
    get_inventory_summary,
    get_preventive_summary,
    get_carcas_analysis,
    get_technician_summary,
    get_criticality_and_costs,
    get_last_movements_summary
)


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
            'last_failure_date': ram_current.get('last_failure_date').isoformat() if ram_current.get('last_failure_date') else None,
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

    return jsonify(result)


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
        return jsonify({'error': f'No hay datos suficientes para el período seleccionado ({period})'}), 404

    # Pareto de tipos de falla con acumulado
    pareto_failure_types = ram.get('failure_type_pareto', [])
    if pareto_failure_types:
        cumulative = 0
        for item in pareto_failure_types:
            porcentaje = item.get('porcentaje', 0)
            cumulative += porcentaje
            item['porcentaje_acumulado'] = round(cumulative, 1)

    # Pareto de causas raíz con acumulado
    pareto_root_causes = ram.get('root_cause_pareto', [])
    if pareto_root_causes:
        cumulative = 0
        for item in pareto_root_causes:
            porcentaje = item.get('porcentaje', 0)
            cumulative += porcentaje
            item['porcentaje_acumulado'] = round(cumulative, 1)

    # Histórico de fallas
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
        return jsonify({'error': 'No hay datos de fallas'}), 404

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

    total_operating_hours = equipment.calculate_operating_hours(reference_date=now) - equipment.calculate_operating_hours(reference_date=start_date)
    current_failure_rate = round((len(orders) / total_operating_hours) * 8760, 2) if total_operating_hours > 0 else 0

    return jsonify({
        'periods': periods,
        'failure_rates': failure_rates,
        'current_failure_rate': current_failure_rate,
        'total_operating_hours': round(total_operating_hours, 0)
    })


# ============================================
# ANÁLISIS CON IA - CONTEXTO COMPLETO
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
    """
    Genera un análisis completo del equipo usando IA (Ollama).
    Recopila todos los datos RAM, inventario, preventivo, técnicos, etc.
    """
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

    # 3. Obtener contexto ampliado
    print("📡 Obteniendo contexto ampliado (inventario, preventivo, técnicos, etc.)...")
    inventory = get_inventory_summary(equipment_id)
    preventive = get_preventive_summary(equipment_id)
    carcas = get_carcas_analysis(equipment)
    technicians = get_technician_summary(equipment_id)
    criticality_costs = get_criticality_and_costs(equipment)
    last_movements = get_last_movements_summary(equipment_id)

    print(f"   - Inventario: {len(inventory)} refacciones encontradas")
    print(f"   - Preventivo: {len(preventive)} grupos encontrados")
    print(f"   - Técnicos: {len(technicians)} técnicos identificados")
    print(f"   - Movimientos: {len(last_movements)} registros recientes")

    # 4. Construir textos resumidos
    inv_text = "\n".join([f"- {i['nombre']} ({i['codigo']}): {i['total_usado']} unidades - Costo total: ${i['costo_total']:,.2f}" for i in inventory]) if inventory else "No hay registros de refacciones asociadas."
    prev_text = "\n".join([f"- Grupo '{p['grupo']}' (cada {p['frecuencia']}) - Próxima: {p['proxima_fecha']} - Actividades: {', '.join([a['nombre'] for a in p['actividades']])}" for p in preventive]) if preventive else "No hay mantenimiento preventivo registrado."
    tech_text = "\n".join([f"- {t['nombre']}: {t['ordenes_completadas']} órdenes completadas" for t in technicians]) if technicians else "Sin técnicos asignados históricamente."
    mov_text = "\n".join([f"- {m['fecha']}: {m['cantidad']} x {m['refaccion']} (por {m['usuario']})" for m in last_movements]) if last_movements else "No hay movimientos recientes."

    carcas_text = f"""
- Costo estimado de reparación: ${carcas['costo_reparacion']:,.2f}
- Costo estimado de sustitución: ${carcas['costo_sustitucion']:,.2f}
- Vida útil remanente: {carcas['vida_util_remanente']:.0f} horas
- Decisión sugerida: {carcas['decision_sugerida']}
    """

    criticidad_text = f"""
- Nivel de criticidad: {criticality_costs['criticidad']}
- Costo del equipo: ${criticality_costs['costo_equipo']:,.2f}
- Costo hora de parada: ${criticality_costs['costo_hora_parada']:,.2f}
- Disponibilidad requerida: {criticality_costs['disponibilidad_requerida']}
- Modelo de mantenimiento: {criticality_costs['modelo_mantenimiento']}
    """

    # 5. Construir prompt completo
    print("📝 Construyendo prompt para IA...")
    prompt = f"""
Eres un experto en confiabilidad industrial y mantenimiento. Analiza el siguiente equipo a fondo y genera un informe ejecutivo detallado.

=== DATOS DEL EQUIPO ===
Código: {equipment.code if equipment else 'N/A'}
Nombre: {equipment.name if equipment else 'N/A'}
Ubicación: {equipment.location or 'No especificada'}
Categoría: {equipment.category or 'No especificada'}
Fecha de puesta en marcha: {equipment.commissioning_date if equipment.commissioning_date else 'No registrada'}
Vida útil estimada: {equipment.estimated_life_hours or 0} horas
Horas totales operadas: {ram['period_operating_hours']:.0f} horas

=== INDICADORES DE MANTENIMIENTO ===
Número total de fallas: {ram['n']}
Tiempo total de paro acumulado: {ram['total_downtime']:.1f} horas

=== CONFIABILIDAD ===
MTBF real: {ram['mtbf_real']:.1f} horas
MTBF aproximado: {ram['mtbf_approx']:.1f} horas
Tasa de fallas (λ): {ram['failure_rate']:.6f} fallas/hora
Fallas por año: {ram['failures_per_year']:.2f}

=== MANTENIBILIDAD ===
MTTR promedio: {ram['mttr']:.1f} horas
MTTR máximo: {ram['mttr_max']:.1f} horas
MTTR mínimo: {ram['mttr_min']:.1f} horas
Desviación estándar MTTR: {ram['mttr_std']:.2f} horas
Outliers en MTTR: {ram['outlier_count']}

=== DISPONIBILIDAD ===
Disponibilidad inherente: {ram['inherent_availability']:.2f}%
Disponibilidad operacional: {ram['operational_availability']:.2f}%

=== COSTOS ===
Costo hora de parada: ${ram['downtime_cost_per_hour']:,.2f} MXN
Costo total de paro: ${ram['total_downtime_cost']:,.2f} MXN
Costo promedio por falla: ${ram['avg_failure_cost']:,.2f} MXN
Costo anual esperado: ${ram['expected_annual_failure_cost']:,.2f} MXN

=== INDICADORES DE DIAGNÓSTICO ===
Health Score: {ram['health_score']:.1f}/100 ({ram['health_status']})
Tendencia de confiabilidad: {ram.get('tendencia', 'Sin datos')}
Tiempo hasta primera falla (TTF): {ram['ttf']:.0f} horas

=== ANÁLISIS DE FALLAS ===
Tipos de falla más frecuentes (Pareto):
{chr(10).join([f"- {f['tipo']}: {f['count']} fallas ({f['porcentaje']:.1f}%)" for f in ram['failure_type_pareto'][:5]])}

Causas raíz principales:
{chr(10).join([f"- {c['causa']}: {c['count']} fallas ({c['porcentaje']:.1f}%)" for c in ram['root_cause_pareto'][:5]])}

Top 3 fallas más largas (en horas de paro):
{chr(10).join([f"- OT #{f['number']}: {f['downtime']:.1f} horas" for f in ram['top_failures'][:3]])}

=== CONFIABILIDAD EXPONENCIAL ===
Probabilidad de operar sin fallar:
- R(100h): {ram['reliability'].get('R_100', 0):.2f}%
- R(500h): {ram['reliability'].get('R_500', 0):.2f}%
- R(1000h): {ram['reliability'].get('R_1000', 0):.2f}%

=== CONTEXTO OPERATIVO Y ECONÓMICO DEL EQUIPO ===

**Refacciones más utilizadas (top 5):**
{inv_text}

**Mantenimiento preventivo programado:**
{prev_text}

**Técnicos que más han intervenido:**
{tech_text}

**Últimos movimientos de inventario relacionados:**
{mov_text}

**Análisis Reparar vs. Sustituir (CAR/CAS):**
{carcas_text}

**Datos de criticidad y costos:**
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
   - Detección de fallas atípicas que distorsionan el MTTR

4. **IMPACTO ECONÓMICO**
   - Costo actual de las fallas
   - Proyección de costos futuros
   - Análisis de refacciones más costosas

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

    # 6. Llamar a Ollama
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
                    "num_predict": 4096  # Aumentado para respuestas más largas
                }
            },
            timeout=180  # Aumentado a 3 minutos para contexto más grande
        )

        print(f"📡 Respuesta de Ollama - Status code: {response.status_code}")

        if response.status_code != 200:
            print(f"❌ Error: Ollama respondió con código {response.status_code}")
            print(f"   Respuesta: {response.text[:200]}")
            return jsonify({'error': f'Ollama respondió con error {response.status_code}'}), 500

        result = response.json()
        analysis = result.get('response', 'No se pudo generar el análisis.')
        print(f"✅ Análisis generado exitosamente")
        print(f"📏 Longitud del análisis: {len(analysis)} caracteres")
        print(f"📝 Primeros 5000 caracteres del análisis:\n{analysis[:5000]}...")

    except requests.exceptions.ConnectionError as e:
        print(f"❌ Error de conexión: No se pudo conectar a Ollama")
        print(f"   Detalle: {str(e)}")
        print("   Solución: Ejecuta 'ollama serve' en otra terminal")
        return jsonify({'error': 'No se pudo conectar a Ollama. ¿Está ejecutándose? Verifica con "ollama serve"'}), 500

    except requests.exceptions.Timeout as e:
        print(f"❌ Timeout: El análisis tomó demasiado tiempo")
        print(f"   Detalle: {str(e)}")
        return jsonify({'error': 'El análisis tomó demasiado tiempo. Intenta con un modelo más pequeño o reduce los datos.'}), 500

    except Exception as e:
        print(f"❌ Error inesperado: {str(e)}")
        import traceback
        print(f"   Traceback: {traceback.format_exc()}")
        return jsonify({'error': f'Error inesperado: {str(e)}'}), 500

    print("=" * 80)
    print("🤖 ANÁLISIS CON IA - FINALIZADO EXITOSAMENTE")
    print("=" * 80 + "\n")

    return jsonify({
        'analysis': analysis,
        'model': OLLAMA_MODEL,
        'equipment_code': equipment.code if equipment else 'N/A',
        'equipment_name': equipment.name if equipment else 'N/A'
    })





