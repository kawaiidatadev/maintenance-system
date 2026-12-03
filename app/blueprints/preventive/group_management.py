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

    from app.services import gamas
    return render_template('preventive/groups_list.html',
                           groups=groups, duplicates=gamas.duplicates(),
                           equipments=equipments,
                           freq_types=freq_types,
                           responsible_roles=responsible_roles,
                           filtros={'equipo_id': equipo_id, 'frecuencia': frecuencia,
                                    'responsable': responsable, 'search': search})



FREQ_PRESETS = [('days:1', 'Diaria'), ('weeks:1', 'Semanal'), ('weeks:2', 'Quincenal'), ('months:1', 'Mensual'),
                ('months:2', 'Bimestral'), ('months:3', 'Trimestral'), ('months:6', 'Semestral'), ('years:1', 'Anual'),
                ('custom', 'Otra (cada N días, semanas, meses o años)')]
FREQ_TYPES_FORM = [('days', 'Días'), ('weeks', 'Semanas'), ('months', 'Meses'), ('years', 'Años')]


def _read_frequency(form):
    preset = form.get('freq_preset') or ''
    if preset and preset != 'custom' and ':' in preset:
        kind, value = preset.split(':', 1)
        return kind, int(value)
    kind = form.get('freq_type') if form.get('freq_type') in dict(FREQ_TYPES_FORM) else None
    value = form.get('freq_value', type=int)
    if not kind or not value or value < 1:
        raise ValueError('Indica la frecuencia: elige una de la lista o «Otra» con el número y la unidad.')
    return kind, value


def _gama_form_data(group=None):
    from app.services import gamas
    equipments = Equipment.query.order_by(Equipment.code).all()
    preset = ''
    if group:
        key = f'{group.freq_type}:{group.freq_value}'
        preset = key if key in dict(FREQ_PRESETS) else 'custom'
    if group:
        selected = [eq.id for eq in group.equipments]
    else:
        selected = [int(x) for x in (request.form.getlist('equipment_ids') or request.args.getlist('equipo')) if str(x).isdigit()]
    return {
        'group': group, 'equipments': equipments, 'freq_presets': FREQ_PRESETS, 'freq_types': FREQ_TYPES_FORM,
        'freq_preset': preset or request.form.get('freq_preset') or 'months:1', 'specialties': _specialty_choices(),
        'all_users': User.query.filter(User.is_active.is_(True)).order_by(User.full_name, User.username).all(),
        'selected_equipment_ids': selected,
        'duplicates': gamas.duplicates(),
    }


def _specialty_choices():
    from app.services.specialties import choices
    return choices()


def _apply_gama_fields(group, form):
    group.name = ' '.join((form.get('name') or '').split())[:200]
    group.description = form.get('description', '')
    group.freq_type, group.freq_value = _read_frequency(form)
    raw_tol = form.get('tolerance_days')
    group.tolerance_days = max(0, int(raw_tol)) if str(raw_tol or '').isdigit() else 2
    group.responsible_role = form.get('responsible_role') if form.get('responsible_role') in ('specialized', 'external') else 'specialized'
    from app.services.specialties import canonical
    raw = (form.get('specialty') or '').strip()
    group.specialty = canonical(raw)[:30] if raw else None      # base, de los equipos o agregada con «+»
    group.requires_shutdown = 'requires_shutdown' in form
    group.is_legal_requirement = 'is_legal_requirement' in form
    group.legal_reference = form.get('legal_reference', '') if group.is_legal_requirement else ''
    group.assigned_to_id = form.get('assigned_to_id', type=int) or None
    raw_min = str(form.get('estimated_minutes') or '').strip()
    group.estimated_minutes = int(raw_min) if raw_min.isdigit() and int(raw_min) > 0 else None
    try:
        hours = float(str(form.get('counter_interval_hours') or '').replace(',', '') or 0)
    except ValueError:
        hours = 0
    group.counter_interval_hours = hours if hours > 0 else None


def _selected_equipment(form):
    ids = {int(x) for x in form.getlist('equipment_ids') if str(x).isdigit()}
    if form.get('equipment_id', type=int):                 # pantalla de copia (un solo equipo)
        ids.add(form.get('equipment_id', type=int))
    return Equipment.query.filter(Equipment.id.in_(ids)).all() if ids else []


