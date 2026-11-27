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
from app.models.activity_responsible import ActivityResponsible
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
from flask import render_template, flash, redirect, url_for, request, jsonify
from app.storage import upload_dir, static_path

# ============================================================
# ADMINISTRACIÓN DE GRUPOS
# ============================================================

@preventive_bp.route('/groups')
@login_required
def groups_list():
    equipo_id = request.args.get('equipo_id', type=int)
    frecuencia = request.args.get('frecuencia')
    responsable = request.args.get('responsable')
    search = request.args.get('search', '').strip()

    query = FrequencyGroup.query.filter_by(is_active=True)

    if equipo_id:
        query = query.filter(FrequencyGroup.equipments.any(id=equipo_id))
    if frecuencia:
        query = query.filter_by(freq_type=frecuencia)
    if responsable:
        query = query.filter_by(responsible_role=responsable)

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

    from app.models.activity_responsible import ActivityResponsible
    activity_ids_with_responsibles = set(
        row[0] for row in db.session.query(ActivityResponsible.activity_id).distinct().all()
    )

    for g in groups:
        active_activities = [act for act in g.activities if act.is_active]
        total = len(active_activities)
        with_resp = sum(1 for act in active_activities if act.id in activity_ids_with_responsibles)
        without_resp = total - with_resp

        g.total_activities = total
        g.activities_with_responsible = with_resp
        g.activities_without_responsible = without_resp
        g.all_have_responsibles = (total > 0 and without_resp == 0)
        # NO asignar activities_count ni documents_count (son propiedades)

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
    all_users = User.query.filter(User.is_active == True).order_by(User.username).all()
    equipments = Equipment.query.order_by(Equipment.name).all()

    existing_groups = FrequencyGroup.query.filter_by(is_active=True).all()

    # Datos para JavaScript
    groups_data = {
        str(g.id): {
            'name': g.name,
            'freq_value': g.freq_value,
            'freq_type': g.freq_type,
            'tolerance_days': g.tolerance_days,
            'responsible_role': g.responsible_role,
            'equipments': ', '.join([eq.name for eq in g.equipments]),
            'activities_count': len([act for act in g.activities if act.is_active])
        }
        for g in existing_groups
    }

    # Previsualización de actividades
    activities_data = {}
    for g in existing_groups:
        activities_list = []
        for act in g.activities:
            if act.is_active:
                responsables = []
                if hasattr(act, 'responsibles'):
                    responsables = [r.user.username for r in act.responsibles if r.user]

                activities_list.append({
                    'id': act.id,
                    'name': act.name,
                    'description': act.description or '',
                    'instructions': act.instructions or '',
                    'freq_type': act.freq_type,
                    'freq_value': act.freq_value,
                    'tolerance_days': act.tolerance_days,
                    'responsible_role': act.responsible_role,
                    'tools_required': act.tools_required or '',
                    'spare_parts_required': act.spare_parts_required or '',
                    'is_legal_requirement': act.is_legal_requirement,
                    'legal_reference': act.legal_reference or '',
                    'responsibles': responsables
                })
        activities_data[str(g.id)] = activities_list

    if request.method == 'POST':
        name = request.form.get('name')
        freq_value = request.form.get('freq_value', type=int)
        freq_type = request.form.get('freq_type')
        tolerance_days = request.form.get('tolerance_days', type=int)
        responsible_role = request.form.get('responsible_role')
        equipment_id = request.form.get('equipment_id', type=int)
        source_group_id = request.form.get('source_group_id', type=int)

        if not name:
            flash('El nombre del grupo es obligatorio', 'danger')
            return redirect(request.url)

        if not equipment_id:
            flash('Debes seleccionar un equipo', 'danger')
            return redirect(request.url)

        # ============================================================
        # 🔥 VALIDACIÓN CORRECTA: No duplicar el mismo grupo en el mismo equipo
        # ============================================================

        # Buscar si ya existe un grupo con el mismo nombre para este equipo
        duplicate = db.session.query(FrequencyGroup).join(
            FrequencyGroup.equipments
        ).filter(
            FrequencyGroup.is_active == True,
            FrequencyGroup.name == name,
            Equipment.id == equipment_id
        ).first()

        if duplicate:
            # Si estamos copiando y el duplicado es el grupo origen, permitir
            if source_group_id and duplicate.id == source_group_id:
                # Es el mismo grupo, verificar que el equipo destino sea diferente
                source_group = FrequencyGroup.query.get(source_group_id)
                if source_group:
                    source_equipment_ids = [eq.id for eq in source_group.equipments]
                    if equipment_id in source_equipment_ids:
                        flash('No puedes copiar un grupo al mismo equipo. Selecciona un equipo diferente.', 'danger')
                        return redirect(request.url)
                    # Si el equipo es diferente, permitir
                    pass
            else:
                flash(f'Ya existe un grupo "{name}" para este equipo.', 'danger')
                return redirect(request.url)

        # Si es copia y no hay duplicado, verificar que el equipo destino no sea el mismo que el origen
        if source_group_id:
            source_group = FrequencyGroup.query.get(source_group_id)
            if source_group:
                source_equipment_ids = [eq.id for eq in source_group.equipments]
                if equipment_id in source_equipment_ids:
                    flash('No puedes copiar un grupo al mismo equipo. Selecciona un equipo diferente.', 'danger')
                    return redirect(request.url)

        # Crear grupo
        group = FrequencyGroup(
            name=name,
            description=request.form.get('description', ''),
            freq_type=freq_type,
            freq_value=freq_value,
            tolerance_days=tolerance_days,
            responsible_role=responsible_role,
            requires_shutdown='requires_shutdown' in request.form,
            is_legal_requirement='is_legal_requirement' in request.form,
            legal_reference=request.form.get('legal_reference', ''),
            is_active=True
        )

        assigned_to_id = request.form.get('assigned_to_id')
        if assigned_to_id and assigned_to_id != '':
            group.assigned_to_id = int(assigned_to_id)

        db.session.add(group)
        db.session.flush()

        # Asignar equipo
        equipment = Equipment.query.get(equipment_id)
        if equipment:
            group.equipments.append(equipment)

        # Copiar actividades del grupo origen
        if source_group_id:
            source_group = FrequencyGroup.query.get(source_group_id)
            if source_group:
                activities_copied = 0
                for act in source_group.activities:
                    if act.is_active:
                        new_act = PreventiveActivity(
                            name=act.name,
                            description=act.description,
                            group_id=group.id,
                            instructions=act.instructions,
                            freq_type=act.freq_type,
                            freq_value=act.freq_value,
                            tolerance_days=act.tolerance_days,
                            responsible_role=act.responsible_role,
                            requires_shutdown=act.requires_shutdown,
                            tools_required=act.tools_required,
                            spare_parts_required=act.spare_parts_required,
                            is_legal_requirement=act.is_legal_requirement,
                            legal_reference=act.legal_reference,
                            is_active=True
                        )
                        db.session.add(new_act)
                        db.session.flush()
                        activities_copied += 1

                        # Copiar responsables
                        if hasattr(act, 'responsibles'):
                            for resp in act.responsibles:
                                new_resp = ActivityResponsible(
                                    activity_id=new_act.id,
                                    user_id=resp.user_id,
                                    assigned_by_id=current_user.id
                                )
                                db.session.add(new_resp)

                flash(f'✅ Grupo creado copiando "{source_group.name}" con {activities_copied} actividades', 'success')
            else:
                flash('⚠️ Grupo creado, pero no se encontró el grupo origen', 'warning')
        else:
            flash('✅ Grupo creado exitosamente (sin copia)', 'success')

        # Un programa (schedule) por cada equipo del grupo
        from app.services import schedule_service
        schedule_service.sync_group_schedules(group)

        LicenseService.increment_count('preventive_groups')

        remaining = LicenseService.get_remaining('preventive_groups')
        if remaining <= 2 and remaining > 0 and not LicenseService.is_unlimited():
            flash(
                f'⚠️ Te quedan {remaining} grupos preventivos disponibles en el plan gratuito. Considera actualizar a ilimitado.',
                'info')

        return redirect(url_for('preventive.groups_list'))

    freq_types = [('days', 'Días'), ('weeks', 'Semanas'), ('months', 'Meses'), ('years', 'Años')]
    responsible_roles = [('specialized', 'Especializado'), ('external', 'Externo')]

    view_data = {
        'equipments': equipments,
        'freq_types': freq_types,
        'responsible_roles': responsible_roles,
        'all_users': all_users,
        'group': None,
        'show_legal_ref': False,
        'show_assigned_to': False,
        'selected_equipment_ids': [],
        'assigned_to_id': '',
        'groups': existing_groups,
        'groups_data': groups_data,
        'activities_data': activities_data
    }

    return render_template('preventive/group_form.html', **view_data)



