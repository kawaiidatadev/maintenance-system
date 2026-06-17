# app/scheduler.py

from apscheduler.schedulers.background import BackgroundScheduler
from datetime import datetime, timedelta

from app.models.work_order import WorkOrder
from app.models.equipment import Equipment
from app.models.user import User
from app.models.notification_rule import NotificationRule
from app.models.frequency_group import FrequencyGroup
from app.models.preventive_schedule import PreventiveSchedule
from app.blueprints.line_stops.models import LineStop, LineStopStatus
from app.notifications_helper import create_notification
from flask import url_for

# Importar funciones de otros módulos
from app.blueprints.spare_parts.services import check_stock_alerts
from app.services.line_stop_alerts import run_all_line_stop_alerts
from app.blueprints.line_stops.alert_evaluator import evaluate_custom_alerts


def run_with_context(app, func):
    """
    Ejecuta una función dentro del contexto de Flask
    """
    with app.app_context():
        func()


def check_overdue_orders():
    """
    OTs correctivas asignadas hace más de X días sin iniciar
    """

    # Obtener umbral desde la base de datos
    rule = NotificationRule.query.filter_by(
        event_type='work_order_overdue'
    ).first()

    threshold_days = rule.threshold_value if rule and rule.threshold_value else 7

    threshold_date = datetime.utcnow() - timedelta(days=threshold_days)

    overdue_orders = WorkOrder.query.filter(
        WorkOrder.status == 'assigned',
        WorkOrder.assigned_at <= threshold_date
    ).all()

    for order in overdue_orders:

        # Notificar al técnico asignado
        create_notification(
            user_id=order.assigned_to_id,
            title=f"OT vencida: {order.number}",
            message=f"La orden {order.number} lleva más de {threshold_days} días asignada sin iniciarse.",
            event_type='work_order_overdue',
            related_id=order.id,
            link=url_for(
                'work_orders.view_order',
                id=order.id,
                _external=True
            )
        )

        # Escalamiento
        if rule and rule.escalation_hours and rule.escalation_target_role:

            escalation_time = order.assigned_at + timedelta(
                hours=rule.escalation_hours
            )

            if datetime.utcnow() >= escalation_time:

                supervisors = User.query.filter_by(
                    role=rule.escalation_target_role
                ).all()

                for sup in supervisors:

                    if sup.id == order.assigned_to_id:
                        continue

                    create_notification(
                        user_id=sup.id,
                        title=f"[ESCALADO] OT vencida: {order.number}",
                        message=f"La orden {order.number} lleva más de {rule.escalation_hours} horas sin acción. Asignada a {order.assigned_to.username}.",
                        event_type='work_order_overdue',
                        related_id=order.id,
                        link=url_for(
                            'work_orders.view_order',
                            id=order.id,
                            _external=True
                        )
                    )


def check_low_life_equipment():
    """
    Equipos con vida restante menor al umbral configurado (%)
    """

    rule = NotificationRule.query.filter_by(
        event_type='equipment_life_critical'
    ).first()

    threshold_percent = (
        rule.threshold_value if rule and rule.threshold_value else 10
    )

    equipments = Equipment.query.filter(
        Equipment.estimated_life_hours.isnot(None),
        Equipment.total_operating_hours.isnot(None),
        (
            Equipment.estimated_life_hours -
            Equipment.total_operating_hours
        ) / Equipment.estimated_life_hours < (
            threshold_percent / 100.0
        )
    ).all()

    for eq in equipments:

        users = User.query.filter(
            User.role.in_(['supervisor', 'admin'])
        ).all()

        for user in users:

            create_notification(
                user_id=user.id,
                title=f"Vida útil crítica: {eq.code}",
                message=f"El equipo {eq.code} tiene menos del {threshold_percent}% de vida útil restante.",
                event_type='equipment_life_critical',
                related_id=eq.id,
                link=url_for(
                    'equipment.view_equipment',
                    id=eq.id,
                    _external=True
                )
            )