@preventive_bp.route('/groups/create', methods=['GET', 'POST'])
@login_required
@admin_required
@check_limit('preventive_groups', redirect_url='preventive.groups_list')
def group_create():
    """Nueva gama: un paquete de tareas con la misma frecuencia y especialidad, aplicado a uno o varios equipos."""
    from app.services import gamas, schedule_service
    if request.method == 'POST':
        source = FrequencyGroup.query.get(request.form.get('source_group_id', type=int) or 0)
        name = ' '.join((request.form.get('name') or '').split())
        selected = _selected_equipment(request.form)
        if not name:
            flash('Escribe el nombre de la gama.', 'danger')
            return render_template('preventive/group_form.html', **_gama_form_data())
        existing = gamas.same_name(name)
        if existing:
            if (source and existing.id == source.id) or request.form.get('add_to_existing'):
                # «Copiar a otro equipo» con el mismo nombre = aplicar la MISMA gama a más equipos (no clonarla)
                added = [eq for eq in selected if eq not in existing.equipments]
                existing.equipments.extend(added)
                db.session.commit()
                schedule_service.sync_group_schedules(existing)
                flash(f'Se agregó {", ".join(eq.code for eq in added) or "ningún equipo nuevo"} a la gama «{existing.name}». '
                      'No se creó otra gama igual: cada equipo lleva su propia fecha dentro de la misma gama.', 'success')
                return redirect(url_for('preventive.group_details', group_id=existing.id))
            flash(f'Ya existe la gama «{existing.name}». Agrégale los equipos en lugar de crear otra con el mismo nombre, '
                  'o usa un nombre distinto si sus tareas o su frecuencia son diferentes.', 'danger')
            return render_template('preventive/group_form.html', **_gama_form_data())
        group = FrequencyGroup(is_active=True, plan_status='activo')
        try:
            _apply_gama_fields(group, request.form)
        except ValueError as exc:
            flash(str(exc), 'danger')
            return render_template('preventive/group_form.html', **_gama_form_data())
        group.equipments = selected
        db.session.add(group)
        db.session.flush()
        copied = 0
        if source:
            for act in [a for a in source.activities if a.is_active]:
                new_act = PreventiveActivity(name=act.name, description=act.description, group_id=group.id,
                                             instructions=act.instructions, freq_type=group.freq_type, freq_value=group.freq_value,
                                             tolerance_days=group.tolerance_days, responsible_role=group.responsible_role,
                                             requires_shutdown=act.requires_shutdown, tools_required=act.tools_required,
                                             spare_parts_required=act.spare_parts_required, measure_unit_id=act.measure_unit_id,
                                             measure_min=act.measure_min, measure_max=act.measure_max,
                                             photo_required=act.photo_required, is_legal_requirement=act.is_legal_requirement,
                                             legal_reference=act.legal_reference, is_active=True)
                db.session.add(new_act)
                db.session.flush()
                for resp in getattr(act, 'responsibles', None) or []:
                    db.session.add(ActivityResponsible(activity_id=new_act.id, user_id=resp.user_id,
                                                       assigned_by_id=current_user.id))
                copied += 1
        db.session.commit()
        schedule_service.sync_group_schedules(group)
        LicenseService.increment_count('preventive_groups')
        near = gamas.similar(group.freq_type, group.freq_value, group.specialty, [e.id for e in selected], exclude_id=group.id)
        if near:
            flash('Ojo: ' + ', '.join(f'«{g.name}»' for g in near[:3]) + ' ya tiene esa frecuencia en alguno de estos equipos. '
                  'Revisa que no se dupliquen tareas.', 'warning')
        flash(f'Gama «{group.name}» creada' + (f' con {copied} tareas copiadas de «{source.name}».' if source else '.')
              + ('' if copied else ' Ahora agrégale sus tareas.'), 'success')
        return redirect(url_for('preventive.group_activities', group_id=group.id))
    return render_template('preventive/group_form.html', **_gama_form_data())


