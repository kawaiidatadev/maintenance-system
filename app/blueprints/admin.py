from flask import Blueprint, render_template, request, redirect, url_for, flash, jsonify, current_app
from flask_login import login_required, current_user
from werkzeug.security import generate_password_hash
from werkzeug.utils import secure_filename
from datetime import datetime
import os
from app import db
from app.models.user import User
from app.models.areas import Area
from app.decorators import check_limit
from app.services.license_service import LicenseService
from app.storage import upload_dir, static_path

admin_bp = Blueprint('admin', __name__, url_prefix='/admin')


def line_stops_admin_required(func):
    """Áreas y responsables pertenecen al módulo de Paros de línea: los gestiona su administrador."""
    from functools import wraps

    @wraps(func)
    def decorated_view(*args, **kwargs):
        from app.blueprints.line_stops.membership import can_configure
        if not current_user.is_authenticated or not can_configure(current_user):
            flash('Se requiere ser administrador del módulo de Paros de línea.', 'danger')
            return redirect(url_for('dashboard.index'))
        return func(*args, **kwargs)

    return decorated_view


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
    # Guardar valores del formulario en caso de error
    form_data = {
        'username': request.form.get('username'),
        'email': request.form.get('email'),
        'full_name': request.form.get('full_name', '').strip(),
        'mobile_phone': request.form.get('mobile_phone', '').strip(),
        'phone': request.form.get('phone', '').strip(),
        'department': request.form.get('department', '').strip(),
        'area': request.form.get('area'),
        'role': request.form.get('role', 'tecnico'),
        'hire_date': request.form.get('hire_date'),
        'birth_date': request.form.get('birth_date'),
        'alternative_email': request.form.get('alternative_email', '').strip()
    }

    password = request.form.get('password')

    # Validaciones
    if User.query.filter_by(username=form_data['username']).first():
        flash('El nombre de usuario ya existe', 'danger')
        return redirect(url_for('admin.users'))

    if User.query.filter_by(email=form_data['email']).first():
        flash('El email ya está registrado', 'danger')
        return redirect(url_for('admin.users'))

    if not password or not password.strip():
        flash('La contraseña es obligatoria', 'danger')
        return redirect(url_for('admin.users'))

    # Procesar fechas
    hire_date = None
    birth_date = None

    if form_data['hire_date'] and form_data['hire_date'].strip():
        try:
            hire_date = datetime.strptime(form_data['hire_date'], '%Y-%m-%d').date()
        except ValueError:
            pass

    if form_data['birth_date'] and form_data['birth_date'].strip():
        try:
            birth_date = datetime.strptime(form_data['birth_date'], '%Y-%m-%d').date()
        except ValueError:
            pass

    user = User(
        username=form_data['username'],
        email=form_data['email'],
        password_hash=generate_password_hash(password),
        role=form_data['role'],
        area=form_data['area'] or None,
        full_name=form_data['full_name'] or None,
        phone=form_data['phone'] or None,
        mobile_phone=form_data['mobile_phone'] or None,
        department=form_data['department'] or None,
        hire_date=hire_date,
        birth_date=birth_date,
        is_active=True
    )
    db.session.add(user)
    db.session.commit()

    # Incrementar contador de usuarios
    LicenseService.increment_count('users')

    # Guardar correo alternativo
    if form_data['alternative_email']:
        from app.models.user_email_override import UserEmailOverride
        override = UserEmailOverride(user_id=user.id, alternative_email=form_data['alternative_email'])
        db.session.add(override)
        db.session.commit()

    flash(f'Usuario {form_data["username"]} creado exitosamente', 'success')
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
        # Guardar valores del formulario en caso de error
        form_data = {
            'username': request.form.get('username'),
            'email': request.form.get('email'),
            'full_name': request.form.get('full_name', '').strip(),
            'mobile_phone': request.form.get('mobile_phone', '').strip(),
            'phone': request.form.get('phone', '').strip(),
            'department': request.form.get('department', '').strip(),
            'area': request.form.get('area'),
            'role': request.form.get('role'),
            'hire_date': request.form.get('hire_date'),
            'birth_date': request.form.get('birth_date'),
            'alternative_email': request.form.get('alternative_email', '').strip(),
            'is_active': 'is_active' in request.form
        }

        # Validar email único
        existing = User.query.filter(User.email == form_data['email'], User.id != user.id).first()
        if existing:
            flash('El correo electrónico ya está registrado por otro usuario.', 'danger')
            return render_template('admin/edit_user.html',
                                   user=user,
                                   form_data=form_data,
                                   alternative_email=form_data['alternative_email'],
                                   areas=areas)

        # Validar username único
        existing_username = User.query.filter(User.username == form_data['username'], User.id != user.id).first()
        if existing_username:
            flash('El nombre de usuario ya está registrado por otro usuario.', 'danger')
            return render_template('admin/edit_user.html',
                                   user=user,
                                   form_data=form_data,
                                   alternative_email=form_data['alternative_email'],
                                   areas=areas)

        # Actualizar usuario con los datos del formulario
        user.username = form_data['username']
        user.email = form_data['email']
        user.role = form_data['role']
        user.area = form_data['area'] or None
        user.full_name = form_data['full_name'] or None
        user.mobile_phone = form_data['mobile_phone'] or None
        user.phone = form_data['phone'] or None
        user.department = form_data['department'] or None
        user.is_active = form_data['is_active']

        # Procesar fechas
        try:
            user.hire_date = datetime.strptime(form_data['hire_date'], '%Y-%m-%d').date() if form_data['hire_date'] and \
                                                                                             form_data[
                                                                                                 'hire_date'].strip() else None
        except ValueError:
            user.hire_date = None

        try:
            user.birth_date = datetime.strptime(form_data['birth_date'], '%Y-%m-%d').date() if form_data[
                                                                                                   'birth_date'] and \
                                                                                               form_data[
                                                                                                   'birth_date'].strip() else None
        except ValueError:
            user.birth_date = None

        # Cambiar contraseña si se proporciona
        new_password = request.form.get('password')
        from app.services.ldap_auth import is_ldap_account
        if new_password and new_password.strip():
            if is_ldap_account(user):
                flash('Este usuario entra con su cuenta de dominio; la contraseña se cambia en Active Directory.', 'warning')
            else:
                user.password_hash = generate_password_hash(new_password)
                flash('Contraseña actualizada', 'info')

        # Guardar correo alternativo
        new_alternative_email = form_data['alternative_email']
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
        return redirect(url_for('admin.users'))

    # GET request - mostrar formulario con datos actuales
    form_data = {
        'username': user.username,
        'email': user.email,
        'full_name': user.full_name or '',
        'mobile_phone': user.mobile_phone or '',
        'phone': user.phone or '',
        'department': user.department or '',
        'area': user.area,
        'role': user.role,
        'hire_date': user.hire_date.strftime('%Y-%m-%d') if user.hire_date else '',
        'birth_date': user.birth_date.strftime('%Y-%m-%d') if user.birth_date else '',
        'is_active': user.is_active
    }

    return render_template('admin/edit_user.html',
                           user=user,
                           form_data=form_data,
                           alternative_email=alternative_email,
                           areas=areas)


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

        # Decrementar contador de usuarios
        LicenseService.decrement_count('users')

        print(f"✅ DEBUG: Usuario {user.username} (ID={user.id}) desactivado correctamente")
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
@line_stops_admin_required
def areas():
    from app.models.areas import AreaResponsible
    areas = Area.query.options(db.joinedload(Area.parent)).all()
    from app.blueprints.line_stops.membership import member_ids
    members = set(member_ids())
    users = sorted(User.query.filter_by(is_active=True).all(),
                   key=lambda u: (u.id not in members, (u.username or '').lower()))
    return render_template('admin/areas.html', areas=areas, users=users, member_ids=members)


