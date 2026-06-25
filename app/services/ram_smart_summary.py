from app.services.ram_ai_context import get_full_equipment_context
from app.utils.currency_utils import format_amount, format_amount_advanced, get_user_currency
from flask_login import current_user
from app.models.currency import Currency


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
        if pref and pref.currency:
            user_currency = pref.currency
    if not user_currency:
        user_currency = get_user_currency()

    lines = []

    # 1. Refacciones más usadas
    inv = context.get('inventario', [])
    if inv:
        top = inv[0]
        # Obtener la moneda de la refacción (si está disponible) o usar la del usuario
        # Nota: idealmente la refacción debería tener currency_code
        costo_formateado = format_amount_advanced(
            top['costo_total'],
            currency_code='MXN',  # Asumimos MXN como fallback, idealmente usar el currency_code de la refacción
            conversion_mode='current',
            target_currency=user_currency
        )
        lines.append(f"🔄 La refacción más utilizada es **{top['nombre']}** con {top['total_usado']} unidades, acumulando un costo de {costo_formateado}.")
    else:
        lines.append("📦 No se registran consumos de refacciones para este equipo.")

    # 2. Análisis CAR/CAS
    carcas = context.get('carcas')
    if carcas:
        # Formatear costos con la moneda del usuario
        reparacion = format_amount_advanced(
            carcas['costo_reparacion'],
            currency_code='MXN',  # Fallback a MXN
            conversion_mode='current',
            target_currency=user_currency
        )
        sustitucion = format_amount_advanced(
            carcas['costo_sustitucion'],
            currency_code='MXN',
            conversion_mode='current',
            target_currency=user_currency
        )
        lines.append(f"🛠️ **Análisis de decisión:** {carcas['decision_sugerida']} (reparar: {reparacion}, sustituir: {sustitucion}).")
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
    costo_hora = costos.get('costo_hora_parada', 0)
    if costo_hora:
        # Formatear con moneda del usuario
        from app.models.equipment import Equipment
        equipment = Equipment.query.get(equipment_id)
        costo_formateado = format_amount_advanced(
            costo_hora,
            currency_code=equipment.currency_code if equipment else 'MXN',
            conversion_mode='current',
            target_currency=user_currency
        )
        lines.append(f"💰 **Costo de parada por hora:** {costo_formateado}.")
    else:
        lines.append("💰 **Costo de parada por hora:** No definido.")

    # 6. Últimos movimientos (si hay, solo mencionar el más reciente)
    movs = context.get('ultimos_movimientos', [])
    if movs:
        latest = movs[0]
        lines.append(f"📦 **Último movimiento de inventario:** {latest['refaccion']} (cantidad {latest['cantidad']}) el {latest['fecha']} por {latest['usuario']}.")

    return "\n".join(lines)