# app/blueprints/line_stops/alert_evaluator.py

from app import db
from app.models.areas import Area
from app.models.equipment import Equipment
from app.utils import format_date, format_datetime
from datetime import datetime, timedelta
import logging

# Importación correcta - el modelo está en el mismo blueprint
from app.blueprints.line_stops.models import LineStop, LineStopStatus
from app.blueprints.line_stops.services import send_bulk_email
from app.blueprints.line_stops.membership import ls_role, member_ids  # roles propios del módulo

logger = logging.getLogger(__name__)


def evaluate_custom_alerts():
    """
    Función llamada por el scheduler para evaluar todas las alertas activas.
    Ahora respeta la frecuencia de revisión configurada por el usuario.
    Soporta dos tipos de condición:
    - 'count': basada en cantidad de paros resueltos
    - 'time': basada en tiempo acumulado de paros (total_duration_seconds)
    """
    from app.blueprints.line_stops.models import CustomAlert, CustomAlertRecipient

    print("=" * 80)
    print("🔍 [DEBUG] evaluate_custom_alerts() - INICIO")
    print(f"   Hora actual: {datetime.utcnow()}")
    print("=" * 80)

    alerts = CustomAlert.query.filter_by(is_active=True).all()

    if not alerts:
        print("⚠️ No hay alertas personalizadas activas para evaluar")
        return

    print(f"📋 Alertas activas encontradas: {len(alerts)}")

    for alert in alerts:
        print("-" * 60)
        print(f"🔍 Procesando alerta: ID={alert.id}, Nombre='{alert.name}'")
        print(f"   Is Active: {alert.is_active}")
        print(f"   Condition Type: {alert.condition_type}")
        print(f"   Scope Type: {alert.scope_type}")
        print(f"   Scope ID: {alert.scope_id}")
        print(f"   Review Frequency: {alert.review_frequency_value} {alert.review_frequency_unit}")
        print(f"   Last Evaluated (BD): {alert.last_evaluated_at}")
        print(f"   Last Notification (BD): {alert.last_notification_at}")

        try:
            # ==========================================
            # 0. VERIFICAR FRECUENCIA DE REVISIÓN
            # ==========================================
            interval_seconds = alert.get_review_interval_seconds()
            print(f"   ⏱️ Intervalo de revisión: {interval_seconds} segundos")

            time_since_eval = 0
            if alert.last_evaluated_at:
                time_since_eval = (datetime.utcnow() - alert.last_evaluated_at).total_seconds()
                print(f"   ⏱️ Tiempo desde última evaluación (calculado): {time_since_eval:.0f} segundos")
                if time_since_eval < interval_seconds:
                    print(
                        f"   ⏳ Aún no es momento de evaluar (faltan {interval_seconds - time_since_eval:.0f} segundos)")
                    continue
                else:
                    print(f"   ✅ Ya pasó el intervalo, evaluando...")
            else:
                print(f"   🆕 Primera evaluación - ejecutando...")

            # 🔥 Marcar como pendiente antes de evaluar
            alert.last_check_status = 'pending'
            alert.last_check_message = 'Verificando condición...'
            db.session.commit()

            # ==========================================
            # 1. DETERMINAR PERÍODO Y EVALUAR SEGÚN TIPO
            # ==========================================
            end_date = datetime.utcnow()
            metric_value = 0
            metric_label = ''
            start_date = None

            if alert.condition_type == 'count':
                # ---------- CONDICIÓN POR CANTIDAD ----------
                start_date = get_period_start(alert, end_date)
                print(f"   📅 Período (cantidad): {format_date(start_date)} al {format_date(end_date)}")

                count, total_time = count_or_sum_line_stops(alert, start_date, end_date)
                print(f"   📊 Paros RESUELTOS contados: {count}")
                print(f"   ⏱️ Tiempo total acumulado: {total_time:.2f} horas")

                metric_value = count
                metric_label = f"{count} paros"
                condition_met = evaluate_condition(count, alert.threshold, alert.comparison)

                print(f"   🎯 Condición (cantidad): {count} {alert.comparison} {alert.threshold} → {condition_met}")

            else:  # 'time'
                # ---------- CONDICIÓN POR TIEMPO ----------
                # Obtener el período específico para tiempo
                time_start = get_period_start_from_config(
                    alert.time_period_type,
                    alert.time_period_days,
                    end_date
                )
                time_end = end_date
                start_date = time_start
                print(f"   📅 Período (tiempo): {format_date(time_start)} al {format_date(time_end)}")

                count, total_time = count_or_sum_line_stops(alert, time_start, time_end)
                print(f"   📊 Paros RESUELTOS contados: {count}")
                print(f"   ⏱️ Tiempo total acumulado: {total_time:.2f} horas")

                metric_value = total_time
                metric_label = f"{total_time:.2f} horas"
                condition_met = evaluate_condition(
                    total_time,
                    alert.time_threshold or 0,
                    alert.time_comparison or '>='
                )

                print(
                    f"   🎯 Condición (tiempo): {total_time:.2f}h {alert.time_comparison} {alert.time_threshold}h → {condition_met}")

            if condition_met:
                print(f"   ✅ CONDICIÓN CUMPLIDA!")

                # 4. Verificar si ya se notificó en este período (evitar spam)
                if alert.last_notification_at and alert.last_notification_at >= start_date:
                    msg = f"Ya notificado en este período (último envío: {format_datetime(alert.last_notification_at)})"
                    print(f"   ⏳ {msg} - evitando spam")
                    alert.last_check_status = 'success'
                    alert.last_check_message = msg
                    alert.last_evaluated_at = datetime.utcnow()
                    db.session.commit()
                    print(f"   ✅ last_evaluated_at actualizado a {alert.last_evaluated_at}")
                    continue

                # ==========================================
                # 🔥 5. OBTENER DESTINATARIOS SEGÚN EL ÁMBITO (CORREGIDO)
                # ==========================================
                users_to_notify = []

                if alert.scope_type == 'area' and alert.scope_id:
                    # 🔥 Obtener usuarios del área específica (supervisores y gerentes)
                    from app.blueprints.line_stops.services import get_supervisors_by_area, \
                        get_managers_by_area_hierarchy

                    # Supervisores del área directa
                    supervisors = get_supervisors_by_area(alert.scope_id)
                    print(f"   👤 Supervisores del área: {[u.username for u in supervisors]}")

                    # Gerentes de la jerarquía ascendente
                    managers = get_managers_by_area_hierarchy(alert.scope_id)
                    print(f"   👤 Gerentes (jerarquía): {[u.username for u in managers]}")

                    # Combinar y eliminar duplicados
                    all_users = set(supervisors) | set(managers)
                    users_to_notify = [u for u in all_users if u.is_active]
                    print(f"   📧 Usuarios únicos del área: {[u.username for u in users_to_notify]}")

                else:
                    # Global: obtener todos los usuarios con roles específicos (supervisores y managers)
                    # O usar los destinatarios guardados en CustomAlertRecipient (fallback)
                    from app.models.user import User

                    # Primero intentar con los destinatarios guardados
                    recipients = CustomAlertRecipient.query.filter_by(alert_id=alert.id).all()
                    if recipients:
                        users_to_notify = [r.user for r in recipients if r.user and r.user.is_active]
                        print(f"   📧 Destinatarios de CustomAlertRecipient: {[u.username for u in users_to_notify]}")
                    else:
                        # Fallback: todos los supervisores y managers activos
                        users_to_notify = User.query.filter(
                            User.is_active == True,
                            User.id.in_(member_ids(['supervisor', 'manager', 'admin']) or [0])
                        ).all()
                        print(f"   📧 Todos los supervisores/manager/Admin: {[u.username for u in users_to_notify]}")

                if not users_to_notify:
                    msg = "No hay destinatarios activos para esta alerta"
                    print(f"   ⚠️ {msg} - saltando")
                    alert.last_check_status = 'failure'
                    alert.last_check_message = msg
                    alert.last_evaluated_at = datetime.utcnow()
                    db.session.commit()
                    print(f"   ✅ last_evaluated_at actualizado a {alert.last_evaluated_at}")
                    continue

                # 6. Enviar correo usando send_bulk_email
                condition_type_label = "paros resueltos" if alert.condition_type == 'count' else "horas de paro"
                subject = f"⚠️ Alerta: {alert.name} - {metric_value:.2f} {condition_type_label} en el período"

                # Calcular la próxima revisión
                next_review = datetime.utcnow() + timedelta(seconds=interval_seconds)

                # Obtener descripción del ámbito
                scope_description = get_scope_description(alert)

                context = {
                    'alert_id': alert.id,
                    'alert_name': alert.name,
                    'description': alert.description or 'Sin descripción',
                    'metric_value': metric_value,
                    'metric_label': metric_label,
                    'count': metric_value if alert.condition_type == 'count' else count,
                    'total_time': metric_value if alert.condition_type == 'time' else None,
                    'threshold': alert.threshold if alert.condition_type == 'count' else alert.time_threshold,
                    'comparison': alert.comparison if alert.condition_type == 'count' else alert.time_comparison,
                    'condition_type': alert.condition_type,
                    'period_start': format_date(start_date),
                    'period_end': format_date(end_date),
                    'period_type': get_period_description(
                        alert) if alert.condition_type == 'count' else get_time_period_description(alert),
                    'scope': scope_description,
                    'review_frequency': alert.get_review_interval_description(),
                    'last_evaluated': format_datetime(alert.last_evaluated_at) if alert.last_evaluated_at else 'Nunca',
                    'next_review': format_datetime(next_review),
                    'current_user': None,
                }

                template = 'email/custom_alert.html'

                print(f"\n   📧 ENVIANDO CORREO a {len(users_to_notify)} destinatarios...")
                print(f"      Asunto: {subject}")
                print(f"      Template: {template}")
                print(f"      Contexto: {context}")

                # 🔥 Llamar a send_bulk_email y capturar el resultado
                send_result = send_bulk_email(
                    users=users_to_notify,
                    subject=subject,
                    template=template,
                    context=context,
                    event_type='custom_alert',
                    force_send_all=True
                )

                # 7. Actualizar estado de la verificación
                if send_result:
                    alert.last_check_status = 'success'
                    alert.last_check_message = f"Correo enviado a {len(users_to_notify)} destinatarios"
                    print(f"   ✅ Estado actualizado: SUCCESS")
                else:
                    alert.last_check_status = 'failure'
                    alert.last_check_message = "Fallo al enviar correo (revisar logs)"
                    print(f"   ❌ Estado actualizado: FAILURE")

                # 8. Actualizar última notificación y evaluación (siempre se actualiza)
                alert.last_notification_at = datetime.utcnow()
                alert.last_evaluated_at = datetime.utcnow()
                db.session.commit()
                print(f"   ✅ Alerta actualizada: last_notification_at={alert.last_notification_at}")
                print(f"   ✅ last_evaluated_at actualizado a {alert.last_evaluated_at}")

            else:
                # No se cumplió la condición
                comparison = alert.comparison if alert.condition_type == 'count' else alert.time_comparison
                threshold = alert.threshold if alert.condition_type == 'count' else alert.time_threshold
                msg = f"Condición no cumplida: {metric_value:.2f} {comparison} {threshold}"
                print(f"   ❌ {msg}")
                alert.last_check_status = 'success'  # No es un error, solo no se cumple
                alert.last_check_message = msg
                alert.last_evaluated_at = datetime.utcnow()
                db.session.commit()
                print(f"   ✅ last_evaluated_at actualizado a {alert.last_evaluated_at}")

        except Exception as e:
            print(f"   ❌ ERROR en alerta {alert.id}: {str(e)}")
            import traceback
            traceback.print_exc()
            alert.last_check_status = 'failure'
            alert.last_check_message = f"Error: {str(e)[:100]}"
            db.session.rollback()

    print("=" * 80)
    print("🔍 [DEBUG] evaluate_custom_alerts() - FIN")
    print("=" * 80)


