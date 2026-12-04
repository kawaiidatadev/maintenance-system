from flask import Blueprint, render_template, request, redirect, url_for, flash, jsonify, current_app
from flask_login import login_required, current_user
from werkzeug.utils import secure_filename
from datetime import datetime
import os
from app import db
from app.models.user import User
from app.models.areas import Area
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
    return redirect(url_for('config.users'))


@admin_bp.route('/users/inactive')
@login_required
@admin_required
def inactive_users():
    users = User.query.filter_by(is_active=False, deleted_at=None).order_by(User.username).all()
    return render_template('admin/inactive_users.html', users=users)


@admin_bp.route('/users/edit/<int:id>', methods=['GET', 'POST'])
@login_required
@admin_required
def edit_user(id):
    user = User.query.get_or_404(id)
    if user.deleted_at:
        flash('Esa cuenta está eliminada; restáurala primero.', 'warning')
        return redirect(url_for('config.users', status='deleted'))
    from app.models.user_email_override import UserEmailOverride
    override = UserEmailOverride.query.filter_by(user_id=user.id).first()
    alternative_email = override.alternative_email if override else ''
    areas = Area.query.filter_by(is_active=True).order_by(Area.name).all()

    from app.services import identity, succession
    from app.core.access import assign_profile, audit
    from app.core.models import Profile

    if request.method == 'POST':
        role = request.form.get('role')
        active = 'is_active' in request.form
        profile = Profile.query.filter_by(key=role).first()
        if profile and profile.base_role != user.role and profile.base_role != 'admin' and (
                user.id == current_user.id or succession.is_last_admin(user)):
            flash('Es la única persona administradora o eres tú: nombra antes a otra.', 'danger')
            return redirect(url_for('admin.edit_user', id=user.id))
        if not active and user.is_active and (user.id == current_user.id or succession.is_last_admin(user)):
            flash('No se puede desactivar: eres tú o es la única persona administradora.', 'danger')
            return redirect(url_for('admin.edit_user', id=user.id))
        new_email = (request.form.get('email') or '').strip()
        if new_email and 'email' not in identity.locked_fields(user) and User.query.filter(
                User.email == new_email, User.id != user.id).first():
            flash('El correo electrónico ya está registrado por otro usuario.', 'danger')
            return redirect(url_for('admin.edit_user', id=user.id))

        # Lo que entrega el directorio está bloqueado aunque llegue en el formulario
        identity.apply_editable(user, request.form, ('full_name', 'email', 'department', 'phone', 'mobile_phone'))
        user.area = request.form.get('area') or None
        if profile and profile.base_role != user.role:
            assign_profile(user, profile, current_user.id)
            audit('users', 'Cambio de perfil', f'{user.username} → {profile.key}')
        user.is_active = active
        for name in ('hire_date', 'birth_date'):
            try:
                setattr(user, name, datetime.strptime(request.form.get(name) or '', '%Y-%m-%d').date())
            except ValueError:
                setattr(user, name, None)
        new_password = request.form.get('new_password') or ''
        if new_password:
            from app.services import ldap_auth
            if not ldap_auth.local_login_allowed() or ldap_auth.is_ldap_account(user):
                flash('Esta persona entra con su cuenta de red: su contraseña se cambia en la red de la empresa.', 'warning')
            elif ldap_auth.local_password_problem(new_password):
                flash(ldap_auth.local_password_problem(new_password), 'danger')
                return redirect(url_for('admin.edit_user', id=user.id))
            else:
                from werkzeug.security import generate_password_hash
                user.password_hash = generate_password_hash(new_password)
                audit('users', 'Contraseña de SAMI cambiada', user.username)
        user.shift = (request.form.get('shift') or '').strip()[:30] or None          # capacidad del personal
        user.skills = (request.form.get('skills') or '').strip()[:300] or None
        try:
            weekly = float((request.form.get('weekly_hours') or '').replace(',', '') or 0)
        except ValueError:
            weekly = 0
        user.weekly_hours = weekly if 0 < weekly <= 84 else None

        new_alternative_email = request.form.get('alternative_email', '').strip()
        if new_alternative_email:
            if override:
                override.alternative_email = new_alternative_email
            else:
                db.session.add(UserEmailOverride(user_id=user.id, alternative_email=new_alternative_email))
        elif override:
            db.session.delete(override)
        db.session.commit()
        flash(f'Ficha de {user.username} actualizada', 'success')
        return redirect(url_for('config.users'))

    from app.services.ldap_auth import local_login_allowed
    return render_template('admin/edit_user.html', user=user, alternative_email=alternative_email, areas=areas, local_accounts=local_login_allowed(),
                           locked=identity.locked_fields(user))


@admin_bp.route('/users/delete/<int:id>', methods=['POST'])
@login_required
@admin_required
def delete_user(id):
    user = User.query.get_or_404(id)
    if user.id == current_user.id:
        flash('No puedes desactivar tu propio usuario', 'danger')
        return redirect(url_for('admin.users'))
    from app.services.succession import is_last_admin
    if is_last_admin(user):
        flash('Es la única persona administradora: nombra antes a otra.', 'danger')
        return redirect(url_for('admin.users'))

    try:
        # Soft delete: solo desactivar el usuario, no eliminar físicamente
        user.is_active = False
        db.session.commit()

        # Decrementar contador de usuarios
        LicenseService.decrement_count('users')

        flash(f'Usuario {user.username} ha sido desactivado. No aparecerá en listados activos.', 'success')
    except Exception as e:
        db.session.rollback()
        flash(f'Error al desactivar el usuario: {str(e)}', 'danger')

    return redirect(url_for('admin.users'))


