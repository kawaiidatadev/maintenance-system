from app.blueprints.preventive import preventive_bp
from flask import render_template, flash, redirect, url_for, request, jsonify, current_app
from flask_login import login_required, current_user
from app import db
from app.models.frequency_group import FrequencyGroup
from app.models.preventive_schedule import PreventiveSchedule
from app.models.work_order import WorkOrder
from app.models.equipment import Equipment
from app.models.user import User
from app.models.setting import Setting
from datetime import datetime, timedelta
import logging
from app.utils import format_date, format_datetime, time_ago

logger = logging.getLogger(__name__)


# ============================================================
# DASHBOARD Y TAREAS
# ============================================================

@preventive_bp.route('/')
@login_required
def dashboard():
    """
    Dashboard de actividades preventivas - ULTRA MEGA FORZADO
    Técnicas aplicadas:
    1. Expire all antes de consultar
    2. Refresh forzado de cada objeto
    3. Logging de depuración
    4. Múltiples fallbacks para obtener la fecha
    5. Inyección de timestamp para evitar caché
    """
    # 🔥 TÉCNICA 1: EXPIRAR TODA LA CACHÉ DE LA SESIÓN
    db.session.expire_all()

    # 🔥 TÉCNICA 2: LOGGING DE DEPURACIÓN
    logger.info("=" * 60)
    logger.info("🔍 DASHBOARD - INICIANDO CARGA DE DATOS")
    logger.info(f"🔍 Hora actual: {datetime.utcnow()}")

    groups = FrequencyGroup.query.filter_by(is_active=True).all()
    tasks = []

    logger.info(f"🔍 Grupos encontrados: {len(groups)}")

    # 🔥 Importar modelos necesarios para responsables individuales
    from app.models.activity_responsible import ActivityResponsible
    from app.models.preventive_activity import PreventiveActivity

    for group in groups:
        # 🔥 Verificar permisos incluyendo responsables individuales
        is_responsible_for_activity = db.session.query(
            ActivityResponsible.id
        ).join(
            PreventiveActivity, ActivityResponsible.activity_id == PreventiveActivity.id
        ).filter(
            ActivityResponsible.user_id == current_user.id,
            PreventiveActivity.group_id == group.id,
            PreventiveActivity.is_active == True
        ).first() is not None

        is_admin_or_supervisor = current_user.role in ['admin', 'supervisor']
        is_assigned_to_group = (group.assigned_to_id == current_user.id)

        if not (is_admin_or_supervisor or is_assigned_to_group or is_responsible_for_activity):
            continue

        # 🔥 TÉCNICA 3: OBTENER Y REFRESCAR EL SCHEDULE
        schedule = PreventiveSchedule.query.filter_by(group_id=group.id).first()

        if not schedule or not schedule.next_due_date:
            continue

        # 🔥 TÉCNICA 4: REFRESH FORZADO DEL OBJETO
        try:
            db.session.refresh(schedule)
            # 🔥 TÉCNICA 5: REFRESH CON EXPIRACIÓN
            db.session.expire(schedule)
            # 🔥 TÉCNICA 6: REFRESH NUEVAMENTE DESPUÉS DE EXPIRE
            db.session.refresh(schedule)
        except Exception as e:
            logger.error(f"❌ Error al refrescar schedule {schedule.id}: {e}")
            # Si falla el refresh, hacer una consulta nueva
            schedule = PreventiveSchedule.query.filter_by(group_id=group.id).first()
            if not schedule:
                continue

        days_left = (schedule.next_due_date.date() - datetime.utcnow().date()).days

        # 🔥 TÉCNICA 7: OBTENER LA FECHA CON MÚLTIPLES FALLBACKS
        last_execution = schedule.last_execution_date
        if not last_execution:
            # Intentar obtener del histórico más reciente
            from app.models.preventive_schedule import ScheduleHistory
            last_history = ScheduleHistory.query.filter_by(
                schedule_id=schedule.id
            ).order_by(ScheduleHistory.changed_at.desc()).first()
            if last_history and last_history.new_last_execution_date:
                last_execution = last_history.new_last_execution_date
                logger.info(f"🔍 Schedule {schedule.id}: Fecha obtenida del histórico: {last_execution}")

        # 🔥 TÉCNICA 8: LOGGING DE DEPURACIÓN
        logger.info(f"🔍 Grupo: {group.name} - Schedule ID: {schedule.id}")
        logger.info(f"🔍   → last_execution_date (BD): {schedule.last_execution_date}")
        logger.info(f"🔍   → last_execution (variable): {last_execution}")
        logger.info(f"🔍   → next_due_date: {schedule.next_due_date}")
        logger.info(f"🔍   → days_left: {days_left}")

        for equipment in group.equipments:
            # 🔥 TÉCNICA 9: PASAR LA FECHA CORRECTA EN EL DICCIONARIO
            task_data = {
                'group': group,
                'equipment': equipment,
                'schedule': schedule,
                # 🔥 CLAVE: usar la fecha obtenida
                'last_execution_date': last_execution,
                'days_left': days_left,
                'next_date': schedule.next_due_date,
                'status_class': 'danger' if days_left < 0 else 'warning' if days_left <= group.tolerance_days else 'success',
                'status_text': 'Vencida' if days_left < 0 else 'Próxima' if days_left <= group.tolerance_days else 'En plazo',
                # 🔥 TÉCNICA 10: INYECTAR TIMESTAMP PARA FORZAR ACTUALIZACIÓN
                '_timestamp': datetime.utcnow().isoformat()
            }
            tasks.append(task_data)

    # 🔥 TÉCNICA 11: ORDENAR Y LOGGING FINAL
    tasks.sort(key=lambda x: x['next_date'])

    logger.info(f"🔍 Total de tareas procesadas: {len(tasks)}")
    if tasks:
        logger.info(f"🔍 Primera tarea: {tasks[0]['group'].name} - {tasks[0]['last_execution_date']}")
    logger.info("=" * 60)

    return render_template('preventive/dashboard.html', tasks=tasks, _timestamp=datetime.utcnow().timestamp())


