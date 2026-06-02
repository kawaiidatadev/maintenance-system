from flask import Blueprint, render_template, request, redirect, url_for, flash, jsonify
from flask_login import login_required, current_user
from werkzeug.security import generate_password_hash
from app import db
from app.models.user import User
from app.models.areas import Area
from app.decorators import check_limit
from app.services.license_service import LicenseService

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


# ============================================
# GESTIÓN DE USUARIOS
# ============================================

@admin_bp.route('/users')
@login_required
@admin_required
def users():
    users = User.query.filter_by(is_active=True).order_by(User.username).all()
    areas = Area.query.filter_by(is_active=True).order_by(Area.name).all()

    # Información de licencia para el template
    is_unlimited = LicenseService.is_unlimited()
    remaining_users = LicenseService.get_remaining('users')
    users_percent = LicenseService.get_usage_percent('users')

    return render_template('admin/users.html',
                           users=users,
                           areas=areas,
                           is_unlimited=is_unlimited,
                           remaining_users=remaining_users,
                           users_percent=users_percent)


@admin_bp.route('/users/inactive')
@login_required
@admin_required
def inactive_users():
    users = User.query.filter_by(is_active=False).order_by(User.username).all()
    return render_template('admin/inactive_users.html', users=users)


@admin_bp.route('/users/create', methods=['POST'])
@login_required
@admin_required
@check_limit('users', redirect_url='admin.users')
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

    # Incrementar contador de usuarios
    LicenseService.increment_count('users')

    # Mostrar advertencia si quedan pocos usuarios disponibles
    remaining = LicenseService.get_remaining('users')
    if remaining <= 1 and remaining > 0 and not LicenseService.is_unlimited():
        flash(f'⚠️ Te queda {remaining} usuario disponible en el plan gratuito. Considera actualizar a ilimitado.',
              'info')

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
    areas = Area.query.filter_by(is_active=True).order_by(Area.name).all()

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

    return render_template('admin/edit_user.html', user=user, alternative_email=alternative_email, areas=areas)


@admin_bp.route('/users/delete/<int:id>', methods=['POST'])
@login_required
@admin_required
def delete_user(id):
    user = User.query.get_or_404(id)
    print(
        f"🔍 DEBUG: Intento de desactivar usuario ID={id}, username={user.username}, is_active actual={user.is_active}")

    if user.id == current_user.id:
        flash('No puedes desactivar tu propio usuario', 'danger')
        print("❌ DEBUG: Usuario intentó desactivarse a sí mismo")
        return redirect(url_for('admin.users'))

    try:
        # Soft delete: solo desactivar el usuario, no eliminar físicamente
        user.is_active = False
        db.session.commit()

        # Decrementar contador de usuarios (solo si se desactiva, no se elimina físicamente)
        LicenseService.decrement_count('users')

        print(f"✅ DEBUG: Usuario {user.username} (ID={user.id}) desactivado correctamente (soft delete)")
        flash(f'Usuario {user.username} ha sido desactivado. No aparecerá en listados activos.', 'success')
    except Exception as e:
        db.session.rollback()
        print(f"❌ ERROR al desactivar usuario {user.username}: {str(e)}")
        flash(f'Error al desactivar el usuario: {str(e)}', 'danger')

    return redirect(url_for('admin.users'))


@admin_bp.route('/users/restore/<int:id>', methods=['POST'])
@login_required
@admin_required
def restore_user(id):
    user = User.query.get_or_404(id)
    user.is_active = True
    db.session.commit()

    # Incrementar contador nuevamente al restaurar
    LicenseService.increment_count('users')

    flash(f'Usuario {user.username} reactivado correctamente', 'success')
    return redirect(url_for('admin.users'))


# ============================================
# GESTIÓN DE ÁREAS
# ============================================

@admin_bp.route('/areas')
@login_required
@admin_required
def areas():
    from app.models.areas import AreaResponsible
    # Cargar también la relación 'parent' para evitar consultas N+1
    areas = Area.query.options(db.joinedload(Area.parent)).all()
    users = User.query.filter_by(is_active=True).order_by(User.username).all()
    return render_template('admin/areas.html', areas=areas, users=users)


