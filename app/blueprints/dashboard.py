from flask import Blueprint, render_template, jsonify
from flask_login import login_required, current_user
from app import db
from app.models.work_order import WorkOrder
from app.models.equipment import Equipment
from app.models.user import User
from app.models.frequency_group import FrequencyGroup
from app.models.preventive_schedule import PreventiveSchedule
from datetime import datetime, timedelta
from sqlalchemy import func, text
from decimal import Decimal
import logging

# Configurar logger
logger = logging.getLogger(__name__)


# ============================================================
# FUNCIÓN AUXILIAR DE SEGURIDAD
# ============================================================

def safe_float(value, default=0.0):
    """Convierte a float de forma segura, manejando None, Decimal, str."""
    if value is None:
        return default
    if isinstance(value, Decimal):
        return float(value)
    try:
        return float(value)
    except (ValueError, TypeError):
        return default


def safe_div(numerator, denominator, default=0.0):
    """División segura manejando Decimal y división por cero."""
    try:
        if denominator == 0:
            return default
        num = safe_float(numerator)
        den = safe_float(denominator)
        if den == 0:
            return default
        return num / den
    except Exception:
        return default


def safe_round(value, decimals=1):
    """Redondeo seguro manejando None y Decimal."""
    try:
        if value is None:
            return 0
        return round(safe_float(value), decimals)
    except Exception:
        return 0


dashboard_bp = Blueprint('dashboard', __name__)


@dashboard_bp.route('/health')
def health():
    try:
        return jsonify({'status': 'ok', 'timestamp': datetime.utcnow().isoformat()})
    except Exception as e:
        logger.error(f"Error en health check: {str(e)}")
        return jsonify({'status': 'error', 'message': str(e)}), 500


@dashboard_bp.route('/upgrade')
@login_required
def upgrade():
    """Página de información de suscripción y upgrade."""
    try:
        plan = {
            'price': '$10,000 MXN',
            'period': 'mensual',
            'payment_link': 'https://mpago.la/174b7d8',
            'benefits': [
                'Sin límites en órdenes de trabajo',
                'Sin límites en equipos registrados',
                'Sin límites en refacciones',
                'Usuarios ilimitados',
                'Reportes avanzados',
                'Soporte prioritario'
            ],
            'features': [
                {'name': 'Órdenes de trabajo', 'free': 'Limitado (100)', 'unlimited': 'Ilimitado'},
                {'name': 'Equipos', 'free': 'Limitado (50)', 'unlimited': 'Ilimitado'},
                {'name': 'Refacciones', 'free': 'Limitado (200)', 'unlimited': 'Ilimitado'},
                {'name': 'Usuarios', 'free': 'Limitado (5)', 'unlimited': 'Ilimitado'},
                {'name': 'Reportes PDF', 'free': '✓', 'unlimited': '✓'},
                {'name': 'Soporte', 'free': 'Estándar', 'unlimited': 'Prioritario'},
            ]
        }
        return render_template('dashboard/upgrade.html', plan=plan)
    except Exception as e:
        logger.error(f"Error en upgrade: {str(e)}")
        flash('Error al cargar la página de upgrade.', 'danger')
        return redirect(url_for('dashboard.index'))