@preventive_bp.route('/groups/edit/<int:group_id>', methods=['GET', 'POST'])
@login_required
@admin_required
def group_edit(group_id):
    group = FrequencyGroup.query.get_or_404(group_id)
    all_users = User.query.filter(User.is_active == True).order_by(User.username).all()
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
        from app.services import schedule_service
        schedule_service.sync_group_schedules(group)
        flash(f'Grupo "{group.name}" actualizado correctamente.', 'success')
        return redirect(url_for('preventive.groups_list'))

    freq_types = [('days', 'Días'), ('weeks', 'Semanas'), ('months', 'Meses'), ('years', 'Años')]
    responsible_roles = [('specialized', 'Especializado'), ('external', 'Externo')]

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


@preventive_bp.route('/groups/activities/<int:group_id>')
@login_required
def group_activities(group_id):
    group = FrequencyGroup.query.get_or_404(group_id)
    activities = [act for act in group.activities if act.is_active]
    standard_activities = StandardActivity.query.filter_by(is_active=True).all()
    all_users = User.query.filter_by(is_active=True).order_by(User.username).all()

    return render_template('preventive/group_activities.html',
                           group=group,
                           activities=activities,
                           standard_activities=standard_activities,
                           all_users=all_users)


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
        tolerance_days=group.tolerance_days,
        responsible_role=group.responsible_role,
        requires_shutdown=group.requires_shutdown,
        is_legal_requirement=group.is_legal_requirement,
        legal_reference=group.legal_reference,
        is_active=True
    )
    db.session.add(activity)
    db.session.commit()
    flash('Actividad agregada', 'success')
    return redirect(url_for('preventive.group_activities', group_id=group.id))


