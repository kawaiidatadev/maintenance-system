from app.services.ram_ai_context import get_full_equipment_context
from app.utils.currency_utils import format_amount, format_amount_advanced, get_user_currency
from flask_login import current_user
from app.models.currency import Currency
from app.models.equipment import Equipment


def generate_smart_summary(equipment_id):
    """
    Genera un resumen ejecutivo en lenguaje natural basado en reglas,
    con los montos formateados según la moneda del usuario.
    """
    context = get_full_equipment_context(equipment_id)
    if not context:
        return "No hay suficiente información para generar un análisis."

    # Obtener la moneda del usuario (o base si no está autenticado)
    user_currency = None
    if current_user and current_user.is_authenticated:
        pref = getattr(current_user, 'currency_preference', None)
        if pref and hasattr(pref, 'currency') and pref.currency:
            user_currency = pref.currency
    if not user_currency:
        user_currency = get_user_currency()

    # Obtener el equipo para su moneda
    equipment = Equipment.query.get(equipment_id)
    equipment_currency = equipment.currency_code if equipment else 'MXN'

    lines = []

    # ============================================
    # 1. Refacciones más usadas (desde finanzas)
    # ============================================
    finanzas = context.get('finanzas', {})
    inventory = finanzas.get('inventory', {})
    top_items = inventory.get('top_items', []) if inventory else []

    if top_items and len(top_items) > 0:
        top = top_items[0]
        # Usar la moneda de la refacción si está disponible, o la del equipo
        item_currency = top.get('currency_code', equipment_currency)
        costo_formateado = format_amount_advanced(
            top['total_cost'],
            currency_code=item_currency,
            conversion_mode='current',
            target_currency=user_currency
        )
        lines.append(
            f"🔄 La refacción más utilizada es **{top['name']}** con {top['total_used']} unidades, acumulando un costo de {costo_formateado}.")
    else:
        lines.append("📦 No se registran consumos de refacciones para este equipo.")

    # ============================================
    # 2. Análisis CAR/CAS
    # ============================================
    carcas = context.get('carcas')
    if carcas:
        # Formatear costos con la moneda del equipo
        reparacion = format_amount_advanced(
            carcas['costo_reparacion'],
            currency_code=equipment_currency,
            conversion_mode='current',
            target_currency=user_currency
        )
        sustitucion = format_amount_advanced(
            carcas['costo_sustitucion'],
            currency_code=equipment_currency,
            conversion_mode='current',
            target_currency=user_currency
        )
        lines.append(
            f"🛠️ **Análisis de decisión:** {carcas['decision_sugerida']} (reparar: {reparacion}, sustituir: {sustitucion}).")
    else:
        lines.append("⚙️ No se dispone de datos económicos para análisis CAR/CAS.")

    # ============================================
    # 3. Técnico destacado
    # ============================================
    tecnicos = context.get('tecnicos', [])
    if tecnicos and len(tecnicos) > 0:
        lines.append(
            f"👨‍🔧 **Técnico destacado:** {tecnicos[0]['nombre']} ha completado {tecnicos[0]['ordenes_completadas']} órdenes en este equipo.")
    else:
        lines.append("👥 No hay técnicos registrados para este equipo.")

    # ============================================
    # 4. Próximo mantenimiento preventivo
    # ============================================
    preventivos = context.get('preventivo', [])
    if preventivos and len(preventivos) > 0:
        lines.append(
            f"📅 **Próximo preventivo:** {preventivos[0]['grupo']} programado para {preventivos[0]['proxima_fecha']} (frecuencia: {preventivos[0]['frecuencia']}).")
    else:
        lines.append("📌 No hay mantenimiento preventivo programado para este equipo.")

    # ============================================
    # 5. Costo de parada
    # ============================================
    costos_base = context.get('costos_base', {})
    costo_hora = costos_base.get('costo_hora_parada', 0) if costos_base else 0

    if costo_hora and costo_hora > 0:
        costo_formateado = format_amount_advanced(
            costo_hora,
            currency_code=equipment_currency,
            conversion_mode='current',
            target_currency=user_currency
        )
        lines.append(f"💰 **Costo de parada por hora:** {costo_formateado}.")
    else:
        lines.append("💰 **Costo de parada por hora:** No definido.")

    # ============================================
    # 6. Últimos movimientos (SI EXISTEN EN CONTEXT)
    # ============================================
    ultimos_movs = context.get('ultimos_movimientos', [])
    if ultimos_movs and len(ultimos_movs) > 0:
        latest = ultimos_movs[0]
        lines.append(
            f"📦 **Último movimiento de inventario:** {latest.get('refaccion', 'N/A')} (cantidad {latest.get('cantidad', 0)}) el {latest.get('fecha', 'N/A')} por {latest.get('usuario', 'N/A')}.")

    # ============================================
    # 7. Resumen financiero general (agregado)
    # ============================================
    if finanzas:
        grand_total = finanzas.get('grand_total', 0)
        annualized_cost = finanzas.get('annualized_cost', 0)
        cost_per_failure = finanzas.get('cost_per_failure', 0)
        cost_dist = finanzas.get('cost_distribution', {})

        if grand_total > 0:
            total_formateado = format_amount_advanced(
                grand_total,
                currency_code=equipment_currency,
                conversion_mode='current',
                target_currency=user_currency
            )
            lines.append(f"💵 **Costo total acumulado:** {total_formateado}.")

        if annualized_cost > 0:
            anual_formateado = format_amount_advanced(
                annualized_cost,
                currency_code=equipment_currency,
                conversion_mode='current',
                target_currency=user_currency
            )
            lines.append(f"📊 **Costo anualizado estimado:** {anual_formateado}/año.")

        if cost_dist:
            dist_text = ", ".join([f"{k.replace('_', ' ').title()}: {v}%" for k, v in cost_dist.items() if v > 0])
            if dist_text:
                lines.append(f"📈 **Distribución de costos:** {dist_text}.")

    # ============================================
    # 8. Health Score (si está disponible)
    # ============================================
    ram_data = context.get('ram', {})
    if ram_data:
        health_score = ram_data.get('health_score', 0)
        health_status = ram_data.get('health_status', 'Sin datos')
        if health_score > 0:
            lines.append(f"❤️ **Health Score:** {health_score:.1f}/100 ({health_status}).")

    # ============================================
    # 9. Si no hay líneas, agregar mensaje por defecto
    # ============================================
    if not lines:
        lines.append("📋 No hay datos suficientes para generar un resumen ejecutivo.")

    return "\n".join(lines)