@preventive_bp.route('/tasks')
@login_required
def tasks():
    """Lista todas las tareas preventivas programadas con información completa"""
    from app.models.preventive_schedule import PreventiveSchedule
    from app.models.activity_responsible import ActivityResponsible
    from app.models.preventive_activity import PreventiveActivity

    logger.info("=" * 60)
    logger.info("🔍 TASKS - INICIANDO CARGA DE DATOS")
    logger.info(f"🔍 Usuario actual: {current_user.username} (ID: {current_user.id}, Rol: {current_user.role})")

    db.session.expire_all()

    # 🔥 Obtener el filtro de días desde la URL
    filter_days = request.args.get('filter_days', default=2, type=int)
    if filter_days < 1:
        filter_days = 2

    # 🔥 Obtener TODOS los schedules (sin filtrar por equipment_id)
    all_schedules = PreventiveSchedule.query.filter(
        PreventiveSchedule.next_due_date.isnot(None)
    ).order_by(PreventiveSchedule.next_due_date.asc()).all()

    logger.info(f"🔍 Total de schedules en BD: {len(all_schedules)}")

    # 🔥 Obtener group_ids donde el usuario es responsable de alguna actividad
    responsible_groups = db.session.query(
        PreventiveActivity.group_id
    ).join(
        ActivityResponsible, ActivityResponsible.activity_id == PreventiveActivity.id
    ).filter(
        ActivityResponsible.user_id == current_user.id,
        PreventiveActivity.is_active == True
    ).distinct().all()

    group_ids_responsible = set([g[0] for g in responsible_groups])
    logger.info(f"🔍 Grupos donde el usuario es responsable individual: {group_ids_responsible}")

    filtered_tasks = []
    for schedule in all_schedules:
        # 🔥 Obtener el grupo del schedule
        group = FrequencyGroup.query.get(schedule.group_id) if schedule.group_id else None

        if not group or not group.is_active:
            logger.warning(f"⚠️ Schedule {schedule.id} sin grupo válido (group_id={schedule.group_id})")
            continue

        # 🔥 Verificar permisos
        is_admin_or_supervisor = current_user.role in ['admin', 'supervisor']
        is_assigned_to_group = (group.assigned_to_id == current_user.id)
        is_responsible_for_activity = (group.id in group_ids_responsible)

        if not (is_admin_or_supervisor or is_assigned_to_group or is_responsible_for_activity):
            logger.info(f"⛔ Grupo no visible para el usuario: {group.name}")
            continue

        # 🔥 OBTENER EQUIPOS DEL GRUPO
        equipments = group.equipments
        if not equipments:
            logger.info(f"⚠️ Grupo {group.name} sin equipos asignados")
            continue

        for equipment in equipments:
            # Calcular días restantes
            days_left = (schedule.next_due_date.date() - datetime.utcnow().date()).days

            # 🔥 FILTRO: Solo tareas con días <= filter_days
            if days_left > filter_days:
                logger.info(
                    f"⏭️ Tarea omitida (días > {filter_days}): {group.name} - {equipment.name} ({days_left} días)")
                continue

            # Crear objeto tarea
            task = type('Task', (), {})()
            task.schedule = schedule
            task.group = group
            task.equipment = equipment
            task.id = schedule.id
            task.next_due_date = schedule.next_due_date
            task.last_execution_date = schedule.last_execution_date
            task.is_responsible_by_activity = is_responsible_for_activity
            task.days_left = days_left

            # 🔥 Asignar estado según los días
            if days_left < 0:
                task.is_overdue = True
                task.status_class = 'danger'
                task.status_text = 'Vencida'
                task.priority = 0
            elif days_left == 0:
                task.is_overdue = False
                task.status_class = 'danger'
                task.status_text = '¡Hoy!'
                task.priority = 1
            else:
                task.is_overdue = False
                task.status_class = 'warning'
                task.status_text = f'Próxima ({days_left} días)'
                task.priority = 2

            filtered_tasks.append(task)
            logger.info(f"✅ Tarea agregada: {group.name} - {equipment.name} ({days_left} días)")

    # 🔥 ORDENAR: vencidas → hoy → próximas
    filtered_tasks.sort(key=lambda x: (x.priority, x.days_left))

    logger.info(f"📊 Total de tareas visibles: {len(filtered_tasks)}")
    logger.info("=" * 60)

    return render_template('preventive/tasks.html',
                           tasks=filtered_tasks,
                           now=datetime.utcnow(),
                           filter_days=filter_days)