@preventive_bp.route('/groups/activity/measure/<int:activity_id>', methods=['POST'])
@login_required
@admin_required
def activity_measure(activity_id):
    """Qué mide la actividad (unidad estandarizada), su rango esperado y si pide foto (quitarla: sólo administrador)."""
    from app.models.unit import UnitOfMeasure
    activity = PreventiveActivity.query.get_or_404(activity_id)
    unit_id = request.form.get('measure_unit_id', type=int)
    activity.measure_unit_id = unit_id if unit_id and db.session.get(UnitOfMeasure, unit_id) else None

    def _num(name):
        raw = (request.form.get(name) or '').strip().replace(',', '.')
        try:
            return float(raw) if raw else None
        except ValueError:
            return None
    activity.measure_min, activity.measure_max = _num('measure_min'), _num('measure_max')
    if activity.measure_min is not None and activity.measure_max is not None and activity.measure_min > activity.measure_max:
        activity.measure_min, activity.measure_max = activity.measure_max, activity.measure_min
    if current_user.role == 'admin':
        activity.photo_required = bool(request.form.get('photo_required'))
    db.session.commit()
    flash(f'Medición de «{activity.name}» guardada.', 'success')
    return redirect(url_for('preventive.group_activities', group_id=activity.group_id))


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
    upload_folder = upload_dir( 'frequency_docs')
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
    file_path = static_path(doc.file_path)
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
        tolerance_days=group.tolerance_days,
        responsible_role=group.responsible_role,
        requires_shutdown=std.requires_shutdown,
        measure_unit_id=std.measure_unit_id,
        is_legal_requirement=False,
        legal_reference='',
        is_active=True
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
    from app.models.preventive_activity import PreventiveActivity
    from app.models.frequency_group import FrequencyGroup

    activity = PreventiveActivity.query.get_or_404(activity_id)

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


@preventive_bp.route('/groups/copy', methods=['GET'])
@login_required
@admin_required
def group_copy():
    """
    Pantalla para copiar un grupo existente.
    Permite buscar, previsualizar y copiar un grupo.
    """
    # Obtener equipos activos (usando el campo correcto)
    # Si no hay campo de activo, traer todos
    try:
        equipments = Equipment.query.filter_by(is_active=True).order_by(Equipment.name).all()
    except:
        # Fallback: si is_active no existe, traer todos
        equipments = Equipment.query.order_by(Equipment.name).all()

    source_id = request.args.get('source_id', type=int)

    return render_template('preventive/group_copy.html',
                           equipments=equipments,
                           source_id=source_id)