@preventive_bp.route('/groups/edit/<int:group_id>', methods=['GET', 'POST'])
@login_required
@admin_required
def group_edit(group_id):
    from app.services import gamas, schedule_service
    group = FrequencyGroup.query.get_or_404(group_id)
    if request.method == 'POST':
        name = ' '.join((request.form.get('name') or '').split())
        clash = gamas.same_name(name, exclude_id=group.id) if name else None
        if not name or clash:
            flash(f'Ya existe la gama «{clash.name}».' if clash else 'Escribe el nombre de la gama.', 'danger')
            return render_template('preventive/group_form.html', **_gama_form_data(group))
        try:
            _apply_gama_fields(group, request.form)
        except ValueError as exc:
            flash(str(exc), 'danger')
            return render_template('preventive/group_form.html', **_gama_form_data(group))
        if request.form.get('equipment_field') == '1':     # sólo si el formulario trae la lista (antes la vaciaba)
            group.equipments = _selected_equipment(request.form)
        db.session.commit()
        schedule_service.sync_group_schedules(group)
        flash(f'Gama «{group.name}» actualizada.', 'success')
        return redirect(url_for('preventive.group_details', group_id=group.id))
    return render_template('preventive/group_form.html', **_gama_form_data(group))


@preventive_bp.route('/groups/merge', methods=['POST'])
@login_required
@admin_required
def groups_merge():
    """Une gamas que se llaman igual en la más antigua (respaldo previo, historia intacta)."""
    from app.services import gamas
    ids = [int(x) for x in request.form.getlist('group_ids') if str(x).isdigit()]
    items = (FrequencyGroup.query.filter(FrequencyGroup.id.in_(ids), FrequencyGroup.is_active.is_(True))
             .order_by(FrequencyGroup.id).all())
    if len(items) < 2:
        flash('Elige al menos dos gamas para unir.', 'warning')
        return redirect(url_for('preventive.groups_list'))
    keeper = next((g for g in items if g.id == request.form.get('keeper_id', type=int)), items[0])
    moved, backup_name = gamas.merge(keeper, items, current_user)
    flash(f'Listo: quedó una sola gama «{keeper.name}» con {len(keeper.equipments)} equipo(s). '
          f'Las demás quedaron como obsoletas con su historia. Respaldo previo: {backup_name}.', 'success')
    return redirect(url_for('preventive.group_details', group_id=keeper.id))


@preventive_bp.route('/groups/activities/<int:group_id>')
@login_required
def group_activities(group_id):
    group = FrequencyGroup.query.get_or_404(group_id)
    activities = [act for act in group.activities if act.is_active]
    standard_activities = StandardActivity.query.filter_by(is_active=True).all()
    all_users = User.query.filter_by(is_active=True).order_by(User.username).all()

    from app.models.measure_point import PRESETS
    return render_template('preventive/group_activities.html',
                           group=group,
                           activities=activities,
                           standard_activities=standard_activities,
                           all_users=all_users, point_presets=PRESETS)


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
    # Puntos de medición (varias lecturas en la misma tarea)
    from app.models.measure_point import ActivityMeasurePoint
    labels, mins, maxs = request.form.getlist('point_label'), request.form.getlist('point_min'), request.form.getlist('point_max')
    activity.measure_points.clear()
    for i, label in enumerate(labels):
        label = ' '.join((label or '').split())[:60]
        if not label:
            continue
        def _val(lst):
            raw = ((lst[i] if i < len(lst) else '') or '').strip().replace(',', '.')
            try:
                return float(raw) if raw else None
            except ValueError:
                return None
        lo, hi = _val(mins), _val(maxs)
        if lo is not None and hi is not None and lo > hi:
            lo, hi = hi, lo
        activity.measure_points.append(ActivityMeasurePoint(label=label, min_value=lo, max_value=hi, position=i))
    if activity.measure_points and activity.measure_unit_id is None:
        flash('Elige qué mide la actividad (la unidad) para que los puntos se puedan capturar.', 'warning')
    db.session.commit()
    flash(f'Medición de «{activity.name}» guardada' + (f' con {len(activity.measure_points)} punto(s).' if activity.measure_points else '.'), 'success')
    return redirect(url_for('preventive.group_activities', group_id=activity.group_id))


