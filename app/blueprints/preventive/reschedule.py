"""Reprogramación individual y masiva de los equipos de un grupo preventivo."""
from datetime import datetime

from flask import flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required

from app import db
from app.blueprints.preventive import preventive_bp
from app.models.frequency_group import FrequencyGroup
from app.models.preventive_schedule import PreventiveSchedule, ScheduleHistory
from app.services import schedule_service
from app.services.common import roles_required


@preventive_bp.route('/groups/<int:group_id>/reschedule', methods=['GET', 'POST'])
@login_required
@roles_required('supervisor')
def group_reschedule(group_id):
    group = FrequencyGroup.query.get_or_404(group_id)
    schedule_service.sync_group_schedules(group)

    if request.method == 'POST':
        mode = request.form.get('mode')
        from app.core.settings_schema import cfg
        reason = (request.form.get('reason') or '').strip()
        if cfg('preventive.require_reason') and not reason:
            flash('Indica el motivo de la reprogramación (queda en el histórico).', 'danger')
            return redirect(request.url)

        changed = []
        if mode == 'individual':
            for schedule in schedule_service.active_schedules_query().filter(
                    PreventiveSchedule.group_id == group.id).all():
                value = request.form.get(f'date_{schedule.id}')
                if not value:
                    continue
                try:
                    new_date = datetime.strptime(value, '%Y-%m-%d')
                except ValueError:
                    continue
                if schedule_service.reschedule(schedule, current_user.id, new_date=new_date, reason=reason):
                    changed.append(schedule)
            db.session.commit()
        else:
            selected = [int(x) for x in request.form.getlist('equipment_ids') if x.isdigit()]
            if not selected:
                flash('Selecciona al menos un equipo para la reprogramación masiva.', 'danger')
                return redirect(request.url)
            new_date = shift = None
            if mode == 'bulk_date':
                try:
                    new_date = datetime.strptime(request.form.get('new_date', ''), '%Y-%m-%d')
                except ValueError:
                    flash('Fecha inválida.', 'danger')
                    return redirect(request.url)
            elif mode == 'bulk_shift':
                try:
                    shift = int(request.form.get('shift_days', '0'))
                except ValueError:
                    shift = 0
                if shift == 0:
                    flash('Indica cuántos días desplazar (puede ser negativo para adelantar).', 'danger')
                    return redirect(request.url)
                if abs(shift) > cfg('preventive.max_postpone_days'):
                    flash(f"El máximo permitido es {cfg('preventive.max_postpone_days')} días.", 'danger')
                    return redirect(request.url)
            else:
                flash('Modo de reprogramación no válido.', 'danger')
                return redirect(request.url)
            changed = schedule_service.reschedule_group(group, current_user.id, new_date=new_date,
                                                        shift_days=shift, reason=reason,
                                                        equipment_ids=selected)

        if changed:
            schedule_service.notify_rescheduled(changed, reason, actor_id=current_user.id)
            flash(f'Se reprogramaron {len(changed)} equipo(s).', 'success')
        else:
            flash('No hubo cambios de fecha.', 'info')
        return redirect(url_for('preventive.group_reschedule', group_id=group.id))

    schedules = schedule_service.active_schedules_query().filter(
        PreventiveSchedule.group_id == group.id).order_by(PreventiveSchedule.next_due_date).all()
    rows = [(s, *schedule_service.status_for(s)) for s in schedules]
    history = (ScheduleHistory.query.filter(ScheduleHistory.schedule_id.in_([s.id for s in schedules] or [0]))
               .order_by(ScheduleHistory.changed_at.desc()).limit(30).all())
    return render_template('preventive/reschedule.html', group=group, rows=rows, history=history)