# ==========================================
# FUNCIONES AUXILIARES
# ==========================================

def get_period_start(alert, end_date):
    """Calcula la fecha de inicio del período según la configuración de la alerta."""
    if alert.period_type == 'daily':
        return end_date.replace(hour=0, minute=0, second=0, microsecond=0)
    elif alert.period_type == 'weekly':
        return end_date - timedelta(days=end_date.weekday())
    elif alert.period_type == 'monthly':
        return end_date.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    elif alert.period_type == 'custom' and alert.period_days:
        return end_date - timedelta(days=alert.period_days)
    else:
        return end_date - timedelta(days=30)


def get_period_start_from_config(period_type, period_days, end_date):
    """
    Calcula la fecha de inicio según la configuración de período.
    Útil para la condición de tiempo que tiene su propio período.
    """
    if period_type == 'daily':
        return end_date.replace(hour=0, minute=0, second=0, microsecond=0)
    elif period_type == 'weekly':
        return end_date - timedelta(days=end_date.weekday())
    elif period_type == 'monthly':
        return end_date.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    elif period_type == 'custom' and period_days:
        return end_date - timedelta(days=period_days)
    else:
        return end_date - timedelta(days=30)


def count_or_sum_line_stops(alert, start_date, end_date):
    """
    Retorna (cantidad, suma_tiempo) de paros RESUELTOS en el período.
    El tiempo se calcula a partir de total_duration_seconds (convertido a horas).
    """
    query = LineStop.query.filter(
        LineStop.started_at >= start_date,
        LineStop.started_at <= end_date,
        LineStop.status == LineStopStatus.RESOLVED
    )

    # 🔥 Aplicar ámbito (filtro por área)
    if alert.scope_type == 'area' and alert.scope_id:
        area_ids = get_all_descendant_ids(alert.scope_id)
        query = query.filter(LineStop.area_id.in_(area_ids))
        print(f"      🎯 Filtrando por áreas: {area_ids}")
    elif alert.scope_type == 'line' and alert.scope_id:
        query = query.filter(LineStop.area_id == alert.scope_id)

    # Obtener resultados
    stops = query.all()
    count = len(stops)
    # 🔥 USAR total_duration_seconds (en segundos) y convertir a horas
    total_seconds = sum(s.total_duration_seconds or 0 for s in stops)
    total_hours = total_seconds / 3600.0

    # Mostrar algunos paros para depuración
    print(f"      Paros encontrados en el período:")
    for s in stops[:5]:
        duration_hours = (s.total_duration_seconds or 0) / 3600.0
        print(
            f"         - ID={s.id}, Área={s.area}, Status={s.status}, Started={s.started_at}, Duración={duration_hours:.2f}h")
    if len(stops) > 5:
        print(f"         ... y {len(stops) - 5} más")

    return count, total_hours


