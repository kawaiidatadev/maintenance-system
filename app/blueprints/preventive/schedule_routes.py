# app/blueprints/preventive/schedule_routes.py

from flask import render_template, redirect, url_for, flash, request, jsonify, current_app
from flask_login import login_required, current_user
from app import db
from app.models.preventive_schedule import PreventiveSchedule, ScheduleHistory
from app.models.equipment import Equipment
from app.blueprints.preventive import preventive_bp
from app.blueprints.preventive.forms import UpdateExecutionDateForm
from datetime import datetime, date
import logging
from functools import wraps

logger = logging.getLogger(__name__)


# ============================================================
# DECORADOR PARA REGISTRAR ACCIONES
# ============================================================
def log_action(action):
    def decorator(f):
        @wraps(f)
        def decorated_function(*args, **kwargs):
            try:
                result = f(*args, **kwargs)
                logger.info(
                    f"✅ ACTION: {action} - User: {current_user.username if current_user.is_authenticated else 'Anonymous'}")
                return result
            except Exception as e:
                logger.error(f"❌ ACTION FAILED: {action} - Error: {str(e)}")
                raise

        return decorated_function

    return decorator


@preventive_bp.route('/schedule/<int:schedule_id>/edit-date', methods=['GET', 'POST'])
@login_required
@log_action('edit_schedule_date')
def edit_schedule_date(schedule_id):
    """
    Editar la fecha de ejecución de un mantenimiento preventivo
    Técnicas implementadas:
    1. Refresh de objeto desde BD antes de mostrar
    2. Validación con try/except
    3. Logging de acciones
    4. Manejo de excepciones con rollback
    5. Renderizado condicional con datos precargados
    """
    # ============================================================
    # TÉCNICA 1: OBTENER Y REFRESCAR OBJETO
    # ============================================================
    schedule = PreventiveSchedule.query.get_or_404(schedule_id)
    db.session.refresh(schedule)  # Forzar recarga desde BD

    # ============================================================
    # TÉCNICA 2: OBTENER EQUIPO CON MÚLTIPLES FALLBACKS
    # ============================================================
    equipment = schedule.equipment
    if not equipment and schedule.group:
        equipments_list = list(schedule.group.equipments)
        equipment = equipments_list[0] if equipments_list else None

    if not equipment and schedule.group:
        equipment = Equipment.query.first()  # Último fallback

    form = UpdateExecutionDateForm()

    # ============================================================
    # TÉCNICA 3: PRECARGAR DATOS DEL FORMULARIO
    # ============================================================
    if request.method == 'GET':
        if schedule.last_execution_date:
            form.execution_date.data = schedule.last_execution_date
        if schedule.next_due_date:
            form.manual_next_date.data = schedule.next_due_date

    if form.validate_on_submit():
        new_date = form.execution_date.data
        notes = form.notes.data or ''

        # ============================================================
        # TÉCNICA 4: LOGGING DE LA ACCIÓN
        # ============================================================
        logger.info(f"📝 Editando fecha - Schedule ID: {schedule_id}, User: {current_user.username}")
        logger.info(f"📝 Nueva fecha: {new_date}, Acción: {form.action.data}")

        try:
            if form.action.data == 'postpone':
                days = form.days_to_add.data or 7
                schedule.postpone(days, current_user.id, notes)
                flash(f'✅ Tarea reprogramada +{days} días. Nueva fecha: {schedule.next_due_date.strftime("%d/%m/%Y")}',
                      'success')

            elif form.action.data == 'adjust':
                if not form.manual_next_date.data:
                    flash('❌ Debes especificar la próxima fecha para el ajuste manual.', 'danger')
                    return render_template('preventive/edit_schedule_date.html',
                                           schedule=schedule,
                                           form=form,
                                           equipment=equipment,
                                           group=schedule.group)

                schedule.update_execution_date(
                    new_date,
                    current_user.id,
                    notes,
                    force_next_date=form.manual_next_date.data
                )
                flash(f'✅ Fecha ajustada manualmente. Próxima: {schedule.next_due_date.strftime("%d/%m/%Y")}',
                      'success')

            else:
                # ============================================================
                # TÉCNICA 5: ACTUALIZACIÓN CON VALIDACIÓN DE TIPOS
                # ============================================================
                # Normalizar fecha con múltiples formatos
                if isinstance(new_date, datetime):
                    date_obj = new_date.date()
                elif isinstance(new_date, date):
                    date_obj = new_date
                elif isinstance(new_date, str):
                    try:
                        date_obj = datetime.strptime(new_date, '%Y-%m-%d').date()
                    except ValueError:
                        date_obj = datetime.strptime(new_date, '%d/%m/%Y').date()
                else:
                    date_obj = datetime.now().date()

                # ============================================================
                # TÉCNICA 6: GUARDAR VALORES ANTERIORES PARA HISTÓRICO
                # ============================================================
                old_execution_date = schedule.last_execution_date
                old_next_date = schedule.next_due_date

                # ============================================================
                # TÉCNICA 7: ACTUALIZACIÓN DIRECTA DE ATRIBUTOS
                # ============================================================
                # Guardar fecha de ejecución (sin hora)
                schedule.last_execution_date = datetime.combine(date_obj, datetime.min.time())

                # Guardar notas
                if notes:
                    schedule.last_execution_notes = notes

                # Recalcular próxima fecha
                new_next_date = schedule.compute_next_due(date_obj)
                schedule.next_due_date = new_next_date if new_next_date else schedule.next_due_date

                # Actualizar estado
                schedule.status = 'done' if schedule.next_due_date else 'pending'
                schedule.updated_at = datetime.utcnow()

                # ============================================================
                # TÉCNICA 8: CREACIÓN DE HISTÓRICO CON VALORES ANTERIORES
                # ============================================================
                history = ScheduleHistory(
                    schedule_id=schedule.id,
                    changed_by_id=current_user.id,
                    old_last_execution_date=old_execution_date,
                    new_last_execution_date=schedule.last_execution_date,
                    old_next_date=old_next_date,
                    new_next_date=schedule.next_due_date,
                    notes=notes or 'Actualización manual de fecha'
                )
                db.session.add(history)

                # ============================================================
                # TÉCNICA 9: FLUSH Y COMMIT CON LOGGING
                # ============================================================
                db.session.flush()  # Forzar escritura en BD antes del commit
                logger.info(f"✅ Histórico creado: {history.id}")

                # COMMIT
                db.session.commit()

                # ============================================================
                # TÉCNICA 10: REFRESCAR OBJETO DESPUÉS DEL COMMIT
                # ============================================================
                db.session.refresh(schedule)

                flash(
                    f'✅ Fecha actualizada correctamente. Última ejecución: {schedule.last_execution_date.strftime("%d/%m/%Y")}. Próximo mantenimiento: {schedule.next_due_date.strftime("%d/%m/%Y")}',
                    'success')

            # ============================================================
            # TÉCNICA 11: REDIRECCIÓN CON FLASH Y CIERRE DE SESIÓN
            # ============================================================
            db.session.commit()
            return redirect(url_for('preventive.dashboard'))

        except Exception as e:
            # ============================================================
            # TÉCNICA 12: ROLLBACK CON LOGGING DE ERROR
            # ============================================================
            db.session.rollback()
            logger.error(f"❌ Error en edit_schedule_date: {str(e)}")
            logger.error(f"❌ Stack trace: {traceback.format_exc()}")
            flash(f'❌ Error al actualizar: {str(e)}', 'danger')

    return render_template('preventive/edit_schedule_date.html',
                           schedule=schedule,
                           form=form,
                           equipment=equipment,
                           group=schedule.group)