@dashboard_bp.route('/')
@login_required
def index():
    try:
        # === KPIs básicos ===
        total_equipment = Equipment.query.count()

        # ============================================================
        # 🔥 CORREGIDO: Excluir órdenes canceladas de los totales
        # ============================================================
        # Totales por tipo (excluyendo canceladas)
        total_corrective = WorkOrder.query.filter(
            WorkOrder.work_type == 'corrective',
            WorkOrder.status != 'cancelled'
        ).count()
        total_preventive = WorkOrder.query.filter(
            WorkOrder.work_type == 'preventive',
            WorkOrder.status != 'cancelled'
        ).count()

        # Órdenes abiertas/pendientes por tipo (excluyendo canceladas)
        open_corrective = WorkOrder.query.filter(
            WorkOrder.work_type == 'corrective',
            WorkOrder.status.in_(['open', 'assigned', 'in_progress']),
            WorkOrder.status != 'cancelled'
        ).count()
        open_preventive = WorkOrder.query.filter(
            WorkOrder.work_type == 'preventive',
            WorkOrder.status.in_(['open', 'assigned', 'in_progress']),
            WorkOrder.status != 'cancelled'
        ).count()

        # Órdenes completadas/cerradas por tipo (excluyendo canceladas)
        completed_corrective = WorkOrder.query.filter(
            WorkOrder.work_type == 'corrective',
            WorkOrder.status.in_(['completed', 'closed']),
            WorkOrder.status != 'cancelled'
        ).count()
        completed_preventive = WorkOrder.query.filter(
            WorkOrder.work_type == 'preventive',
            WorkOrder.status.in_(['completed', 'closed']),
            WorkOrder.status != 'cancelled'
        ).count()

        # === GRUPOS PREVENTIVOS (actividades programadas) ===
        total_groups = FrequencyGroup.query.filter_by(is_active=True).count()

        today = datetime.utcnow().date()
        overdue_groups = 0
        for group in FrequencyGroup.query.filter_by(is_active=True).all():
            try:
                schedule = PreventiveSchedule.query.filter_by(group_id=group.id).first()
                if schedule and schedule.next_due_date:
                    if schedule.next_due_date.date() < today:
                        overdue_groups += 1
            except Exception as e:
                logger.warning(f"Error procesando grupo {group.id}: {str(e)}")
                continue

        # === KPIs según rol ===
        if current_user.role in ['admin', 'supervisor']:
            # Admin y supervisor ven todas las órdenes (excluyendo canceladas)
            total_orders = WorkOrder.query.filter(WorkOrder.status != 'cancelled').count()
            open_orders = WorkOrder.query.filter(
                WorkOrder.status.in_(['open', 'assigned', 'in_progress']),
                WorkOrder.status != 'cancelled'
            ).count()
            completed_orders = WorkOrder.query.filter(
                WorkOrder.status.in_(['completed', 'closed']),
                WorkOrder.status != 'cancelled'
            ).count()
            pending_orders = WorkOrder.query.filter(
                WorkOrder.status == 'open',
                WorkOrder.status != 'cancelled'
            ).count()

            # ============================================================
            # 🔥 CORREGIDO: Cálculo de tiempos promedio (en días con decimales)
            # 🔥 CONVERSIÓN DE Decimal A float con manejo de errores
            # ============================================================
            # Tiempo de respuesta = start_date - created_at (solo correctivas no canceladas)
            try:
                response_seconds = func.timestampdiff(text('SECOND'), WorkOrder.created_at, WorkOrder.start_date)
                avg_response_seconds_result = db.session.query(
                    func.avg(response_seconds)
                ).filter(
                    WorkOrder.start_date.isnot(None),
                    WorkOrder.work_type == 'corrective',
                    WorkOrder.status != 'cancelled'
                ).scalar()

                if avg_response_seconds_result is not None:
                    avg_response_days = safe_float(avg_response_seconds_result) / 86400.0
                else:
                    avg_response_days = 0
            except Exception as e:
                logger.error(f"Error calculando tiempo de respuesta: {str(e)}")
                avg_response_days = 0

            # Tiempo de completado = completion_date - created_at (solo correctivas no canceladas)
            try:
                completion_seconds = func.timestampdiff(text('SECOND'), WorkOrder.created_at, WorkOrder.completion_date)
                avg_completion_seconds_result = db.session.query(
                    func.avg(completion_seconds)
                ).filter(
                    WorkOrder.completion_date.isnot(None),
                    WorkOrder.work_type == 'corrective',
                    WorkOrder.status != 'cancelled'
                ).scalar()

                if avg_completion_seconds_result is not None:
                    avg_completion_days = safe_float(avg_completion_seconds_result) / 86400.0
                else:
                    avg_completion_days = 0
            except Exception as e:
                logger.error(f"Error calculando tiempo de completado: {str(e)}")
                avg_completion_days = 0

            # Top 3 equipos con más órdenes correctivas (excluyendo canceladas)
            try:
                top_equipment = db.session.query(
                    Equipment.code,
                    Equipment.name,
                    func.count(WorkOrder.id).label('order_count')
                ).join(
                    WorkOrder, Equipment.id == WorkOrder.equipment_id
                ).filter(
                    WorkOrder.work_type == 'corrective',
                    WorkOrder.status != 'cancelled'
                ).group_by(
                    Equipment.id
                ).order_by(
                    func.count(WorkOrder.id).desc()
                ).limit(3).all()
            except Exception as e:
                logger.error(f"Error calculando top equipos: {str(e)}")
                top_equipment = []

            # Órdenes por tipo de falla (excluyendo canceladas)
            try:
                orders_by_failure = db.session.query(
                    WorkOrder.failure_type,
                    func.count(WorkOrder.id).label('count')
                ).filter(
                    WorkOrder.failure_type.isnot(None),
                    WorkOrder.work_type == 'corrective',
                    WorkOrder.status != 'cancelled'
                ).group_by(
                    WorkOrder.failure_type
                ).all()
            except Exception as e:
                logger.error(f"Error calculando órdenes por falla: {str(e)}")
                orders_by_failure = []

            # Órdenes por técnico (para gráfico) - solo correctivas no canceladas
            try:
                orders_by_technician = db.session.query(
                    User.username,
                    func.count(WorkOrder.id).label('count')
                ).outerjoin(
                    WorkOrder, User.id == WorkOrder.assigned_to_id
                ).filter(
                    User.role.in_(['tecnico', 'specialized']),
                    WorkOrder.work_type == 'corrective',
                    WorkOrder.status != 'cancelled'
                ).group_by(
                    User.id
                ).all()
            except Exception as e:
                logger.error(f"Error calculando órdenes por técnico: {str(e)}")
                orders_by_technician = []

            # Últimas órdenes (ambos tipos, excluyendo canceladas)
            try:
                recent_orders = WorkOrder.query.filter(
                    WorkOrder.status != 'cancelled'
                ).order_by(WorkOrder.created_at.desc()).limit(10).all()
            except Exception as e:
                logger.error(f"Error obteniendo órdenes recientes: {str(e)}")
                recent_orders = []

        else:
            # Técnico solo ve sus órdenes correctivas (excluyendo canceladas)
            total_orders = WorkOrder.query.filter(
                WorkOrder.assigned_to_id == current_user.id,
                WorkOrder.work_type == 'corrective',
                WorkOrder.status != 'cancelled'
            ).count()
            open_orders = WorkOrder.query.filter(
                WorkOrder.assigned_to_id == current_user.id,
                WorkOrder.work_type == 'corrective',
                WorkOrder.status.in_(['open', 'assigned', 'in_progress']),
                WorkOrder.status != 'cancelled'
            ).count()
            completed_orders = WorkOrder.query.filter(
                WorkOrder.assigned_to_id == current_user.id,
                WorkOrder.work_type == 'corrective',
                WorkOrder.status.in_(['completed', 'closed']),
                WorkOrder.status != 'cancelled'
            ).count()
            pending_orders = WorkOrder.query.filter(
                WorkOrder.assigned_to_id == current_user.id,
                WorkOrder.work_type == 'corrective',
                WorkOrder.status == 'open',
                WorkOrder.status != 'cancelled'
            ).count()

            avg_response_days = 0
            avg_completion_days = 0
            top_equipment = []
            orders_by_failure = []
            orders_by_technician = [(current_user.username, total_orders)]
            recent_orders = WorkOrder.query.filter(
                WorkOrder.assigned_to_id == current_user.id,
                WorkOrder.status != 'cancelled'
            ).order_by(WorkOrder.created_at.desc()).limit(10).all()

        # ============================================================
        # 🔥 CORREGIDO: Porcentaje de completado (excluyendo canceladas)
        # ============================================================
        completion_rate_corrective = 0
        if total_corrective > 0:
            completion_rate_corrective = round((completed_corrective / total_corrective) * 100, 1)

        completion_rate_preventive = 0
        if total_preventive > 0:
            completion_rate_preventive = round((completed_preventive / total_preventive) * 100, 1)

        completion_rate = 0
        if total_orders > 0:
            completion_rate = round((completed_orders / total_orders) * 100, 1)

        # ============================================================
        # 🔥 CORREGIDO: Gráfico de estados (excluyendo canceladas)
        # ============================================================
        try:
            if current_user.role in ['admin', 'supervisor']:
                orders_by_status = db.session.query(
                    WorkOrder.status,
                    func.count(WorkOrder.id).label('count')
                ).filter(
                    WorkOrder.work_type == 'corrective',
                    WorkOrder.status != 'cancelled'
                ).group_by(WorkOrder.status).all()
            else:
                orders_by_status = db.session.query(
                    WorkOrder.status,
                    func.count(WorkOrder.id).label('count')
                ).filter(
                    WorkOrder.assigned_to_id == current_user.id,
                    WorkOrder.work_type == 'corrective',
                    WorkOrder.status != 'cancelled'
                ).group_by(WorkOrder.status).all()
        except Exception as e:
            logger.error(f"Error obteniendo órdenes por estado: {str(e)}")
            orders_by_status = []

        # Convertir a formato para Chart.js
        status_labels = []
        status_data = []
        status_colors = {
            'open': '#6c757d',
            'assigned': '#0dcaf0',
            'in_progress': '#ffc107',
            'completed': '#198754',
            'closed': '#0d6efd',
            'cancelled': '#dc3545'
        }
        status_colors_list = []

        for status, count in orders_by_status:
            status_labels.append(status)
            status_data.append(count)
            status_colors_list.append(status_colors.get(status, '#6c757d'))

        # ============================================================
        # GRUPOS PREVENTIVOS PRÓXIMOS (sin cambios)
        # ============================================================
        upcoming_groups = []
        for group in FrequencyGroup.query.filter_by(is_active=True).all():
            try:
                schedule = PreventiveSchedule.query.filter_by(group_id=group.id).first()
                if schedule and schedule.next_due_date:
                    days_left = (schedule.next_due_date.date() - today).days
                    if days_left <= 7:
                        upcoming_groups.append({
                            'name': group.name,
                            'equipment_count': len(group.equipments),
                            'next_date': schedule.next_due_date,
                            'days_left': days_left
                        })
            except Exception as e:
                logger.warning(f"Error procesando grupo {group.id}: {str(e)}")
                continue

        upcoming_groups.sort(key=lambda x: x['next_date'])
        upcoming_groups = upcoming_groups[:5]

        return render_template(
            'dashboard.html',
            # Resumen general
            total_equipment=total_equipment,
            # Correctivo
            total_corrective=total_corrective,
            open_corrective=open_corrective,
            completed_corrective=completed_corrective,
            completion_rate_corrective=completion_rate_corrective,
            # Preventivo
            total_preventive=total_preventive,
            open_preventive=open_preventive,
            completed_preventive=completed_preventive,
            completion_rate_preventive=completion_rate_preventive,
            total_groups=total_groups,
            overdue_groups=overdue_groups,
            upcoming_groups=upcoming_groups,
            # KPIs generales
            total_orders=total_orders,
            open_orders=open_orders,
            completed_orders=completed_orders,
            pending_orders=pending_orders,
            completion_rate=completion_rate,
            # Gráficos
            recent_orders=recent_orders,
            orders_by_technician=orders_by_technician,
            status_labels=status_labels,
            status_data=status_data,
            status_colors=status_colors_list,
            # 🔥 NUEVOS: tiempos promedio corregidos
            avg_response_time=safe_round(avg_response_days, 1),
            avg_completion_time=safe_round(avg_completion_days, 1),
            top_equipment=top_equipment,
            orders_by_failure=orders_by_failure
        )

    except Exception as e:
        logger.error(f"Error en dashboard index: {str(e)}")
        flash('Error al cargar el dashboard. Por favor, intente nuevamente.', 'danger')
        # Retornar un dashboard vacío pero funcional
        return render_template(
            'dashboard.html',
            total_equipment=0,
            total_corrective=0,
            open_corrective=0,
            completed_corrective=0,
            completion_rate_corrective=0,
            total_preventive=0,
            open_preventive=0,
            completed_preventive=0,
            completion_rate_preventive=0,
            total_groups=0,
            overdue_groups=0,
            upcoming_groups=[],
            total_orders=0,
            open_orders=0,
            completed_orders=0,
            pending_orders=0,
            completion_rate=0,
            recent_orders=[],
            orders_by_technician=[],
            status_labels=[],
            status_data=[],
            status_colors=[],
            avg_response_time=0,
            avg_completion_time=0,
            top_equipment=[],
            orders_by_failure=[]
        )