@admin_bp.route('/area/create', methods=['POST'])
@login_required
@line_stops_admin_required
def create_area():
    name = request.form.get('name')
    parent_id = request.form.get('parent_id')
    description = request.form.get('description')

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
@line_stops_admin_required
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
@line_stops_admin_required
def edit_area(id):
    area = Area.query.get_or_404(id)
    new_parent_id = request.form.get('parent_id')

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
@line_stops_admin_required
def toggle_area(id):
    area = Area.query.get_or_404(id)
    area.is_active = not area.is_active
    db.session.commit()
    return jsonify({'success': True})


@admin_bp.route('/area/delete/<int:id>', methods=['POST'])
@login_required
@line_stops_admin_required
def delete_area(id):
    from app.models.areas import AreaResponsible
    print(f"🔍 DEBUG: Eliminando área ID={id}")

    try:
        area = Area.query.get(id)
        if not area:
            return jsonify({'success': False, 'error': 'Área no encontrada'})

        # Eliminar responsables del área actual
        AreaResponsible.query.filter_by(area_id=area.id).delete()

        # Eliminar subáreas
        children = Area.query.filter_by(parent_id=area.id).all()
        for child in children:
            AreaResponsible.query.filter_by(area_id=child.id).delete()
            db.session.delete(child)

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
@line_stops_admin_required
def get_area_responsibles(id):
    from app.models.areas import AreaResponsible
    responsables = AreaResponsible.query.filter_by(area_id=id, is_active=True).all()
    result = {'leaders': [], 'supervisors': [], 'managers': []}
    for r in responsables:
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
@line_stops_admin_required
def add_area_responsible():
    from app.models.areas import AreaResponsible
    data = request.get_json()
    user_id = data.get('user_id')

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
    from app.blueprints.line_stops.membership import ls_role, set_member, LineStopMember
    added_member = False
    if not LineStopMember.query.filter_by(user_id=user.id, is_active=True).first():
        set_member(user, data['position'], current_user.id, 'Alta al asignarlo responsable de área')
        added_member = True
    db.session.commit()
    return jsonify({'success': True, 'added_member': added_member})


