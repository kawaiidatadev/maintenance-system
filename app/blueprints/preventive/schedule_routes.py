# app/blueprints/preventive/schedule_routes.py

from flask import render_template, redirect, url_for, flash, request, jsonify
from flask_login import login_required, current_user
from app import db
from app.models.preventive_schedule import PreventiveSchedule, ScheduleHistory
from app.models.equipment import Equipment
from app.blueprints.preventive import preventive_bp
from app.blueprints.preventive.forms import UpdateExecutionDateForm
from datetime import datetime


@preventive_bp.route('/schedule/<int:schedule_id>/edit-date', methods=['GET', 'POST'])
@login_required
def edit_schedule_date(schedule_id):
    """Editar la fecha de ejecución de un mantenimiento preventivo"""
    schedule = PreventiveSchedule.query.get_or_404(schedule_id)
    form = UpdateExecutionDateForm()

    # ============================================================
    # 🔥 OBTENER EQUIPO: primero desde schedule, si no del grupo
    # ============================================================
    equipment = schedule.equipment
    if not equipment and schedule.group:
        # schedule.group.equipments es una lista, usar [0] si existe
        equipments_list = list(schedule.group.equipments)
        equipment = equipments_list[0] if equipments_list else None

    if request.method == 'GET':
        if schedule.last_execution_date:
            form.execution_date.data = schedule.last_execution_date
        if schedule.next_due_date:
            form.manual_next_date.data = schedule.next_due_date

    if form.validate_on_submit():
        new_date = form.execution_date.data
        notes = form.notes.data or ''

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
                schedule.update_execution_date(new_date, current_user.id, notes)
                flash(
                    f'✅ Fecha actualizada correctamente. Próximo mantenimiento: {schedule.next_due_date.strftime("%d/%m/%Y")}',
                    'success')

            db.session.commit()
            return redirect(url_for('preventive.dashboard'))

        except Exception as e:
            db.session.rollback()
            flash(f'❌ Error al actualizar: {str(e)}', 'danger')

    return render_template('preventive/edit_schedule_date.html',
                           schedule=schedule,
                           form=form,
                           equipment=equipment,
                           group=schedule.group)


@preventive_bp.route('/schedule/<int:schedule_id>/history')
@login_required
def schedule_history(schedule_id):
    schedule = PreventiveSchedule.query.get_or_404(schedule_id)
    history = schedule.history.order_by(ScheduleHistory.changed_at.desc()).all()

    # ============================================================
    # 🔥 OBTENER EQUIPO: igual que en edit_schedule_date
    # ============================================================
    equipment = schedule.equipment
    if not equipment and schedule.group:
        equipments_list = list(schedule.group.equipments)
        equipment = equipments_list[0] if equipments_list else None

    return render_template('preventive/schedule_history.html',
                           schedule=schedule,
                           history=history,
                           equipment=equipment,
                           group=schedule.group)


@preventive_bp.route('/schedule/<int:schedule_id>/history/api')
@login_required
def schedule_history_api(schedule_id):
    schedule = PreventiveSchedule.query.get_or_404(schedule_id)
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
def bulk_update_schedule():
    schedule_ids = request.form.getlist('schedule_ids')
    action = request.form.get('action')
    days = int(request.form.get('days', 7))
    notes = request.form.get('notes', '')

    if not schedule_ids:
        flash('❌ No se seleccionaron tareas.', 'danger')
        return redirect(url_for('preventive.dashboard'))

    count = 0
    for sid in schedule_ids:
        schedule = PreventiveSchedule.query.get(sid)
        if schedule:
            if action == 'postpone':
                schedule.postpone(days, current_user.id, notes)
            elif action == 'complete':
                schedule.mark_as_executed(current_user.id, datetime.now(), notes)
            count += 1

    db.session.commit()
    flash(f'✅ {count} tareas actualizadas correctamente.', 'success')
    return redirect(url_for('preventive.dashboard'))