@admin_bp.route('/users/restore/<int:id>', methods=['POST'])
@login_required
@admin_required
def restore_user(id):
    user = User.query.get_or_404(id)
    if user.deleted_at:
        return redirect(url_for('config.users', status='deleted'))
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
    from app.blueprints.line_stops.catalog import positions as ls_positions
    area_positions = [p for p in ls_positions() if p.function in ('line_leader', 'supervisor', 'manager')]
    return render_template('admin/areas.html', areas=areas, users=users, member_ids=members,
                           area_positions=sorted(area_positions, key=lambda p: (p.level, p.id)))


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


@admin_bp.route('/area/<int:id>/rename', methods=['POST'])
@login_required
@line_stops_admin_required
def rename_area(id):
    """Cambia sólo el nombre del área (desde la tabla, sin abrir el formulario)."""
    area = Area.query.get_or_404(id)
    name = ' '.join(((request.get_json(silent=True) or {}).get('name') or '').split())[:100]
    if not name:
        return jsonify({'success': False, 'error': 'Escribe el nombre.'})
    if Area.query.filter(Area.name == name, Area.id != area.id, Area.parent_id == area.parent_id).first():
        return jsonify({'success': False, 'error': 'Ya hay un área con ese nombre en el mismo nivel.'})
    from app.core.access import audit
    audit('line_stops', 'Área renombrada', f'{area.name} → {name}')
    area.name = name
    db.session.commit()
    return jsonify({'success': True, 'name': name})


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
    try:
        area = Area.query.get(id)
        if not area:
            return jsonify({'success': False, 'error': 'Área no encontrada'})

        from app.models.user import User
        from app.blueprints.line_stops.models import LineStop
        from app.blueprints.documents.models import Document
        in_use = {'subáreas': Area.query.filter_by(parent_id=area.id).count(),
                  'usuarios': User.query.filter_by(area_id=area.id).count(),
                  'paros de línea': LineStop.query.filter_by(area_id=area.id).count(),
                  'documentos': Document.query.filter_by(area_id=area.id).count()}
        in_use = {k: v for k, v in in_use.items() if v}
        if in_use:
            return jsonify({'success': False, 'error': 'El área está en uso (' + ', '.join(f'{v} {k}' for k, v in in_use.items())
                            + '). Desactívala en lugar de borrarla para conservar el historial.'})
        AreaResponsible.query.filter_by(area_id=area.id).delete()
        db.session.delete(area)
        db.session.commit()

        return jsonify({'success': True})

    except Exception as e:
        db.session.rollback()
        import traceback
        traceback.print_exc()
        return jsonify({'success': False, 'error': str(e)})


@admin_bp.route('/area/<int:id>/responsibles')
@login_required
@line_stops_admin_required
def get_area_responsibles(id):
    from app.blueprints.line_stops.catalog import LineStopPosition
    from app.models.areas import AreaResponsible
    responsables = AreaResponsible.query.filter_by(area_id=id, is_active=True).all()
    result = {'leaders': [], 'supervisors': [], 'managers': []}
    for r in responsables:
        if not r.user or not r.user.is_active:
            continue
        pos = db.session.get(LineStopPosition, r.position_id) if r.position_id else None
        data = {'id': r.id, 'user_id': r.user_id, 'username': r.user.username, 'email': r.user.email,
                'full_name': r.user.full_name or '', 'position_name': pos.name if pos else '', 'edit_url': url_for('admin.edit_user', id=r.user_id) if current_user.role == 'admin' else ''}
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
    from app.blueprints.line_stops.catalog import LineStopPosition
    pos = db.session.get(LineStopPosition, int(data['position_id'])) if str(data.get('position_id') or '').isdigit() else None
    if pos is not None:                      # puesto con el nombre de la empresa (v2.21); se guarda su función base
        data['position'] = pos.function
    if data.get('position') not in ('line_leader', 'supervisor', 'manager'):
        return jsonify({'success': False, 'error': 'Ese puesto no se asigna por área (sólo funciones de líder, supervisor o gerente).'})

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
        position=data['position'],
        position_id=pos.id if pos else None,
    )
    db.session.add(responsible)
    from app.blueprints.line_stops.membership import ls_role, set_member, LineStopMember
    added_member = False
    if not LineStopMember.query.filter_by(user_id=user.id, is_active=True).first():
        set_member(user, data['position'], current_user.id, 'Alta al asignarlo responsable de área', position=pos)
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
    from app.services import identity

    user = current_user

    if request.method == 'POST':
        # Sólo lo que el directorio no entrega (p. ej. celular). Usuario y contraseña: nunca aquí.
        identity.apply_editable(user, request.form, ('phone', 'mobile_phone'))

        # ============================================
        # SUBIR FOTO DE PERFIL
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
        # ACTUALIZAR ÚLTIMA MODIFICACIÓN
        # ============================================
        user.updated_at = datetime.utcnow()
        db.session.commit()

        flash('✅ Perfil actualizado correctamente', 'success')
        return redirect(url_for('admin.profile'))

    # GET - mostrar formulario
    return render_template('admin/profile.html', locked=identity.locked_fields(user))