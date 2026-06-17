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

logger = logging.getLogger(__name__)


def evaluate_custom_alerts():
    """
    Función llamada por el scheduler para evaluar todas las alertas activas.
    Ahora respeta la frecuencia de revisión configurada por el usuario.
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
        print(f"   Period Type: {alert.period_type}")
        print(f"   Threshold: {alert.threshold}, Comparison: {alert.comparison}")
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
                    print(f"   ⏳ Aún no es momento de evaluar (faltan {interval_seconds - time_since_eval:.0f} segundos)")
                    # No actualizamos last_evaluated_at aquí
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
            # 1. Calcular el período de tiempo
            # ==========================================
            end_date = datetime.utcnow()
            start_date = get_period_start(alert, end_date)
            print(f"   📅 Período: {format_date(start_date)} al {format_date(end_date)}")

            # ==========================================
            # 2. Contar paros RESUELTOS en ese período según el ámbito
            # ==========================================
            count = count_resolved_line_stops(alert, start_date, end_date)
            print(f"   📊 Paros RESUELTOS contados: {count}")

            # ==========================================
            # 3. Evaluar condición
            # ==========================================
            condition_met = evaluate_condition(count, alert.threshold, alert.comparison)
            print(f"   🎯 Condición ({alert.comparison} {alert.threshold}): {condition_met}")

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

                # 5. Obtener destinatarios (objetos User)
                recipients = CustomAlertRecipient.query.filter_by(alert_id=alert.id).all()
                users = [r.user for r in recipients if r.user and r.user.is_active]

                print(f"   📧 Destinatarios encontrados: {len(users)}")
                for user in users:
                    print(f"      - {user.username} ({user.email})")

                if not users:
                    msg = "No hay destinatarios activos"
                    print(f"   ⚠️ {msg} - saltando")
                    alert.last_check_status = 'failure'
                    alert.last_check_message = msg
                    alert.last_evaluated_at = datetime.utcnow()
                    db.session.commit()
                    print(f"   ✅ last_evaluated_at actualizado a {alert.last_evaluated_at}")
                    continue

                # 6. Enviar correo usando send_bulk_email
                subject = f"⚠️ Alerta: {alert.name} - {count} paros resueltos en el período"

                # Calcular la próxima revisión
                next_review = datetime.utcnow() + timedelta(seconds=interval_seconds)

                context = {
                    'alert_id': alert.id,
                    'alert_name': alert.name,
                    'description': alert.description or 'Sin descripción',
                    'count': count,
                    'threshold': alert.threshold,
                    'comparison': alert.comparison,
                    'period_start': format_date(start_date),
                    'period_end': format_date(end_date),
                    'scope': get_scope_description(alert),
                    'period_type': get_period_description(alert),
                    'review_frequency': alert.get_review_interval_description(),
                    'last_evaluated': format_datetime(alert.last_evaluated_at) if alert.last_evaluated_at else 'Nunca',
                    'next_review': format_datetime(next_review),
                    'current_user': None,  # 🔥 Evita error de renderizado
                }

                template = 'email/custom_alert.html'

                print(f"\n   📧 ENVIANDO CORREO a {len(users)} destinatarios...")
                print(f"      Asunto: {subject}")
                print(f"      Template: {template}")
                print(f"      Contexto: {context}")

                # 🔥 Llamar a send_bulk_email y capturar el resultado
                send_result = send_bulk_email(
                    users=users,
                    subject=subject,
                    template=template,
                    context=context,
                    event_type='custom_alert',
                    force_send_all=True
                )

                # 7. Actualizar estado de la verificación
                if send_result:
                    alert.last_check_status = 'success'
                    alert.last_check_message = f"Correo enviado a {len(users)} destinatarios"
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
                msg = f"Condición no cumplida: {count} {alert.comparison} {alert.threshold}"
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


def get_period_start(alert, end_date):
    """Calcula la fecha de inicio del período según la configuración."""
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


def count_resolved_line_stops(alert, start_date, end_date):
    """
    Cuenta SOLO los paros RESUELTOS (estado RESOLVED) en el período según el ámbito.
    """
    print(f"   🔍 count_resolved_line_stops - Ámbito: {alert.scope_type}, ID: {alert.scope_id}")

    query = LineStop.query.filter(
        LineStop.started_at >= start_date,
        LineStop.started_at <= end_date,
        LineStop.status == LineStopStatus.RESOLVED
    )

    if alert.scope_type == 'area' and alert.scope_id:
        area_ids = get_all_descendant_ids(alert.scope_id)
        print(f"      Área IDs (incluyendo subáreas): {area_ids}")
        query = query.filter(LineStop.area_id.in_(area_ids))
    elif alert.scope_type == 'line' and alert.scope_id:
        print(f"      Línea ID: {alert.scope_id}")
        query = query.filter(LineStop.area_id == alert.scope_id)
    else:
        print(f"      Ámbito GLOBAL - contando todos los paros")

    stops = query.limit(5).all()
    print(f"      Primeros 5 paros encontrados:")
    for s in stops:
        print(f"         - ID={s.id}, Área={s.area}, Status={s.status}, Started={s.started_at}")

    count = query.count()
    print(f"      Total: {count} paros RESUELTOS")
    return count


def evaluate_condition(count, threshold, comparison):
    """Evalúa si se cumple la condición del umbral."""
    if comparison == '>=':
        return count >= threshold
    elif comparison == '>':
        return count > threshold
    elif comparison == '=':
        return count == threshold
    elif comparison == '<=':
        return count <= threshold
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
    """Obtiene una descripción legible del período."""
    if alert.period_type == 'daily':
        return 'Diario (día actual)'
    elif alert.period_type == 'weekly':
        return 'Semanal (lunes a domingo)'
    elif alert.period_type == 'monthly':
        return 'Mensual (mes actual)'
    elif alert.period_type == 'custom' and alert.period_days:
        return f'Últimos {alert.period_days} días'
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