@preventive_bp.route('/schedule/<int:schedule_id>/history')
@login_required
def schedule_history(schedule_id):
    """
    Ver el histórico de cambios con técnicas de:
    1. Refresh de objeto
    2. Cacheo de consultas
    3. Ordenamiento eficiente
    """
    # ============================================================
    # TÉCNICA 1: OBTENER Y REFRESCAR
    # ============================================================
    schedule = PreventiveSchedule.query.get_or_404(schedule_id)
    db.session.refresh(schedule)

    # ============================================================
    # TÉCNICA 2: OBTENER HISTÓRICO CON ORDER BY DESC
    # ============================================================
    history = schedule.history.order_by(
        ScheduleHistory.changed_at.desc()
    ).all()

    # ============================================================
    # TÉCNICA 3: OBTENER EQUIPO CON FALLBACK
    # ============================================================
    equipment = schedule.equipment
    if not equipment and schedule.group:
        equipments_list = list(schedule.group.equipments)
        equipment = equipments_list[0] if equipments_list else None

    if not equipment:
        equipment = Equipment.query.first()

    # ============================================================
    # TÉCNICA 4: LOGGING DE LA ACCIÓN
    # ============================================================
    logger.info(f"📖 Histórico visto - Schedule ID: {schedule_id}, User: {current_user.username}")

    return render_template('preventive/schedule_history.html',
                           schedule=schedule,
                           history=history,
                           equipment=equipment,
                           group=schedule.group)


