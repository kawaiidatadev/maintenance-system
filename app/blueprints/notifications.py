from flask import Blueprint, render_template, request, redirect, url_for, flash, jsonify
from flask_login import login_required, current_user
from app import db
from app.models.notification import Notification
from app.models.notification_rule import NotificationRule
from app.models.user_notification_preference import UserNotificationPreference
from app.utils import time_ago

notifications_bp = Blueprint('notifications', __name__, url_prefix='/notifications')


@notifications_bp.route('/')
@login_required
def index():
    page = request.args.get('page', 1, type=int)
    notifications = Notification.query.filter_by(user_id=current_user.id) \
        .order_by(Notification.created_at.desc()) \
        .paginate(page=page, per_page=20, error_out=False)
    return render_template('notifications/index.html', notifications=notifications)


@notifications_bp.route('/mark_read/<int:id>')
@login_required
def mark_read(id):
    notif = Notification.query.get_or_404(id)
    if notif.user_id != current_user.id:
        flash('No tienes permiso', 'danger')
        return redirect(url_for('notifications.index'))
    notif.mark_as_read()
    return redirect(request.referrer or url_for('notifications.index'))


@notifications_bp.route('/api/recent')
@login_required
def api_recent_notifications():
    """Retorna las últimas 5 notificaciones y el conteo de no leídas en JSON."""
    unread_count = Notification.query.filter_by(user_id=current_user.id, is_read=False).count()
    recent = Notification.query.filter_by(user_id=current_user.id).order_by(
        Notification.created_at.desc()).limit(5).all()
    data = {
        'unread_count': unread_count,
        'notifications': [
            {
                'id': n.id,
                'title': n.title,
                'message': n.message[:80] if n.message else '',
                'link': n.link,
                'time_ago': time_ago(n.created_at),
                'is_read': n.is_read,
                'event_type': n.rule.event_type if n.rule else None
            } for n in recent
        ]
    }
    return jsonify(data)


@notifications_bp.route('/preferences', methods=['GET', 'POST'])
@login_required
def preferences():
    if request.method == 'POST':
        rules = NotificationRule.query.filter_by(is_active=True).all()
        for rule in rules:
            pref = UserNotificationPreference.query.filter_by(user_id=current_user.id, rule_id=rule.id).first()
            if not pref:
                pref = UserNotificationPreference(user_id=current_user.id, rule_id=rule.id)
                db.session.add(pref)
            pref.is_enabled = f'rule_{rule.id}_enabled' in request.form
            pref.channel_email = f'rule_{rule.id}_email' in request.form
            custom_priority = request.form.get(f'rule_{rule.id}_priority')
            pref.custom_priority = custom_priority if custom_priority else None
        db.session.commit()
        flash('Preferencias guardadas', 'success')
        return redirect(url_for('notifications.preferences'))

    # Obtener todas las reglas activas
    all_rules = NotificationRule.query.filter_by(is_active=True).all()

    # Clasificar por tipo de evento
    corrective_rules = []
    preventive_rules = []
    line_stop_rules = []

    for rule in all_rules:
        if rule.event_type.startswith('work_order_') or rule.event_type == 'equipment_life_critical':
            corrective_rules.append(rule)
        elif rule.event_type.startswith('preventive_'):
            preventive_rules.append(rule)
        elif rule.event_type.startswith('line_stop_'):
            line_stop_rules.append(rule)
        # Otros eventos (si los hay) se ignoran o podrían ir a una cuarta categoría

    # Obtener preferencias del usuario
    user_prefs = {}
    for rule in all_rules:
        pref = UserNotificationPreference.query.filter_by(user_id=current_user.id, rule_id=rule.id).first()
        if not pref:
            pref = UserNotificationPreference(user_id=current_user.id, rule_id=rule.id, is_enabled=True,
                                              channel_in_app=True)
            db.session.add(pref)
            db.session.commit()
        user_prefs[rule.id] = pref

    return render_template('notifications/preferences.html',
                           corrective_rules=corrective_rules,
                           preventive_rules=preventive_rules,
                           line_stop_rules=line_stop_rules,
                           user_prefs=user_prefs)


@notifications_bp.route('/mark_all_read')
@login_required
def mark_all_read():
    Notification.query.filter_by(user_id=current_user.id, is_read=False).update({'is_read': True})
    db.session.commit()
    flash('Todas las notificaciones marcadas como leídas', 'success')
    return redirect(request.referrer or url_for('notifications.index'))


@notifications_bp.route('/clear_dropdown')
@login_required
def clear_dropdown():
    Notification.query.filter_by(user_id=current_user.id, is_read=True).delete()
    db.session.commit()
    flash('Notificaciones leídas eliminadas', 'success')
    return redirect(request.referrer or url_for('notifications.index'))


@notifications_bp.route('/clear_all')
@login_required
def clear_all():
    flash('Función deshabilitada por seguridad', 'danger')
    return redirect(request.referrer or url_for('notifications.index'))


@notifications_bp.route('/enable_push', methods=['POST'])
@login_required
def enable_push():
    """Endpoint para registrar que el usuario activó notificaciones"""
    from app.models.setting import Setting
    # Aquí podrías guardar una preferencia del usuario
    return jsonify({'success': True})

