from app.blueprints.preventive import preventive_bp
from app.blueprints.preventive.helpers import admin_required
from flask import render_template, flash, redirect, url_for, request
from flask_login import login_required, current_user
from app import db
from app.models.frequency_group import FrequencyGroup
from app.models.equipment import Equipment
from app.models.user import User
from app.models.preventive_activity import PreventiveActivity
from app.models.preventive_schedule import PreventiveSchedule
from app.models.group_document import GroupDocument
from app.models.standard_activity import StandardActivity
from app.models.activity_responsible import ActivityResponsible  # 🔥 IMPORTAR
from werkzeug.utils import secure_filename
from datetime import datetime, timedelta
from dateutil.relativedelta import relativedelta
import os
from app.utils.file_utils import ensure_dir
from flask import current_app

# ============================================================
# IMPORTS PARA LÍMITES DE LICENCIA
# ============================================================
from app.decorators import check_limit
from app.services.license_service import LicenseService


# ============================================================
# ADMINISTRACIÓN DE GRUPOS
# ============================================================

@preventive_bp.route('/groups')
@login_required
def groups_list():
    # Obtener parámetros de filtro
    equipo_id = request.args.get('equipo_id', type=int)
    frecuencia = request.args.get('frecuencia')
    responsable = request.args.get('responsable')
    search = request.args.get('search', '').strip()

    query = FrequencyGroup.query.filter_by(is_active=True)

    # Filtros básicos
    if equipo_id:
        query = query.filter(FrequencyGroup.equipments.any(id=equipo_id))
    if frecuencia:
        query = query.filter_by(freq_type=frecuencia)
    if responsable:
        query = query.filter_by(responsible_role=responsable)

    # Búsqueda en múltiples campos
    if search:
        query = query.filter(
            db.or_(
                FrequencyGroup.name.ilike(f'%{search}%'),
                FrequencyGroup.description.ilike(f'%{search}%'),
                FrequencyGroup.equipments.any(Equipment.name.ilike(f'%{search}%')),
                FrequencyGroup.equipments.any(Equipment.code.ilike(f'%{search}%'))
            )
        )

    groups = query.all()

    # 🔥 Obtener todas las actividades con responsables
    from app.models.activity_responsible import ActivityResponsible
    activity_ids_with_responsibles = set(
        row[0] for row in db.session.query(ActivityResponsible.activity_id).distinct().all()
    )

    for g in groups:
        # Actividades activas
        active_activities = [act for act in g.activities if act.is_active]
        total = len(active_activities)
        with_resp = sum(1 for act in active_activities if act.id in activity_ids_with_responsibles)
        without_resp = total - with_resp

        # Asignar atributos al grupo
        g.total_activities = total
        g.activities_with_responsible = with_resp
        g.activities_without_responsible = without_resp
        g.all_have_responsibles = (total > 0 and without_resp == 0)

        # Mantener campos existentes
        g.activities_count = total
        g.documents_count = g.documents.count()

    # Listas para los filtros
    equipments = Equipment.query.order_by(Equipment.name).all()
    freq_types = [('days', 'Días'), ('weeks', 'Semanas'), ('months', 'Meses'), ('years', 'Años')]
    responsible_roles = [('specialized', 'Especializado'), ('external', 'Externo')]

    return render_template('preventive/groups_list.html',
                           groups=groups,
                           equipments=equipments,
                           freq_types=freq_types,
                           responsible_roles=responsible_roles,
                           filtros={'equipo_id': equipo_id, 'frecuencia': frecuencia,
                                    'responsable': responsable, 'search': search})