@preventive_bp.route('/execute-group/<int:group_id>/<int:equipment_id>', methods=['GET', 'POST'])
@login_required
def execute_group_for_equipment(group_id, equipment_id):
    group = FrequencyGroup.query.get_or_404(group_id)
    equipment = Equipment.query.get_or_404(equipment_id)

    if equipment not in group.equipments:
        flash('Este equipo no está asociado a este grupo.', 'danger')
        return redirect(url_for('preventive.tasks'))

    # 🔥 Verificar permisos incluyendo responsables individuales
    from app.models.activity_responsible import ActivityResponsible
    from app.models.preventive_activity import PreventiveActivity

    is_responsible_for_activity = db.session.query(
        ActivityResponsible.id
    ).join(
        PreventiveActivity, ActivityResponsible.activity_id == PreventiveActivity.id
    ).filter(
        ActivityResponsible.user_id == current_user.id,
        PreventiveActivity.group_id == group.id,
        PreventiveActivity.is_active == True
    ).first() is not None

    is_admin_or_supervisor = current_user.role in ['admin', 'supervisor']
    is_assigned_to_group = (group.assigned_to_id == current_user.id)

    if not (is_admin_or_supervisor or is_assigned_to_group or is_responsible_for_activity):
        flash('No tienes permiso para ejecutar este grupo.', 'danger')
        return redirect(url_for('preventive.tasks'))

    if request.method == 'GET':
        activities = [act for act in group.activities if act.is_active]

        # ============================================
        # PRECARGAR DATOS DE STOCK DE REFACCIONES
        # ============================================
        from app.blueprints.spare_parts.models import InventoryStock, SparePart

        # Recopilar todos los spare_part_ids involucrados en las actividades del grupo
        spare_part_ids = set()
        for act in activities:
            for link in act.spare_parts_links:
                spare_part_ids.add(link.spare_part_id)

        stock_data = {}
        for sp_id in spare_part_ids:
            part = SparePart.query.get(sp_id)
            stock = InventoryStock.query.filter_by(spare_part_id=sp_id).first()
            stock_data[sp_id] = {
                'current_stock': stock.current_stock if stock else 0,
                'is_active': part.is_active if part else False,
                'unit': part.unit if part else 'pieza',
                'name': part.name if part else 'Desconocido',
                'code': part.code if part else ''
            }

        return render_template('preventive/checklist.html',
                               group=group,
                               equipment=equipment,
                               activities=activities,
                               stock_data=stock_data)

    # =========================
    # POST: procesar checklist
    # =========================
    completed_ids = request.form.getlist('completed_activities')
    general_notes = request.form.get('general_notes', '')
    total_duration_seconds = int(request.form.get('total_duration', 0))

    # =========================
    # Construcción de measurements (sin guardar nada aún)
    # =========================
    measurements = {}
    for act in group.activities:
        act_id = str(act.id)
        completed = act_id in completed_ids

        dur_key = f'duration_{act.id}'
        duration_seconds = int(request.form.get(dur_key, 0)) if dur_key in request.form else 0

        measurement_key = f'measurement_{act.id}'
        unit_key = f'unit_{act.id}'
        measured_value = request.form.get(measurement_key, '').strip()
        unit = request.form.get(unit_key, '').strip()

        measurements[act_id] = {
            'name': act.name,
            'completed': completed,
            'duration_seconds': duration_seconds,
            'measured_value': measured_value if measured_value else '',
            'unit': unit if unit else ''
        }

    # =========================
    # Acumular cantidades requeridas de refacciones (solo actividades completadas)
    # =========================
    from app.blueprints.spare_parts.services import check_stock_availability
    from app.blueprints.spare_parts.models import SparePart

    required_parts = {}
    for act in group.activities:
        if str(act.id) in completed_ids:
            if hasattr(act, 'spare_parts_links') and act.spare_parts_links.count() > 0:
                for asp in act.spare_parts_links:
                    part_id = asp.spare_part_id
                    qty_key = f'consumed_qty_{part_id}'
                    if qty_key in request.form:
                        try:
                            qty = int(request.form.get(qty_key, 0))
                            if qty > 0:
                                required_parts[part_id] = required_parts.get(part_id, 0) + qty
                        except ValueError:
                            flash(f'Cantidad inválida para la refacción', 'danger')
                            return redirect(request.url)

    # =========================
    # VALIDAR STOCK (solo si hay refacciones requeridas)
    # =========================
    insufficient = []
    for part_id, total_qty in required_parts.items():
        part = SparePart.query.get(part_id)
        if not part or not part.is_active:
            insufficient.append(f"Refacción {part.code if part else 'ID ' + str(part_id)} está inactiva o no existe")
        else:
            available, current = check_stock_availability(part_id, total_qty)
            if not available:
                insufficient.append(f"{part.code} - requiere {total_qty}, disponible {current}")

    if insufficient:
        flash(f"No se puede completar el mantenimiento: {', '.join(insufficient)}", 'danger')
        return redirect(request.url)

    # =========================
    # Obtener o crear schedule (DESPUÉS de validar stock)
    # =========================
    schedule = PreventiveSchedule.query.filter_by(group_id=group.id).first()
    if not schedule:
        schedule = PreventiveSchedule(
            group_id=group.id,
            equipment_id=None,
            next_due_date=datetime.utcnow(),
            status='pending'
        )
        db.session.add(schedule)
        db.session.commit()

    # =========================
    # Metadata del measurements
    # =========================
    measurements['_metadata'] = {
        'group_name': group.name,
        'freq_value': group.freq_value,
        'freq_type': group.freq_type,
        'freq_display': group.frequency_suggested,
        'scheduled_date': format_date(schedule.next_due_date) if schedule and schedule.next_due_date else 'N/A',
        'total_duration_seconds': total_duration_seconds,
        'total_duration_minutes': round(total_duration_seconds / 60, 2) if total_duration_seconds > 0 else 0
    }

    # =========================
    # Generar número de OT
    # =========================
    last_order = WorkOrder.query.order_by(WorkOrder.id.desc()).first()
    next_id = (last_order.id + 1) if last_order else 1
    order_number = f"PRE-G{next_id:04d}"

    # =========================
    # Descripción
    # =========================
    completed_activities_names = [
        act.name for act in group.activities if str(act.id) in completed_ids
    ]

    description = (
        f"Mantenimiento preventivo programado - Grupo: {group.name}\n"
        f"Equipo: {equipment.code} - {equipment.name}\n"
        f"Ejecutado por: {current_user.username}\n\n"
        f"Actividades realizadas: {', '.join(completed_activities_names) if completed_activities_names else 'Ninguna'}\n"
        f"Observaciones: {general_notes}\n"
        f"Tiempo total: {total_duration_seconds // 60} minutos"
    )

    now = datetime.utcnow()

    # =========================
    # Crear OT
    # =========================
    work_order = WorkOrder(
        number=order_number,
        equipment_id=equipment.id,
        problem_description=description,
        created_by_id=current_user.id,
        status='completed',
        needs_equipment_registration=False,
        work_type='preventive',
        preventive_schedule_id=schedule.id,
        measurements=measurements,
        start_date=now,
        completion_date=now,
        closed_by_id=current_user.id,
        closed_at=now,
        resolution_summary=general_notes
    )
    db.session.add(work_order)
    db.session.commit()

    # =========================
    # Log de ejecución
    # =========================
    from app.models.preventive_execution_log import PreventiveExecutionLog
    log = PreventiveExecutionLog(
        group_id=group.id,
        equipment_id=equipment.id,
        executed_at=now,
        executed_by_id=current_user.id,
        work_order_id=work_order.id,
        notes=general_notes,
        duration_minutes=total_duration_seconds // 60,
        completed_activities=len(completed_ids),
        total_activities=len([act for act in group.activities if act.is_active])
    )
    db.session.add(log)
    db.session.commit()

    # =========================
    # CONSUMIR REFACCIONES (un solo movimiento por refacción)
    # =========================
    from app.blueprints.spare_parts.services import consume_spare_part
    for part_id, total_qty in required_parts.items():
        part = SparePart.query.get(part_id)
        reference = f"Preventivo {group.name}"
        consume_spare_part(
            spare_part_id=part_id,
            quantity=total_qty,
            warehouse='General',
            reference=reference,
            preventive_execution_log_id=log.id,
            performed_by_id=current_user.id
        )
        print(f"✅ Consumido {total_qty} de {part.name} ({part.code})")

    # =========================
    # ACTUALIZAR SCHEDULE CON last_execution_date
    # =========================
    schedule.last_execution_date = now
    schedule.next_due_date = schedule.compute_next_due(schedule.last_execution_date)
    schedule.status = 'done'
    db.session.commit()

    # 🔥 FORZAR REFRESH DESPUÉS DEL COMMIT
    db.session.refresh(schedule)

    # =========================
    # Generar PDF
    # =========================
    from app.services.pdf_generator import generate_work_order_pdf
    from app.models.work_order_report import WorkOrderReport
    try:
        pdf_info = generate_work_order_pdf(work_order)
        report = WorkOrderReport(
            work_order_id=work_order.id,
            file_path=pdf_info['file_path'],
            filename=pdf_info['filename'],
            file_size=pdf_info['file_size']
        )
        db.session.add(report)
        db.session.commit()
        flash('Mantenimiento preventivo completado y PDF generado correctamente.', 'success')
    except Exception as e:
        flash(f'Mantenimiento completado pero hubo un error al generar el PDF: {str(e)}', 'warning')
        print(f"ERROR generando PDF para OT {work_order.id}: {e}")

    # =========================
    # NOTIFICACIONES (campanario y correo)
    # =========================
    from app.models.notification_rule import NotificationRule
    from app.notifications_helper import create_notification
    rule = NotificationRule.query.filter_by(event_type='preventive_executed', is_active=True).first()
    if rule and rule.target_roles:
        roles = rule.target_roles.split(',')
        users = User.query.filter(User.role.in_(roles)).all()
        for user in users:
            create_notification(
                user_id=user.id,
                title=f"✅ Mantenimiento preventivo completado",
                message=f"Se completó el mantenimiento '{group.name}' en el equipo {equipment.code}. OT: {work_order.number}",
                event_type='preventive_executed',
                related_id=work_order.id,
                link=url_for('work_orders.view_order', id=work_order.id, _external=True)
            )

    if Setting.get('brevo_enabled') == 'true':
        from app.email_dispatcher import send_preventive_completed_email
        try:
            success = send_preventive_completed_email(work_order, pdf_info['absolute_path'])
            if success:
                print("✅ Correo preventivo enviado")
            else:
                flash('Mantenimiento completado, pero no se pudo enviar el correo (error de conexión o límite diario).',
                      'warning')
        except Exception as e:
            flash(f'Mantenimiento completado pero hubo un error al enviar el correo: {str(e)}', 'warning')

    return redirect(url_for('work_orders.view_order', id=work_order.id))