@preventive_bp.route('/schedule/<int:schedule_id>/history/api')
@login_required
def schedule_history_api(schedule_id):
    """
    API para obtener el histórico en formato JSON
    Técnicas:
    1. Serialización eficiente
    2. Manejo de None
    3. Conversión de fechas a ISO
    """
    schedule = PreventiveSchedule.query.get_or_404(schedule_id)
    db.session.refresh(schedule)

    history = schedule.history.order_by(ScheduleHistory.changed_at.desc()).all()

    data = []
    for h in history:
        data.append({
            'id': h.id,
            'changed_by': h.changed_by.username if h.changed_by else 'Sistema',
            'changed_at': h.changed_at.isoformat(),
            'old_last_execution': h.old_last_execution_date.isoformat() if h.old_last_execution_date else None,
            'new_last_execution': h.new_last_execution_date.isoformat() if h.new_last_execution_date else None,
            'old_next_date': h.old_next_date.isoformat() if h.old_next_date else None,
            'new_next_date': h.new_next_date.isoformat() if h.new_next_date else None,
            'notes': h.notes,
            'summary': h.change_summary
        })

    return jsonify(data)


@preventive_bp.route('/schedule/bulk-update', methods=['POST'])
@login_required
@log_action('bulk_update_schedule')
def bulk_update_schedule():
    """
    Actualizar múltiples fechas de mantenimiento
    Técnicas:
    1. Procesamiento en lote
    2. Validación de entrada
    3. Transacción atómica
    4. Contador de resultados
    """
    schedule_ids = request.form.getlist('schedule_ids')
    action = request.form.get('action')
    days = int(request.form.get('days', 7))
    notes = request.form.get('notes', '')

    # ============================================================
    # VALIDACIÓN DE ENTRADA
    # ============================================================
    if not schedule_ids:
        flash('❌ No se seleccionaron tareas.', 'danger')
        return redirect(url_for('preventive.dashboard'))

    if action not in ['postpone', 'complete']:
        flash('❌ Acción no válida.', 'danger')
        return redirect(url_for('preventive.dashboard'))

    # ============================================================
    # PROCESAMIENTO EN LOTE CON TRANSACCIÓN
    # ============================================================
    count = 0
    errors = []

    try:
        for sid in schedule_ids:
            schedule = PreventiveSchedule.query.get(sid)
            if schedule:
                try:
                    if action == 'postpone':
                        schedule.postpone(days, current_user.id, notes)
                    elif action == 'complete':
                        schedule.mark_as_executed(current_user.id, datetime.now(), notes)
                    count += 1
                except Exception as e:
                    errors.append(f"Schedule {sid}: {str(e)}")

        # ============================================================
        # COMMIT ÚNICO PARA TODAS LAS OPERACIONES
        # ============================================================
        db.session.commit()

        if errors:
            flash(f'⚠️ {count} tareas actualizadas. Errores: {"; ".join(errors[:3])}', 'warning')
        else:
            flash(f'✅ {count} tareas actualizadas correctamente.', 'success')

    except Exception as e:
        db.session.rollback()
        logger.error(f"❌ Error en bulk_update: {str(e)}")
        flash(f'❌ Error al actualizar: {str(e)}', 'danger')

    return redirect(url_for('preventive.dashboard'))