@preventive_bp.route('/groups/create', methods=['GET', 'POST'])
@login_required
@admin_required
@check_limit('preventive_groups', redirect_url='preventive.groups_list')
def group_create():
    # Todos los usuarios activos
    all_users = User.query.filter(
        User.is_active == True
    ).order_by(User.username).all()
    equipments = Equipment.query.order_by(Equipment.name).all()

    if request.method == 'POST':
        equipment_ids = request.form.getlist('equipment_ids')
        if not equipment_ids:
            flash('Debe seleccionar al menos un equipo.', 'danger')
            return redirect(request.url)

        group = FrequencyGroup(
            name=request.form.get('name'),
            description=request.form.get('description', ''),
            freq_type=request.form.get('freq_type'),
            freq_value=int(request.form.get('freq_value')),
            tolerance_days=int(request.form.get('tolerance_days', 2)),
            responsible_role=request.form.get('responsible_role'),
            requires_shutdown='requires_shutdown' in request.form,
            is_legal_requirement='is_legal_requirement' in request.form,
            legal_reference=request.form.get('legal_reference', '')
        )

        assigned_to_id = request.form.get('assigned_to_id')
        if assigned_to_id and assigned_to_id != '':
            group.assigned_to_id = int(assigned_to_id)
        else:
            group.assigned_to_id = None

        db.session.add(group)
        db.session.commit()

        selected_equipments = Equipment.query.filter(Equipment.id.in_(equipment_ids)).all()
        group.equipments = selected_equipments
        db.session.commit()

        today = datetime.utcnow()
        if group.freq_type == 'days':
            next_date = today + timedelta(days=group.freq_value)
        elif group.freq_type == 'weeks':
            next_date = today + timedelta(weeks=group.freq_value)
        elif group.freq_type == 'months':
            next_date = today + relativedelta(months=group.freq_value)
        else:
            next_date = today + relativedelta(years=group.freq_value)

        schedule = PreventiveSchedule(
            group_id=group.id,
            equipment_id=None,
            next_due_date=next_date,
            status='pending'
        )
        db.session.add(schedule)
        db.session.commit()

        LicenseService.increment_count('preventive_groups')

        remaining = LicenseService.get_remaining('preventive_groups')
        if remaining <= 2 and remaining > 0 and not LicenseService.is_unlimited():
            flash(
                f'⚠️ Te quedan {remaining} grupos preventivos disponibles en el plan gratuito. Considera actualizar a ilimitado.',
                'info')

        flash(f'Grupo "{group.name}" creado correctamente con {len(selected_equipments)} equipo(s).', 'success')
        return redirect(url_for('preventive.groups_list'))

    freq_types = [('days', 'Días'), ('weeks', 'Semanas'), ('months', 'Meses'), ('years', 'Años')]
    responsible_roles = [('specialized', 'Especializado'), ('external', 'Externo')]

    # Preparar datos para la vista
    view_data = {
        'equipments': equipments,
        'freq_types': freq_types,
        'responsible_roles': responsible_roles,
        'all_users': all_users,
        'group': None,
        'show_legal_ref': False,
        'show_assigned_to': False,
        'selected_equipment_ids': [],
        'assigned_to_id': ''
    }

    return render_template('preventive/group_form.html', **view_data)


@preventive_bp.route('/groups/edit/<int:group_id>', methods=['GET', 'POST'])
@login_required
@admin_required
def group_edit(group_id):
    group = FrequencyGroup.query.get_or_404(group_id)
    # Todos los usuarios activos
    all_users = User.query.filter(
        User.is_active == True
    ).order_by(User.username).all()
    equipments = Equipment.query.order_by(Equipment.name).all()

    if request.method == 'POST':
        group.name = request.form.get('name')
        group.description = request.form.get('description', '')
        group.freq_type = request.form.get('freq_type')
        group.freq_value = int(request.form.get('freq_value'))
        group.tolerance_days = int(request.form.get('tolerance_days', 2))
        group.responsible_role = request.form.get('responsible_role')
        group.requires_shutdown = 'requires_shutdown' in request.form
        group.is_legal_requirement = 'is_legal_requirement' in request.form
        group.legal_reference = request.form.get('legal_reference', '')

        assigned_to_id = request.form.get('assigned_to_id')
        if assigned_to_id and assigned_to_id != '':
            group.assigned_to_id = int(assigned_to_id)
        else:
            group.assigned_to_id = None

        equipment_ids = request.form.getlist('equipment_ids')
        if equipment_ids:
            selected_equipments = Equipment.query.filter(Equipment.id.in_(equipment_ids)).all()
            group.equipments = selected_equipments
        else:
            group.equipments = []

        db.session.commit()
        flash(f'Grupo "{group.name}" actualizado correctamente.', 'success')
        return redirect(url_for('preventive.groups_list'))

    freq_types = [('days', 'Días'), ('weeks', 'Semanas'), ('months', 'Meses'), ('years', 'Años')]
    responsible_roles = [('specialized', 'Especializado'), ('external', 'Externo')]

    # Preparar datos para la vista
    selected_equipment_ids = [eq.id for eq in group.equipments]
    view_data = {
        'group': group,
        'equipments': equipments,
        'freq_types': freq_types,
        'responsible_roles': responsible_roles,
        'all_users': all_users,
        'show_legal_ref': group.is_legal_requirement if group else False,
        'show_assigned_to': group.responsible_role == 'specialized' if group else False,
        'selected_equipment_ids': selected_equipment_ids,
        'assigned_to_id': str(group.assigned_to_id) if group and group.assigned_to_id else ''
    }

    return render_template('preventive/group_form.html', **view_data)