@preventive_bp.route('/postpone/<int:schedule_id>', methods=['POST'])
@login_required
def postpone(schedule_id):
    schedule = PreventiveSchedule.query.get_or_404(schedule_id)
    days = int(request.form.get('days', 7))
    reason = request.form.get('reason', '')

    if schedule.next_due_date:
        schedule.next_due_date += timedelta(days=days)
        schedule.is_postponed = True
        schedule.postpone_reason = reason
        schedule.postponed_by_id = current_user.id
        db.session.commit()
        flash(f'Actividad reprogramada para {format_date(schedule.next_due_date)}', 'info')

    # NOTIFICACIÓN EN TIEMPO REAL (reprogramación)
    from app.models.notification_rule import NotificationRule
    from app.notifications_helper import create_notification

    rule = NotificationRule.query.filter_by(event_type='preventive_rescheduled', is_active=True).first()
    if rule and rule.target_roles:
        roles = rule.target_roles.split(',')
        users = User.query.filter(User.role.in_(roles)).all()
        group = FrequencyGroup.query.get(schedule.group_id)
        for user in users:
            create_notification(
                user_id=user.id,
                title=f"📅 Mantenimiento reprogramado",
                message=f"El mantenimiento del grupo {group.name if group else 'N/A'} fue reprogramado para {format_date(schedule.next_due_date)}. Motivo: {reason or 'No especificado'}",
                event_type='preventive_rescheduled',
                related_id=schedule.group_id,
                link=url_for('preventive.tasks', _external=True)
            )

    return redirect(url_for('preventive.dashboard'))


