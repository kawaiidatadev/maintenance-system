from flask_login import login_required, current_user
from werkzeug.security import generate_password_hash
from app import db
from app.models.user import User
from flask import Blueprint, render_template, request, redirect, url_for, flash, jsonify
admin_bp = Blueprint('admin', __name__, url_prefix='/admin')


def admin_required(func):
    """Decorador para requerir rol admin"""
    from functools import wraps
    @wraps(func)
    def decorated_view(*args, **kwargs):
        if not current_user.is_authenticated or current_user.role != 'admin':
            flash('Acceso denegado. Se requieren permisos de administrador.', 'danger')
            return redirect(url_for('dashboard.index'))
        return func(*args, **kwargs)
    return decorated_view


@admin_bp.route('/users')
@login_required
@admin_required
def users():
    users = User.query.all()
    return render_template('admin/users.html', users=users)


@admin_bp.route('/users/create', methods=['POST'])
@login_required
@admin_required
def create_user():
    username = request.form.get('username')
    email = request.form.get('email')
    password = request.form.get('password')
    area = request.form.get('area')
    role = request.form.get('role')

    if User.query.filter_by(username=username).first():
        flash('El nombre de usuario ya existe', 'danger')
        return redirect(url_for('admin.users'))

    if User.query.filter_by(email=email).first():
        flash('El email ya está registrado', 'danger')
        return redirect(url_for('admin.users'))

    user = User(
        username=username,
        email=email,
        password_hash=generate_password_hash(password),
        role=role,
        area=area,
        is_active=True
    )
    db.session.add(user)
    db.session.commit()

    # Guardar correo alternativo si se proporcionó
    alternative_email = request.form.get('alternative_email')
    if alternative_email:
        from app.models.user_email_override import UserEmailOverride
        override = UserEmailOverride(user_id=user.id, alternative_email=alternative_email)
        db.session.add(override)
        db.session.commit()

    flash(f'Usuario {username} creado exitosamente', 'success')

    if '@gmail.com' not in email.lower():
        flash('⚠️ Advertencia: Las notificaciones por correo podrían no llegar a cuentas que no sean Gmail.', 'warning')

    return redirect(url_for('admin.users'))


@admin_bp.route('/users/edit/<int:id>', methods=['GET', 'POST'])
@login_required
@admin_required
def edit_user(id):
    user = User.query.get_or_404(id)
    from app.models.user_email_override import UserEmailOverride
    override = UserEmailOverride.query.filter_by(user_id=user.id).first()
    alternative_email = override.alternative_email if override else ''

    if request.method == 'POST':
        new_username = request.form.get('username')
        new_email = request.form.get('email')
        new_role = request.form.get('role')
        user.area = request.form.get('area')
        new_is_active = 'is_active' in request.form
        new_alternative_email = request.form.get('alternative_email')

        # Validar email único
        existing = User.query.filter(User.email == new_email, User.id != user.id).first()
        if existing:
            flash('El correo electrónico ya está registrado por otro usuario.', 'danger')
            return redirect(url_for('admin.edit_user', id=id))

        user.username = new_username
        user.email = new_email
        user.role = new_role
        user.is_active = new_is_active

        new_password = request.form.get('password')
        if new_password and new_password.strip():
            user.password_hash = generate_password_hash(new_password)
            flash('Contraseña actualizada', 'info')

        # Guardar o actualizar correo alternativo
        if new_alternative_email:
            if override:
                override.alternative_email = new_alternative_email
            else:
                override = UserEmailOverride(user_id=user.id, alternative_email=new_alternative_email)
                db.session.add(override)
        else:
            if override:
                db.session.delete(override)

        db.session.commit()
        flash(f'Usuario {user.username} actualizado', 'success')

        if '@gmail.com' not in new_email.lower():
            flash('⚠️ Advertencia: Las notificaciones por correo podrían no llegar a cuentas que no sean Gmail.',
                  'warning')

        return redirect(url_for('admin.users'))

    return render_template('admin/edit_user.html', user=user, alternative_email=alternative_email)


# ============================================
# GESTIÓN DE ÁREAS
# ============================================

@admin_bp.route('/areas')
@login_required
@admin_required
def areas():
    from app.models.areas import Area
    areas = Area.query.all()
    users = User.query.all()
    return render_template('admin/areas.html', areas=areas, users=users)


@admin_bp.route('/area/create', methods=['POST'])
@login_required
@admin_required
def create_area():
    from app.models.areas import Area
    name = request.form.get('name')
    parent_id = request.form.get('parent_id')
    description = request.form.get('description')

    area = Area(name=name, parent_id=parent_id if parent_id else None, description=description)
    db.session.add(area)
    db.session.commit()
    flash('Área creada correctamente', 'success')
    return redirect(url_for('admin.areas'))


@admin_bp.route('/area/<int:id>')
@login_required
@admin_required
def get_area(id):
    from app.models.areas import Area
    area = Area.query.get_or_404(id)
    return jsonify({
        'id': area.id,
        'name': area.name,
        'parent_id': area.parent_id,
        'description': area.description
    })


@admin_bp.route('/area/edit/<int:id>', methods=['POST'])
@login_required
@admin_required
def edit_area(id):
    from app.models.areas import Area
    area = Area.query.get_or_404(id)
    area.name = request.form.get('name')
    area.parent_id = request.form.get('parent_id') or None
    area.description = request.form.get('description')
    db.session.commit()
    flash('Área actualizada', 'success')
    return redirect(url_for('admin.areas'))