# ============================================================
# 🔥 CORREGIDO: group_activities ahora pasa all_users
# ============================================================
@preventive_bp.route('/groups/activities/<int:group_id>')
@login_required
def group_activities(group_id):
    group = FrequencyGroup.query.get_or_404(group_id)
    activities = [act for act in group.activities if act.is_active]
    standard_activities = StandardActivity.query.filter_by(is_active=True).all()

    # 🔥 OBTENER TODOS LOS USUARIOS ACTIVOS PARA EL MODAL
    all_users = User.query.filter_by(is_active=True).order_by(User.username).all()

    # 🔥 LOG PARA DEPURACIÓN
    print(f"[DEBUG] group_activities - Usuarios activos encontrados: {len(all_users)}")
    for u in all_users:
        print(f"   - {u.username} ({u.email})")

    return render_template('preventive/group_activities.html',
                           group=group,
                           activities=activities,
                           standard_activities=standard_activities,
                           all_users=all_users)  # 🔥 PASAR LA VARIABLE


@preventive_bp.route('/groups/activity/add/<int:group_id>', methods=['POST'])
@login_required
@admin_required
def group_activity_add(group_id):
    group = FrequencyGroup.query.get_or_404(group_id)
    activity = PreventiveActivity(
        equipment_id=None,
        group_id=group.id,
        name=request.form.get('name'),
        description=request.form.get('description', ''),
        instructions=request.form.get('instructions', ''),
        freq_type=group.freq_type,
        freq_value=group.freq_value,
        responsible_role=group.responsible_role,
        requires_shutdown=group.requires_shutdown,
        is_legal_requirement=group.is_legal_requirement,
        legal_reference=group.legal_reference
    )
    db.session.add(activity)
    db.session.commit()
    flash('Actividad agregada', 'success')
    return redirect(url_for('preventive.group_activities', group_id=group.id))


@preventive_bp.route('/groups/activity/delete/<int:activity_id>', methods=['POST'])
@login_required
@admin_required
def group_activity_delete(activity_id):
    activity = PreventiveActivity.query.get_or_404(activity_id)
    group_id = activity.group_id
    db.session.delete(activity)
    db.session.commit()
    flash('Actividad eliminada', 'success')
    return redirect(url_for('preventive.group_activities', group_id=group_id))


@preventive_bp.route('/groups/upload_doc/<int:group_id>', methods=['POST'])
@login_required
@admin_required
def group_upload_doc(group_id):
    group = FrequencyGroup.query.get_or_404(group_id)
    if 'document' not in request.files:
        flash('No se seleccionó archivo', 'danger')
        return redirect(url_for('preventive.group_activities', group_id=group.id))

    file = request.files['document']
    if file.filename == '':
        flash('No se seleccionó archivo', 'danger')
        return redirect(url_for('preventive.group_activities', group_id=group.id))

    allowed = {'pdf', 'jpg', 'jpeg', 'png', 'doc', 'docx', 'xls', 'xlsx'}
    ext = file.filename.rsplit('.', 1)[1].lower()
    if ext not in allowed:
        flash('Formato no permitido', 'danger')
        return redirect(url_for('preventive.group_activities', group_id=group.id))

    filename = secure_filename(f"group_{group.id}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.{ext}")
    upload_folder = os.path.join(current_app.root_path, 'static', 'uploads', 'frequency_docs')
    ensure_dir(upload_folder)
    filepath = os.path.join(upload_folder, filename)
    file.save(filepath)

    doc = GroupDocument(
        group_id=group.id,
        filename=filename,
        original_filename=file.filename,
        file_path=f'uploads/frequency_docs/{filename}',
        file_size=os.path.getsize(filepath),
        description=request.form.get('description', ''),
        uploaded_by_id=current_user.id
    )
    db.session.add(doc)
    db.session.commit()
    flash('Documento adjuntado', 'success')
    return redirect(url_for('preventive.group_activities', group_id=group.id))