@preventive_bp.route('/groups/activity/edit/<int:activity_id>', methods=['POST'])
@login_required
@admin_required
def group_activity_edit(activity_id):
    """Cambia nombre, descripción, instrucciones y si la actividad (no toda la gama) requiere parar el equipo."""
    activity = PreventiveActivity.query.get_or_404(activity_id)
    name = ' '.join((request.form.get('activity_name') or '').split())[:200]
    if not name:
        flash('La actividad necesita un nombre.', 'danger')
        return redirect(url_for('preventive.group_activities', group_id=activity.group_id))
    activity.name = name
    activity.description = (request.form.get('activity_description') or '').strip()
    activity.instructions = (request.form.get('activity_instructions') or '').strip()
    activity.requires_shutdown = request.form.get('activity_shutdown') == '1'
    db.session.commit()
    flash(f'Actividad «{activity.name}» actualizada.', 'success')
    return redirect(url_for('preventive.group_activities', group_id=activity.group_id) + f'#act-{activity.id}')


@preventive_bp.route('/groups/activity/delete/<int:activity_id>', methods=['POST'])
@login_required
@admin_required
def group_activity_delete(activity_id):
    """Quita la actividad de la gama. No se borra: se desactiva para conservar el historial de sus ejecuciones."""
    activity = PreventiveActivity.query.get_or_404(activity_id)
    group_id = activity.group_id
    activity.is_active = False
    db.session.commit()
    flash('Actividad quitada de la gama (su historial se conserva).', 'success')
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
    equipments = sorted(group.equipments, key=lambda e: e.code or '')
    from app.services import schedule_service
    schedules = {}
    for s in PreventiveSchedule.query.filter_by(group_id=group.id).filter(PreventiveSchedule.equipment_id.isnot(None)):
        if s.next_due_date:
            days, css, label = schedule_service.status_for(s)
            schedules[s.equipment_id] = {'last': s.last_execution_date, 'next': s.next_due_date, 'css': css, 'label': label, 'days': days}
    return render_template('preventive/group_details.html',
                           group=group,
                           activities=activities,
                           documents=documents,
                           equipments=equipments, schedules=schedules)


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

@preventive_bp.route('/como-funciona')
@login_required
def how_it_works():
    """Explica el preventivo de punta a punta con las cifras reales de la planta."""
    from datetime import datetime
    from app.models.standard_activity import StandardActivity
    active = FrequencyGroup.query.filter_by(is_active=True).all()
    covered = {e.id for g in active for e in g.equipments}
    main_equipment = Equipment.query.filter(Equipment.status != 'Retirado', db.or_(Equipment.asset_level.is_(None), Equipment.asset_level == 'equipo')).all()
    overdue = (PreventiveSchedule.query.join(FrequencyGroup, FrequencyGroup.id == PreventiveSchedule.group_id)
               .filter(FrequencyGroup.is_active.is_(True), PreventiveSchedule.equipment_id.isnot(None),
                       PreventiveSchedule.next_due_date < datetime.utcnow()).count())
    from app.services import gamas
    stats = {'gamas': len(active), 'tareas': sum(len([a for a in g.activities if a.is_active]) for g in active),
             'catalogo': StandardActivity.query.filter_by(is_active=True).count(),
             'equipos': len(main_equipment), 'con_preventivo': len([e for e in main_equipment if e.id in covered]),
             'vencidos': overdue, 'repetidas': len(gamas.duplicates()),
             'sin_equipos': len([g for g in active if not g.equipments]),
             'sin_tareas': len([g for g in active if not [a for a in g.activities if a.is_active]])}
    without = [e for e in main_equipment if e.id not in covered][:12]
    return render_template('preventive/how_it_works.html', stats=stats, without=without)


@preventive_bp.route('/mapa-estructural')
@login_required
def structure_map():
    """Mapa estructural: cómo se relacionan equipos, gamas, actividades y responsables (diagrama de carriles)."""
    q = (request.args.get('q') or '').strip().lower()
    groups = FrequencyGroup.query.filter_by(is_active=True).order_by(FrequencyGroup.name).all()
    rows = []
    for g in groups:
        acts = [a for a in g.activities if a.is_active]
        eqs = list(g.equipments)
        text = ' '.join([g.name] + [e.code + ' ' + e.name for e in eqs] + [a.name for a in acts]).lower()
        if q and q not in text:
            continue
        executors = []
        for a in acts:
            people = [r.user for r in (a.responsibles or []) if r.user]
            executors.append((a, people))
        rows.append({'group': g, 'equipments': eqs, 'activities': executors})
    return render_template('preventive/structure_map.html', rows=rows, q=request.args.get('q') or '')
