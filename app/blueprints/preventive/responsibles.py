from flask import render_template, flash, redirect, url_for, request
from flask_login import login_required, current_user
from app import db
from app.blueprints.preventive import preventive_bp
from app.models.preventive_activity import PreventiveActivity
from app.models.frequency_group import FrequencyGroup
from app.models.user import User
from app.models.activity_responsible import ActivityResponsible
from app.models.notification_rule import NotificationRule
from app.notifications_helper import create_notification


@preventive_bp.route('/activity/<int:activity_id>/responsibles', methods=['GET'])
@login_required
def activity_responsibles(activity_id):
    """Página de gestión de responsables para una actividad."""
    activity = PreventiveActivity.query.get_or_404(activity_id)
    group = FrequencyGroup.query.get(activity.group_id)
    if not group:
        flash('La actividad no pertenece a un grupo.', 'danger')
        return redirect(url_for('preventive.groups_list'))

    all_users = User.query.filter_by(is_active=True).order_by(User.username).all()
    current_responsibles = [r.user for r in activity.responsibles]

    return render_template('preventive/activity_responsibles.html',
                           activity=activity,
                           group=group,
                           all_users=all_users,
                           current_responsibles=current_responsibles)


@preventive_bp.route('/activity/<int:activity_id>/responsibles/add', methods=['POST'])
@login_required
def activity_add_responsible(activity_id):
    """Agrega uno o varios responsables a una actividad."""
    activity = PreventiveActivity.query.get_or_404(activity_id)
    user_ids = request.form.getlist('user_ids')
    if not user_ids:
        flash('Debe seleccionar al menos un usuario.', 'warning')
        return redirect(url_for('preventive.activity_responsibles', activity_id=activity_id))

    added = 0
    for uid in user_ids:
        # Evitar duplicados
        existing = ActivityResponsible.query.filter_by(activity_id=activity.id, user_id=uid).first()
        if not existing:
            resp = ActivityResponsible(
                activity_id=activity.id,
                user_id=int(uid),
                assigned_by_id=current_user.id
            )
            db.session.add(resp)
            added += 1

            # 🔥 NOTIFICACIÓN DIRECTA (sin filtro de roles)
            # Usamos event_type='activity_responsible_assigned' para tracking
            # pero la notificación se envía directamente al usuario asignado
            create_notification(
                user_id=int(uid),
                title=f"📋 Asignado a actividad preventiva",
                message=f"Has sido asignado como responsable de la actividad '{activity.name}' en el grupo '{activity.group.name}'.",
                event_type='activity_responsible_assigned',
                related_id=activity.id,
                link=url_for('preventive.group_activities', group_id=activity.group_id, _external=True)
            )

    db.session.commit()
    flash(f'Se agregaron {added} responsable(s) a la actividad.', 'success')
    return redirect(url_for('preventive.activity_responsibles', activity_id=activity_id))


@preventive_bp.route('/activity/<int:activity_id>/responsibles/remove/<int:user_id>', methods=['POST'])
@login_required
def activity_remove_responsible(activity_id, user_id):
    """Elimina un responsable de una actividad."""
    resp = ActivityResponsible.query.filter_by(activity_id=activity_id, user_id=user_id).first_or_404()
    activity = resp.activity
    db.session.delete(resp)
    db.session.commit()
    flash('Responsable eliminado.', 'info')
    return redirect(url_for('preventive.activity_responsibles', activity_id=activity_id))


@preventive_bp.route('/group/<int:group_id>/responsibles/assign-all', methods=['POST'])
@login_required
def group_assign_responsibles_all(group_id):
    """Asigna los mismos responsables a todas las actividades activas del grupo."""
    group = FrequencyGroup.query.get_or_404(group_id)
    user_ids = request.form.getlist('user_ids')
    if not user_ids:
        flash('Debe seleccionar al menos un usuario.', 'warning')
        return redirect(url_for('preventive.groups_list'))

    activities = [act for act in group.activities if act.is_active]
    if not activities:
        flash('El grupo no tiene actividades activas.', 'warning')
        return redirect(url_for('preventive.groups_list'))

    total_added = 0
    for act in activities:
        for uid in user_ids:
            existing = ActivityResponsible.query.filter_by(activity_id=act.id, user_id=uid).first()
            if not existing:
                resp = ActivityResponsible(
                    activity_id=act.id,
                    user_id=int(uid),
                    assigned_by_id=current_user.id
                )
                db.session.add(resp)
                total_added += 1

                # 🔥 NOTIFICACIÓN DIRECTA (sin filtro de roles)
                create_notification(
                    user_id=int(uid),
                    title=f"📋 Asignado a actividad preventiva",
                    message=f"Has sido asignado como responsable de la actividad '{act.name}' en el grupo '{group.name}'.",
                    event_type='activity_responsible_assigned',
                    related_id=act.id,
                    link=url_for('preventive.group_activities', group_id=group_id, _external=True)
                )

    db.session.commit()
    flash(f'Se asignaron responsables a {len(activities)} actividad(es) del grupo.', 'success')
    return redirect(url_for('preventive.group_activities', group_id=group_id))