# ============================================================
# API PARA COPIA DE GRUPOS
# ============================================================

# ============================================================
# API PARA COPIA DE GRUPOS
# ============================================================

@preventive_bp.route('/api/groups/search', methods=['GET'])
@login_required
def api_groups_search():
    """
    API para buscar grupos con filtros y paginación.
    """
    query = request.args.get('q', '').strip()
    freq_type = request.args.get('freq_type', '')
    responsible_role = request.args.get('responsible_role', '')
    page = request.args.get('page', 1, type=int)
    per_page = request.args.get('per_page', 10, type=int)

    # Construir consulta base
    base_query = FrequencyGroup.query.filter_by(is_active=True)

    # Filtros
    if query:
        base_query = base_query.filter(
            db.or_(
                FrequencyGroup.name.ilike(f'%{query}%'),
                FrequencyGroup.description.ilike(f'%{query}%'),
                FrequencyGroup.equipments.any(Equipment.name.ilike(f'%{query}%')),
                FrequencyGroup.equipments.any(Equipment.code.ilike(f'%{query}%'))
            )
        )

    if freq_type:
        base_query = base_query.filter_by(freq_type=freq_type)

    if responsible_role:
        base_query = base_query.filter_by(responsible_role=responsible_role)

    # Paginación
    paginated = base_query.paginate(page=page, per_page=per_page, error_out=False)

    # Construir respuesta
    items = []
    for g in paginated.items:
        items.append({
            'id': g.id,
            'name': g.name,
            'freq_value': g.freq_value,
            'freq_type': g.freq_type,
            'tolerance_days': g.tolerance_days,
            'responsible_role': g.responsible_role,
            'equipments': ', '.join([f'{eq.code} - {eq.name}' for eq in g.equipments]),
            'equipments_count': len(g.equipments),
            'activities_count': len([act for act in g.activities if act.is_active]),
            'frequency_suggested': g.frequency_suggested
        })

    return jsonify({
        'items': items,
        'total': paginated.total,
        'page': paginated.page,
        'per_page': paginated.per_page,
        'total_pages': paginated.pages
    })


@preventive_bp.route('/api/groups/<int:group_id>/preview', methods=['GET'])
@login_required
def api_group_preview(group_id):
    """
    API para obtener la previsualización completa de un grupo.
    """
    group = FrequencyGroup.query.get_or_404(group_id)

    # Actividades
    activities = []
    for act in group.activities:
        if act.is_active:
            responsables = []
            if hasattr(act, 'responsibles'):
                for resp in act.responsibles:
                    if resp.user:
                        responsables.append({
                            'id': resp.user.id,
                            'username': resp.user.username,
                            'email': resp.user.email
                        })

            activities.append({
                'id': act.id,
                'name': act.name,
                'description': act.description or '',
                'instructions': act.instructions or '',
                'freq_type': act.freq_type,
                'freq_value': act.freq_value,
                'tolerance_days': act.tolerance_days,
                'responsible_role': act.responsible_role,
                'tools_required': act.tools_required or '',
                'spare_parts_required': act.spare_parts_required or '',
                'requires_shutdown': act.requires_shutdown,
                'is_legal_requirement': act.is_legal_requirement,
                'legal_reference': act.legal_reference or '',
                'responsibles': responsables
            })

    # Equipos
    equipments = []
    for eq in group.equipments:
        equipments.append({
            'id': eq.id,
            'name': eq.name,
            'code': eq.code
        })

    return jsonify({
        'id': group.id,
        'name': group.name,
        'description': group.description or '',
        'freq_value': group.freq_value,
        'freq_type': group.freq_type,
        'tolerance_days': group.tolerance_days,
        'responsible_role': group.responsible_role,
        'requires_shutdown': group.requires_shutdown,
        'is_legal_requirement': group.is_legal_requirement,
        'legal_reference': group.legal_reference or '',
        'equipments': equipments,
        'equipments_count': len(equipments),
        'activities': activities,
        'activities_count': len(activities),
        'frequency_suggested': group.frequency_suggested,
        'responsible_role_es': group.responsible_role_es
    })