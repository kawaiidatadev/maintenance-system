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
    notifications = Notification.query.filter_by(user_id=current_user.id).filter(Notification.in_app.isnot(False)) \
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


@notifications_bp.route('/abrir/<int:id>')
@login_required
def open_notification(id):
    """Clic en un aviso: lo marca como leído y abre su registro en ESTA misma SAMI (mismo equipo y puerto)."""
    notif = Notification.query.get_or_404(id)
    if notif.user_id != current_user.id:
        flash('No tienes permiso', 'danger')
        return redirect(url_for('notifications.index'))
    if not notif.is_read:
        notif.mark_as_read()
    return redirect(notif.local_link or url_for('notifications.index'))


@notifications_bp.route('/api/recent')
@login_required
def api_recent_notifications():
    """Retorna las últimas 5 notificaciones y el conteo de no leídas en JSON."""
    unread_count = Notification.query.filter_by(user_id=current_user.id, is_read=False).filter(
        Notification.in_app.isnot(False)).count()
    recent = Notification.query.filter_by(user_id=current_user.id).filter(Notification.in_app.isnot(False)).order_by(
        Notification.created_at.desc()).limit(5).all()
    data = {
        'unread_count': unread_count,
        'notifications': [
            {
                'id': n.id,
                'title': n.title,
                'message': n.message[:80] if n.message else '',
                'link': url_for('notifications.open_notification', id=n.id) if n.link else None,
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
    """Mis notificaciones (v2.21): cada persona elige campanita, correo y resumen diario dentro de lo que permite
    la empresa. Sin elegir, recibe lo que la empresa marcó por defecto."""
    from app.core.notification_catalog import EMAIL_MODES, grouped_rules
    from app.services.notify_prefs import effective
    groups = grouped_rules(active_only=True)
    if request.method == 'POST':
        for _key, _name, _icon, items in groups:
            for ev, rule in items:
                k = f'rule_{rule.id}_'
                if (k + 'seen') not in request.form:
                    continue
                pref = UserNotificationPreference.query.filter_by(user_id=current_user.id, rule_id=rule.id).first()
                if not pref:
                    pref = UserNotificationPreference(user_id=current_user.id, rule_id=rule.id)
                    db.session.add(pref)
                bell = bool(request.form.get(k + 'bell')) or bool(rule.mandatory)
                email = bool(request.form.get(k + 'email'))
                pref.channel_in_app = bell
                pref.channel_email = email
                pref.is_enabled = bell or email
                mode = request.form.get(k + 'mode')
                pref.email_mode = mode if mode in EMAIL_MODES else None
        db.session.commit()
        flash('Tus preferencias de avisos quedaron guardadas.', 'success')
        return redirect(url_for('notifications.preferences'))

    prefs = {p.rule_id: p for p in UserNotificationPreference.query.filter_by(user_id=current_user.id).all()}
    rows = []
    for key, name, icon, items in groups:
        out = []
        for ev, rule in items:
            pref = prefs.get(rule.id)
            eff = effective(current_user, rule, pref=pref, has_pref=pref is not None)
            out.append((ev, rule, eff, pref))
        rows.append((key, name, icon, out))
    return render_template('notifications/preferences.html', groups=rows, email_modes=EMAIL_MODES,
                           has_email=bool(current_user.email))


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