def check_preventive_tasks():
    """
    Verifica tareas preventivas próximas a vencer o vencidas
    """

    today = datetime.utcnow().date()

    # Regla próximo a vencer
    due_soon_rule = NotificationRule.query.filter_by(
        event_type='preventive_due_soon',
        is_active=True
    ).first()

    # Regla vencida
    overdue_rule = NotificationRule.query.filter_by(
        event_type='preventive_overdue',
        is_active=True
    ).first()

    schedules = PreventiveSchedule.query.filter(
        PreventiveSchedule.next_due_date.isnot(None)
    ).all()

    for schedule in schedules:

        group = FrequencyGroup.query.get(schedule.group_id)

        if not group or not group.is_active:
            continue

        days_left = (
            schedule.next_due_date.date() - today
        ).days

        # ============================================
        # PRÓXIMO A VENCER
        # ============================================

        if due_soon_rule and due_soon_rule.threshold_value:

            threshold_days = int(
                due_soon_rule.threshold_value
            )

            if 0 < days_left <= threshold_days:

                target_roles = (
                    due_soon_rule.target_roles.split(',')
                    if due_soon_rule.target_roles
                    else ['tecnico', 'supervisor']
                )

                users = User.query.filter(
                    User.role.in_(target_roles)
                ).all()

                for equipment in group.equipments:

                    for user in users:

                        create_notification(
                            user_id=user.id,
                            title=f"📋 Mantenimiento programado: {group.name}",
                            message=f"El mantenimiento '{group.name}' para el equipo {equipment.code} está programado para el {format_date(schedule.next_due_date)} (en {days_left} días).",
                            event_type='preventive_due_soon',
                            related_id=group.id,
                            link=url_for(
                                'preventive.tasks',
                                _external=True
                            )
                        )

        # ============================================
        # VENCIDO
        # ============================================

        if overdue_rule and days_left < 0:

            target_roles = (
                overdue_rule.target_roles.split(',')
                if overdue_rule.target_roles
                else ['supervisor', 'admin']
            )

            users = User.query.filter(
                User.role.in_(target_roles)
            ).all()

            for equipment in group.equipments:

                for user in users:

                    create_notification(
                        user_id=user.id,
                        title=f"⚠️ Mantenimiento vencido: {group.name}",
                        message=f"El mantenimiento '{group.name}' para el equipo {equipment.code} venció el {format_date(schedule.next_due_date)}.",
                        event_type='preventive_overdue',
                        related_id=group.id,
                        link=url_for(
                            'preventive.tasks',
                            _external=True
                        )
                    )


def scheduled_update_operating_hours():
    """Tarea programada para actualizar horas de operación de equipos."""
    from app.models.equipment import Equipment
    from datetime import date
    from app import db

    print(f"[{datetime.now()}] 🔄 Ejecutando actualización programada de horas de operación...")

    equipments = Equipment.query.all()
    updated_count = 0

    for eq in equipments:
        old_hours = eq.total_operating_hours
        if eq.operating_time_method == 'manual_fixed' and eq.commissioning_date:
            eq.total_operating_hours = eq.calculate_operating_hours(reference_date=date.today())
            if old_hours != eq.total_operating_hours:
                updated_count += 1
        elif eq.operating_time_method == 'counter_reading':
            eq.total_operating_hours = eq.calculate_operating_hours()
            if old_hours != eq.total_operating_hours:
                updated_count += 1
        db.session.add(eq)

    db.session.commit()
    print(f"[{datetime.now()}] ✅ Horas actualizadas para {updated_count} equipos.")


def start_scheduler(app):
    """
    Inicia el scheduler con todos los jobs configurados para producción.
    """
    scheduler = BackgroundScheduler()

    # ============================================
    # JOBS CON CONTEXTO FLASK
    # ============================================

    # 1. Verificar órdenes de trabajo vencidas (cada 1 hora)
    scheduler.add_job(
        func=lambda: run_with_context(app, check_overdue_orders),
        trigger="interval",
        hours=1,
        id='overdue_check'
    )

    # 2. Verificar vida útil crítica de equipos (cada 24 horas)
    scheduler.add_job(
        func=lambda: run_with_context(app, check_low_life_equipment),
        trigger="interval",
        hours=24,
        id='life_check'
    )

    # 3. Verificar tareas preventivas (cada 6 horas)
    scheduler.add_job(
        func=lambda: run_with_context(app, check_preventive_tasks),
        trigger="interval",
        hours=6,
        id='preventive_check'
    )

    # 4. Verificar alertas de stock (cada 6 horas)
    scheduler.add_job(
        func=lambda: run_with_context(app, check_stock_alerts),
        trigger="interval",
        hours=6,
        id='stock_alerts_check'
    )

    # 5. Alertas de paros de línea (cada 15 minutos - producción)
    scheduler.add_job(
        func=lambda: run_with_context(app, run_all_line_stop_alerts),
        trigger="interval",
        minutes=15,
        id='line_stop_alerts'
    )

    # 6. Actualizar horas de operación (cada 24 horas)
    scheduler.add_job(
        func=lambda: run_with_context(app, scheduled_update_operating_hours),
        trigger="interval",
        hours=24,
        id='update_operating_hours',
        next_run_time=datetime.now() + timedelta(seconds=10)
    )

    # 7. ⭐ ALERTAS PERSONALIZADAS DE PAROS (cada 1 minuto)
    #    Este job se ejecuta cada minuto pero CADA ALERTA decide si ya pasó
    #    su intervalo de revisión configurado (ej. 6 horas, 30 min, etc.)
    scheduler.add_job(
        func=lambda: run_with_context(app, evaluate_custom_alerts),
        trigger="interval",
        minutes=1,  # El scheduler revisa cada minuto si alguna alerta debe ejecutarse
        id='custom_alerts_check',
        replace_existing=True
    )

    # Iniciar el scheduler
    scheduler.start()
    print(f"[{datetime.now()}] ✅ Scheduler iniciado correctamente")
    print(f"[{datetime.now()}] 📋 Jobs registrados: {', '.join([j.id for j in scheduler.get_jobs()])}")

    return scheduler