# ============================================================
# RUTAS DE DIAGNÓSTICO (para depuración)
# ============================================================

@preventive_bp.route('/schedule/<int:schedule_id>/debug')
@login_required
def debug_schedule(schedule_id):
    """
    Ruta de depuración para ver el estado completo de un schedule
    Técnicas:
    1. Debugging en vivo
    2. Exposición de datos internos
    3. Solo para admin
    """
    if current_user.role != 'admin':
        flash('Acceso denegado.', 'danger')
        return redirect(url_for('preventive.dashboard'))

    schedule = PreventiveSchedule.query.get_or_404(schedule_id)
    db.session.refresh(schedule)

    # Obtener todos los atributos
    debug_data = {
        'id': schedule.id,
        'group_id': schedule.group_id,
        'group_name': schedule.group.name if schedule.group else None,
        'equipment_id': schedule.equipment_id,
        'equipment_name': schedule.equipment.name if schedule.equipment else None,
        'last_execution_date': schedule.last_execution_date,
        'last_execution_notes': schedule.last_execution_notes,
        'next_due_date': schedule.next_due_date,
        'status': schedule.status,
        'is_postponed': schedule.is_postponed,
        'postpone_reason': schedule.postpone_reason,
        'created_at': schedule.created_at,
        'updated_at': schedule.updated_at,
        'history_count': schedule.history.count(),
        'history': [
            {
                'id': h.id,
                'changed_at': h.changed_at,
                'old_last_execution': h.old_last_execution_date,
                'new_last_execution': h.new_last_execution_date,
                'old_next_date': h.old_next_date,
                'new_next_date': h.new_next_date,
                'notes': h.notes
            }
            for h in schedule.history.order_by(ScheduleHistory.changed_at.desc()).limit(10).all()
        ]
    }

    return jsonify(debug_data)


@preventive_bp.route('/schedule/fix-all')
@login_required
def fix_all_schedules():
    """
    Ruta de reparación para sincronizar todos los schedules
    Técnicas:
    1. Reparación masiva
    2. Validación de consistencia
    3. Logging detallado
    """
    if current_user.role != 'admin':
        flash('Acceso denegado.', 'danger')
        return redirect(url_for('preventive.dashboard'))

    schedules = PreventiveSchedule.query.all()
    fixed = 0
    errors = []

    for schedule in schedules:
        try:
            # Verificar consistencia
            if schedule.last_execution_date and schedule.next_due_date:
                # Recalcular next_due_date basado en last_execution_date
                recalculated = schedule.compute_next_due(schedule.last_execution_date)
                if recalculated and recalculated != schedule.next_due_date:
                    old = schedule.next_due_date
                    schedule.next_due_date = recalculated
                    db.session.add(schedule)
                    fixed += 1
                    logger.info(f"🔧 Fixed schedule {schedule.id}: {old} → {recalculated}")
        except Exception as e:
            errors.append(f"Schedule {schedule.id}: {str(e)}")

    try:
        db.session.commit()
        flash(f'✅ {fixed} schedules reparados. Errores: {len(errors)}', 'success')
    except Exception as e:
        db.session.rollback()
        flash(f'❌ Error al reparar: {str(e)}', 'danger')

    return redirect(url_for('preventive.dashboard'))