@admin_bp.route('/area/toggle/<int:id>', methods=['POST'])
@login_required
@admin_required
def toggle_area(id):
    from app.models.areas import Area
    area = Area.query.get_or_404(id)
    area.is_active = not area.is_active
    db.session.commit()
    return jsonify({'success': True})


@admin_bp.route('/area/<int:id>/responsibles')
@login_required
@admin_required
def get_area_responsibles(id):
    from app.models.areas import AreaResponsible
    responsables = AreaResponsible.query.filter_by(area_id=id, is_active=True).all()
    result = {'leaders': [], 'supervisors': [], 'managers': []}
    for r in responsables:
        data = {'id': r.id, 'user_id': r.user_id, 'username': r.user.username, 'email': r.user.email}
        if r.position == 'line_leader':
            result['leaders'].append(data)
        elif r.position == 'supervisor':
            result['supervisors'].append(data)
        elif r.position == 'manager':
            result['managers'].append(data)
    return jsonify(result)


@admin_bp.route('/area/responsible/add', methods=['POST'])
@login_required
@admin_required
def add_area_responsible():
    from app.models.areas import AreaResponsible
    data = request.get_json()
    existing = AreaResponsible.query.filter_by(
        area_id=data['area_id'],
        user_id=data['user_id'],
        position=data['position']
    ).first()
    if existing:
        return jsonify({'success': False, 'error': 'Ya existe esta asignación'})

    responsible = AreaResponsible(
        area_id=data['area_id'],
        user_id=data['user_id'],
        position=data['position']
    )
    db.session.add(responsible)
    db.session.commit()
    return jsonify({'success': True})


@admin_bp.route('/area/responsible/remove', methods=['POST'])
@login_required
@admin_required
def remove_area_responsible():
    from app.models.areas import AreaResponsible
    data = request.get_json()
    responsible = AreaResponsible.query.get(data['responsible_id'])
    if responsible:
        db.session.delete(responsible)
        db.session.commit()
    return jsonify({'success': True})

@admin_bp.route('/users/delete/<int:id>', methods=['POST'])
@login_required
@admin_required
def delete_user(id):
    user = User.query.get_or_404(id)

    if user.id == current_user.id:
        flash('No puedes eliminar tu propio usuario', 'danger')
        return redirect(url_for('admin.users'))

    # ============================================
    # Eliminar registros relacionados para evitar errores de integridad
    # ============================================
    try:
        # 1. Participantes de minutas
        from app.blueprints.minutes.models import MinuteParticipant
        MinuteParticipant.query.filter_by(user_id=user.id).delete()

        # 2. Responsables de tareas en minutas
        from app.blueprints.minutes.models import TaskResponsible
        TaskResponsible.query.filter_by(user_id=user.id).delete()

        # 3. Progreso individual de tareas
        from app.blueprints.minutes.models import TaskUserProgress
        TaskUserProgress.query.filter_by(user_id=user.id).delete()

        # 4. Comentarios de minutas
        from app.blueprints.minutes.models import MinuteComment
        MinuteComment.query.filter_by(user_id=user.id).delete()

        # 5. Comentarios de tareas
        from app.blueprints.minutes.models import TaskComment
        TaskComment.query.filter_by(user_id=user.id).delete()

        # 6. Historial de tareas (TaskHistory)
        from app.blueprints.minutes.models import TaskHistory
        TaskHistory.query.filter_by(user_id=user.id).delete()

        # 7. Notificaciones del usuario
        from app.models.notification import Notification
        Notification.query.filter_by(user_id=user.id).delete()

        # 8. Preferencias de notificaciones
        from app.models.user_notification_preference import UserNotificationPreference
        UserNotificationPreference.query.filter_by(user_id=user.id).delete()

        # 9. Correo alternativo (ya se borrará por cascade, pero lo eliminamos manualmente)
        from app.models.user_email_override import UserEmailOverride
        UserEmailOverride.query.filter_by(user_id=user.id).delete()

        # 10. Movimientos de stock (si el usuario hizo movimientos)
        from app.blueprints.spare_parts.models import SparePartMovement
        SparePartMovement.query.filter_by(performed_by_id=user.id).delete()

        # 11. Alertas de stock resueltas por el usuario
        from app.blueprints.spare_parts.models import StockAlert
        StockAlert.query.filter_by(resolved_by_id=user.id).update({'resolved_by_id': None})

        # Finalmente, eliminar el usuario
        db.session.delete(user)
        db.session.commit()

        flash(f'Usuario {user.username} eliminado correctamente', 'success')
    except Exception as e:
        db.session.rollback()
        flash(f'Error al eliminar el usuario: {str(e)}', 'danger')


    return redirect(url_for('admin.users'))

@admin_bp.route('/area/delete/<int:id>', methods=['POST'])
@login_required
@admin_required
def delete_area(id):
    from app.models.areas import Area, AreaResponsible
    area = Area.query.get_or_404(id)
    try:
        # Eliminar manualmente los responsables (evita el problema de NULL)
        AreaResponsible.query.filter_by(area_id=area.id).delete()
        db.session.delete(area)
        db.session.commit()
        return jsonify({'success': True})
    except Exception as e:
        db.session.rollback()
        return jsonify({'success': False, 'error': str(e)})