@preventive_bp.route('/api/stats')
@login_required
def api_stats():
    from sqlalchemy import func
    monthly = db.session.query(
        func.date_format(PreventiveSchedule.next_due_date, '%Y-%m').label('month'),
        func.count(PreventiveSchedule.id).label('count')
    ).filter(PreventiveSchedule.next_due_date.isnot(None)).group_by('month').all()
    return jsonify({
        'monthly': [{'month': m[0], 'count': m[1]} for m in monthly]
    })


@preventive_bp.route('/calendar')
@login_required
def calendar():
    groups = FrequencyGroup.query.filter_by(is_active=True).all()
    equipments = Equipment.query.order_by(Equipment.name).all()
    return render_template('preventive/calendar.html', groups=groups, equipments=equipments)


@preventive_bp.route('/calendar/events')
@login_required
def calendar_events():
    start_str = request.args.get('start')
    end_str = request.args.get('end')
    if not start_str or not end_str:
        return jsonify([])

    start_date = datetime.fromisoformat(start_str)
    end_date = datetime.fromisoformat(end_str)

    equipment_id = request.args.get('equipment_id', type=int)
    responsible = request.args.get('responsible')
    freq_type = request.args.get('freq_type')
    status_filter = request.args.get('status')

    groups_query = FrequencyGroup.query.filter_by(is_active=True)

    if responsible:
        groups_query = groups_query.filter_by(responsible_role=responsible)

    if freq_type:
        groups_query = groups_query.filter_by(freq_type=freq_type)

    groups = groups_query.all()
    events = []

    for group in groups:
        schedule = PreventiveSchedule.query.filter_by(group_id=group.id).first()
        if not schedule or not schedule.next_due_date:
            continue
        db.session.refresh(schedule)

        next_date = schedule.next_due_date
        if next_date.date() < start_date.date() or next_date.date() > end_date.date():
            continue

        for equipment in group.equipments:
            if equipment_id and equipment.id != equipment_id:
                continue

            days_left = (next_date.date() - datetime.utcnow().date()).days

            if status_filter:
                if status_filter == 'overdue' and days_left >= 0:
                    continue
                elif status_filter == 'due_soon' and (days_left <= 0 or days_left > group.tolerance_days):
                    continue
                elif status_filter == 'ok' and (days_left < 0 or days_left <= group.tolerance_days):
                    continue

            if days_left < 0:
                color = '#dc3545'
                text_color = 'white'
            elif days_left <= group.tolerance_days:
                color = '#ffc107'
                text_color = 'black'
            else:
                color = '#28a745'
                text_color = 'white'

            events.append({
                'id': f"{group.id}_{equipment.id}",
                'title': f"{group.name} - {equipment.code}",
                'start': next_date.isoformat(),
                'allDay': True,
                'color': color,
                'textColor': text_color,
                'extendedProps': {
                    'group_id': group.id,
                    'equipment_id': equipment.id,
                    'group_name': group.name,
                    'equipment_name': equipment.name,
                    'equipment_code': equipment.code,
                    'responsible_role': group.responsible_role_es,
                    'frequency': group.frequency_suggested,
                    'days_left': days_left,
                    'status': 'Vencida' if days_left < 0 else (
                        'Próxima' if days_left <= group.tolerance_days else 'En plazo')
                }
            })

    return jsonify(events)


@preventive_bp.route('/get-schedule-id')
@login_required
def get_schedule_id():
    group_id = request.args.get('group_id', type=int)
    if not group_id:
        return jsonify({'error': 'group_id required'}), 400
    schedule = PreventiveSchedule.query.filter_by(group_id=group_id).first()
    if schedule:
        db.session.refresh(schedule)
        return jsonify({'schedule_id': schedule.id})
    return jsonify({'schedule_id': None})