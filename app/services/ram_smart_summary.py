from app.services.ram_ai_context import get_full_equipment_context

def generate_smart_summary(equipment_id):
    """
    Genera un resumen ejecutivo en lenguaje natural basado en reglas.
    """
    context = get_full_equipment_context(equipment_id)
    if not context:
        return "No hay suficiente información para generar un análisis."

    lines = []

    # 1. Refacciones más usadas
    inv = context.get('inventario', [])
    if inv:
        top = inv[0]
        lines.append(f"🔄 La refacción más utilizada es **{top['nombre']}** con {top['total_usado']} unidades, acumulando un costo de ${top['costo_total']:,.2f} MXN.")
    else:
        lines.append("📦 No se registran consumos de refacciones para este equipo.")

    # 2. Análisis CAR/CAS
    carcas = context.get('carcas')
    if carcas:
        lines.append(f"🛠️ **Análisis de decisión:** {carcas['decision_sugerida']} (reparar: ${carcas['costo_reparacion']:,.0f} MXN, sustituir: ${carcas['costo_sustitucion']:,.0f} MXN).")
    else:
        lines.append("⚙️ No se dispone de datos económicos para análisis CAR/CAS.")

    # 3. Técnico destacado
    tecnicos = context.get('tecnicos', [])
    if tecnicos:
        lines.append(f"👨‍🔧 **Técnico destacado:** {tecnicos[0]['nombre']} ha completado {tecnicos[0]['ordenes_completadas']} órdenes en este equipo.")
    else:
        lines.append("👥 No hay técnicos registrados para este equipo.")

    # 4. Próximo mantenimiento preventivo
    preventivos = context.get('preventivo', [])
    if preventivos:
        lines.append(f"📅 **Próximo preventivo:** {preventivos[0]['grupo']} programado para {preventivos[0]['proxima_fecha']} (frecuencia: {preventivos[0]['frecuencia']}).")
    else:
        lines.append("📌 No hay mantenimiento preventivo programado para este equipo.")

    # 5. Costo de parada
    costos = context.get('costos', {})
    lines.append(f"💰 **Costo de parada por hora:** ${costos.get('costo_hora_parada', 0):,.2f} MXN.")

    # 6. Últimos movimientos (si hay, solo mencionar el más reciente)
    movs = context.get('ultimos_movimientos', [])
    if movs:
        latest = movs[0]
        lines.append(f"📦 **Último movimiento de inventario:** {latest['refaccion']} (cantidad {latest['cantidad']}) el {latest['fecha']} por {latest['usuario']}.")

    return "\n".join(lines)