@admin_bp.route('/area/responsible/remove', methods=['POST'])
@login_required
@line_stops_admin_required
def remove_area_responsible():
    from app.models.areas import AreaResponsible
    data = request.get_json()
    responsible = AreaResponsible.query.get(data['responsible_id'])
    if responsible:
        db.session.delete(responsible)
        db.session.commit()
    return jsonify({'success': True})


# ============================================
# PERFIL DE USUARIO (SIN MONEDAS)
# ============================================

@admin_bp.route('/profile', methods=['GET', 'POST'])
@login_required
def profile():
    """Perfil del usuario con datos personales y foto"""
    from datetime import datetime
    import os
    from werkzeug.utils import secure_filename
    from flask import current_app

    user = current_user

    if request.method == 'POST':
        # ============================================
        # 1. DATOS PERSONALES
        # ============================================
        user.full_name = request.form.get('full_name', '').strip()
        user.email = request.form.get('email', '').strip()
        user.phone = request.form.get('phone', '').strip()
        user.mobile_phone = request.form.get('mobile_phone', '').strip()
        user.department = request.form.get('department', '').strip()

        # Fechas
        birth_date = request.form.get('birth_date')
        if birth_date:
            try:
                user.birth_date = datetime.strptime(birth_date, '%Y-%m-%d').date()
            except:
                user.birth_date = None
        else:
            user.birth_date = None

        hire_date = request.form.get('hire_date')
        if hire_date:
            try:
                user.hire_date = datetime.strptime(hire_date, '%Y-%m-%d').date()
            except:
                user.hire_date = None
        else:
            user.hire_date = None

        # ============================================
        # 2. CAMBIAR CONTRASEÑA
        # ============================================
        new_password = request.form.get('new_password')
        from app.services.ldap_auth import is_ldap_account
        if new_password and is_ldap_account(user):
            flash('Tu contraseña es la de tu cuenta de red; cámbiala en Windows (Ctrl+Alt+Supr).', 'warning')
            new_password = None
        if new_password:
            confirm_password = request.form.get('confirm_password')
            if new_password != confirm_password:
                flash('⚠️ Las contraseñas no coinciden', 'danger')
                return redirect(url_for('admin.profile'))
            from app.core.settings_schema import cfg
            if len(new_password) < cfg('security.local_password_min'):
                flash(f"⚠️ La contraseña debe tener al menos {cfg('security.local_password_min')} caracteres", 'danger')
                return redirect(url_for('admin.profile'))
            user.set_password(new_password)
            flash('✅ Contraseña actualizada correctamente', 'success')

        # ============================================
        # 3. SUBIR FOTO DE PERFIL
        # ============================================
        if 'profile_picture' in request.files:
            file = request.files['profile_picture']
            if file and file.filename:
                ALLOWED_EXTENSIONS = {'png', 'jpg', 'jpeg', 'gif', 'webp'}
                ext = file.filename.rsplit('.', 1)[1].lower() if '.' in file.filename else ''

                if ext in ALLOWED_EXTENSIONS:
                    # Validar tamaño (máx 5MB)
                    file.seek(0, os.SEEK_END)
                    file_size = file.tell()
                    file.seek(0)
                    if file_size > 5 * 1024 * 1024:
                        flash('⚠️ La imagen es demasiado grande. Máximo 5MB.', 'danger')
                        return redirect(url_for('admin.profile'))

                    # Eliminar foto anterior si existe
                    if user.profile_picture:
                        old_path = static_path(user.profile_picture)
                        if os.path.exists(old_path):
                            try:
                                os.remove(old_path)
                            except:
                                pass

                    # Guardar nueva foto
                    filename = secure_filename(f"profile_{user.id}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.{ext}")
                    upload_folder = upload_dir( 'profiles')
                    os.makedirs(upload_folder, exist_ok=True)
                    file_path = os.path.join(upload_folder, filename)
                    file.save(file_path)
                    user.profile_picture = f'uploads/profiles/{filename}'
                    flash('✅ Foto de perfil actualizada', 'success')
                else:
                    flash('⚠️ Formato de imagen no permitido. Usa JPG, PNG, GIF o WEBP.', 'danger')
                    return redirect(url_for('admin.profile'))

        # ============================================
        # 4. ACTUALIZAR ÚLTIMA MODIFICACIÓN
        # ============================================
        user.updated_at = datetime.utcnow()
        db.session.commit()

        flash('✅ Perfil actualizado correctamente', 'success')
        return redirect(url_for('admin.profile'))

    # GET - mostrar formulario
    return render_template('admin/profile.html')