def evaluate_condition(value, threshold, comparison):
    """Evalúa si se cumple la condición del umbral."""
    if comparison == '>=':
        return value >= threshold
    elif comparison == '>':
        return value > threshold
    elif comparison == '=':
        return value == threshold
    elif comparison == '<=':
        return value <= threshold
    return False


def get_scope_description(alert):
    """Obtiene una descripción legible del ámbito de la alerta."""
    if alert.scope_type == 'global':
        return '🌐 Todas las áreas y líneas'
    elif alert.scope_type == 'area':
        area = Area.query.get(alert.scope_id)
        return f'🏭 Área: {area.name if area else "Desconocida"}'
    elif alert.scope_type == 'line':
        eq = Equipment.query.get(alert.scope_id)
        return f'🔧 Línea/Equipo: {eq.name if eq else "Desconocida"}'
    return ''


def get_period_description(alert):
    """Obtiene una descripción legible del período para la condición por cantidad."""
    if alert.period_type == 'daily':
        return 'Diario (día actual)'
    elif alert.period_type == 'weekly':
        return 'Semanal (lunes a domingo)'
    elif alert.period_type == 'monthly':
        return 'Mensual (mes actual)'
    elif alert.period_type == 'custom' and alert.period_days:
        return f'Últimos {alert.period_days} días'
    return 'Personalizado'


def get_time_period_description(alert):
    """Obtiene una descripción legible del período para la condición por tiempo."""
    if not alert.time_period_type:
        return 'No definido'
    if alert.time_period_type == 'daily':
        return 'Diario (día actual)'
    elif alert.time_period_type == 'weekly':
        return 'Semanal (lunes a domingo)'
    elif alert.time_period_type == 'monthly':
        return 'Mensual (mes actual)'
    elif alert.time_period_type == 'custom' and alert.time_period_days:
        return f'Últimos {alert.time_period_days} días'
    return 'Personalizado'


def get_all_descendant_ids(area_id):
    """
    Obtiene todos los IDs de áreas hijas (incluyendo la propia) recursivamente.
    """

    def get_children(parent_id):
        children = Area.query.filter_by(parent_id=parent_id, is_active=True).all()
        ids = [child.id for child in children]
        for child in children:
            ids.extend(get_children(child.id))
        return ids

    return [area_id] + get_children(area_id)