@admin_bp.route('/area/create', methods=['POST'])
@login_required
@admin_required
def create_area():
    name = request.form.get('name')
    parent_id = request.form.get('parent_id')
    description = request.form.get('description')

    # Convertir parent_id a None si es vacío
    if parent_id and parent_id != '':
        parent_id = int(parent_id)
    else:
        parent_id = None

    area = Area(name=name, parent_id=parent_id, description=description)
    db.session.add(area)
    db.session.commit()
    flash('Área creada correctamente', 'success')
    return redirect(url_for('admin.areas'))


@admin_bp.route('/area/<int:id>')
@login_required
@admin_required
def get_area(id):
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
    area = Area.query.get_or_404(id)
    new_parent_id = request.form.get('parent_id')

    # Validar que no se asigne a sí mismo como padre
    if new_parent_id and new_parent_id != '':
        new_parent_id = int(new_parent_id)
        if new_parent_id == area.id:
            flash('No se puede asignar un área como padre de sí misma', 'danger')
            return redirect(url_for('admin.areas'))
    else:
        new_parent_id = None

    area.name = request.form.get('name')
    area.parent_id = new_parent_id
    area.description = request.form.get('description')
    db.session.commit()
    flash('Área actualizada', 'success')
    return redirect(url_for('admin.areas'))


@admin_bp.route('/area/toggle/<int:id>', methods=['POST'])
@login_required
@admin_required
def toggle_area(id):
    area = Area.query.get_or_404(id)
    area.is_active = not area.is_active
    db.session.commit()
    return jsonify({'success': True})


@admin_bp.route('/area/delete/<int:id>', methods=['POST'])
@login_required
@admin_required
def delete_area(id):
    from app.models.areas import AreaResponsible
    print(f"🔍 DEBUG: Eliminando área ID={id}")

    try:
        area = Area.query.get(id)
        if not area:
            return jsonify({'success': False, 'error': 'Área no encontrada'})

        # 1. Eliminar responsables del área actual
        deleted_responsibles = AreaResponsible.query.filter_by(area_id=area.id).delete()
        print(f"📊 Responsables eliminados: {deleted_responsibles}")

        # 2. Eliminar subáreas (solo un nivel, sin recursión profunda)
        children = Area.query.filter_by(parent_id=area.id).all()
        print(f"📊 Subáreas encontradas (primer nivel): {len(children)}")

        for child in children:
            # Eliminar responsables de la subárea
            AreaResponsible.query.filter_by(area_id=child.id).delete()
            # Eliminar la subárea
            db.session.delete(child)

        # 3. Eliminar el área principal
        db.session.delete(area)
        db.session.commit()

        print(f"✅ Área {id} eliminada correctamente")
        return jsonify({'success': True})

    except Exception as e:
        db.session.rollback()
        print(f"❌ ERROR: {str(e)}")
        import traceback
        traceback.print_exc()
        return jsonify({'success': False, 'error': str(e)})


@admin_bp.route('/area/<int:id>/responsibles')
@login_required
@admin_required
def get_area_responsibles(id):
    from app.models.areas import AreaResponsible
    responsables = AreaResponsible.query.filter_by(area_id=id, is_active=True).all()
    result = {'leaders': [], 'supervisors': [], 'managers': []}
    for r in responsables:
        # Filtrar solo usuarios activos
        if not r.user or not r.user.is_active:
            continue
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
    user_id = data.get('user_id')

    # Verificar que el usuario existe y está activo
    user = User.query.get(user_id)
    if not user or not user.is_active:
        return jsonify({'success': False, 'error': 'El usuario no existe o no está activo'})

    existing = AreaResponsible.query.filter_by(
        area_id=data['area_id'],
        user_id=user_id,
        position=data['position']
    ).first()
    if existing:
        return jsonify({'success': False, 'error': 'Ya existe esta asignación'})

    responsible = AreaResponsible(
        area_id=data['area_id'],
        user_id=user_id,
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