@preventive_bp.route('/groups/delete_doc/<int:doc_id>', methods=['POST'])
@login_required
@admin_required
def group_delete_doc(doc_id):
    doc = GroupDocument.query.get_or_404(doc_id)
    group_id = doc.group_id
    file_path = os.path.join(current_app.root_path, 'static', doc.file_path)
    if os.path.exists(file_path):
        os.remove(file_path)
    db.session.delete(doc)
    db.session.commit()
    flash('Documento eliminado', 'success')
    return redirect(url_for('preventive.group_activities', group_id=group_id))


@preventive_bp.route('/groups/activity/add_from_catalog/<int:group_id>/<int:std_id>')
@login_required
@admin_required
def group_activity_add_from_catalog(group_id, std_id):
    group = FrequencyGroup.query.get_or_404(group_id)
    std = StandardActivity.query.get_or_404(std_id)

    existing = PreventiveActivity.query.filter_by(group_id=group.id, name=std.name).first()
    if existing:
        flash(f'La actividad "{std.name}" ya existe en este grupo.', 'warning')
        return redirect(url_for('preventive.group_activities', group_id=group.id))

    activity = PreventiveActivity(
        equipment_id=None,
        group_id=group.id,
        name=std.name,
        description=std.description,
        instructions=std.instructions,
        freq_type=group.freq_type,
        freq_value=group.freq_value,
        responsible_role=group.responsible_role,
        requires_shutdown=std.requires_shutdown,
        is_legal_requirement=False,
        legal_reference=''
    )
    db.session.add(activity)
    db.session.commit()
    flash(f'Actividad "{std.name}" agregada desde el catálogo', 'success')
    return redirect(url_for('preventive.group_activities', group_id=group.id))


@preventive_bp.route('/groups/delete/<int:group_id>', methods=['POST'])
@login_required
@admin_required
def group_delete(group_id):
    group = FrequencyGroup.query.get_or_404(group_id)
    group.is_active = False
    db.session.commit()

    LicenseService.decrement_count('preventive_groups')

    flash(f'Grupo "{group.name}" eliminado correctamente.', 'success')
    return redirect(url_for('preventive.groups_list'))


@preventive_bp.route('/groups/details/<int:group_id>')
@login_required
def group_details(group_id):
    group = FrequencyGroup.query.get_or_404(group_id)
    activities = [act for act in group.activities if act.is_active]
    documents = group.documents.all()
    equipments = group.equipments
    return render_template('preventive/group_details.html',
                           group=group,
                           activities=activities,
                           documents=documents,
                           equipments=equipments)


@preventive_bp.route('/groups/activity/<int:activity_id>/assign-spare-parts')
@login_required
def group_activity_assign_spare_parts(activity_id):
    """
    Redirige a la asignación de refacciones para una actividad específica.
    Muestra un selector de equipos para elegir a cuál(es) equipos se asignarán las refacciones.
    """
    from app.models.preventive_activity import PreventiveActivity
    from app.models.frequency_group import FrequencyGroup

    activity = PreventiveActivity.query.get_or_404(activity_id)

    # Obtener el grupo al que pertenece la actividad
    group = FrequencyGroup.query.filter_by(id=activity.group_id).first()
    if not group:
        flash('La actividad no pertenece a un grupo.', 'danger')
        return redirect(url_for('preventive.groups_list'))

    equipments = group.equipments
    if not equipments:
        flash('El grupo no tiene equipos asignados.', 'danger')
        return redirect(url_for('preventive.group_activities', group_id=group.id))

    if len(equipments) > 1:
        return render_template('preventive/select_equipment_for_assign.html',
                               group=group,
                               activity=activity,
                               equipments=equipments)
    else:
        equipment = equipments[0]
        return redirect(url_for('spare_parts.assign_activity',
                                equipment_id=equipment.id,
                                group_id=group.id,
                                activity_id=activity.id))