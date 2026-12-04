# app/blueprints/equipment.py
from flask import Blueprint, render_template, request, redirect, url_for, flash, jsonify
from flask_login import login_required, current_user
from app import db
from app.models.equipment import Equipment
from app.models.system import System
from werkzeug.utils import secure_filename
import os
from flask import current_app
from app.models.equipment_reading import EquipmentReading
from datetime import datetime
from app.decorators import check_limit
from app.services.license_service import LicenseService
from app.models.work_order import WorkOrder
from datetime import datetime, date
from sqlalchemy import func

# 🔥 NUEVA IMPORTACIÓN: funciones de moneda y safe_float
from app.utils.currency_utils import get_currency_choices, safe_float

equipment_bp = Blueprint('equipment', __name__, url_prefix='/equipment')


def admin_or_supervisor_required(func):
    """Decorador para requerir rol admin o supervisor"""
    from functools import wraps
    @wraps(func)
    def decorated_view(*args, **kwargs):
        if not current_user.is_authenticated or current_user.role not in ['admin', 'supervisor']:
            flash('Acceso denegado. Se requieren permisos de administrador o supervisor.', 'danger')
            return redirect(url_for('dashboard.index'))
        return func(*args, **kwargs)

    return decorated_view


def allowed_file(filename):
    ALLOWED_EXTENSIONS = {'png', 'jpg', 'jpeg', 'gif'}
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS


@equipment_bp.route('/')
@login_required
def list_equipment():
    from app.services.equipment_360 import pending_flags
    everything = Equipment.query.order_by(Equipment.code).all()
    flags = pending_flags(everything)
    view = request.args.get('vista') or ''
    counts = {'todos': len(everything),
              'pendientes': sum(1 for e in everything if any(f[0] == 'sin_analisis' for f in flags[e.id])),
              'analizados': sum(1 for e in everything if e.criticality),
              'sin_plan': sum(1 for e in everything if any(f[0] == 'sin_plan' for f in flags[e.id]))}
    if view == 'pendientes':
        equipments = [e for e in everything if any(f[0] == 'sin_analisis' for f in flags[e.id])]
    elif view == 'analizados':
        equipments = [e for e in everything if e.criticality]
    elif view == 'sin_plan':
        equipments = [e for e in everything if any(f[0] == 'sin_plan' for f in flags[e.id])]
    else:
        equipments = everything
    currency_choices = get_currency_choices(include_empty=False)
    return render_template('equipment/list.html', equipments=equipments, currency_choices=currency_choices, flags=flags,
                           view=view, counts=counts)


from app.services.ram_service import calculate_ram_indicators
from app.storage import upload_dir


@equipment_bp.route('/<int:id>')
@login_required
def view_equipment(id):
    equipment = Equipment.query.get_or_404(id)

    # Calcular indicadores RAM (solo una vez)
    ram_data = calculate_ram_indicators(equipment.id)

    # Obtener últimas lecturas si existen
    readings = EquipmentReading.query.filter_by(equipment_id=id).order_by(
        EquipmentReading.reading_date.desc()
    ).limit(5).all()

    from app.services.equipment_360 import overview
    return render_template('equipment/view.html',
                           equipment=equipment,
                           readings=readings,
                           ram_data=ram_data,
                           overview=overview(equipment),
                           now_year=datetime.utcnow().year)


def _date(value):
    try:
        return datetime.strptime(value, '%Y-%m-%d').date() if value else None
    except ValueError:
        return None


def _num(value):
    return safe_float(value) if value not in (None, '') else None


def _fill_equipment(equipment, form):
    """Copia el formulario al equipo (ya validado y con formato en app/core/data_quality.py)."""
    for name in ('name', 'category', 'location', 'plant_section'):
        setattr(equipment, name, form.get(name) or None)
    equipment.code = form.get('code') or equipment.code
    system_id = form.get('system_id')
    equipment.system_id = int(system_id) if system_id and system_id.isdigit() else None
    if form.get('status') in ('Operativo', 'Mantenimiento', 'Fuera de Servicio', 'Retirado'):
        equipment.status = form.get('status')
    equipment.description = form.get('description') or None
    for name in ('manufacturer', 'model', 'serial_number', 'recommended_specialty'):
        if name in form:
            setattr(equipment, name, form.get(name) or None)
    if 'asset_level' in form:
        equipment.asset_level = form.get('asset_level') if form.get('asset_level') in ('equipo', 'subconjunto', 'componente') else 'equipo'
    if 'parent_id' in form:
        parent_id = form.get('parent_id')
        parent_id = int(parent_id) if parent_id and parent_id.isdigit() else None
        if parent_id and equipment.id and (parent_id == equipment.id or equipment.id in [a.id for a in _ancestors_of(parent_id)]):
            raise ValueError('Un equipo no puede pertenecer a sí mismo ni a uno de sus componentes.')
        equipment.parent_id = parent_id
        if parent_id and equipment.asset_level == 'equipo':
            equipment.asset_level = 'subconjunto'
    if 'location_id' in form:
        location_id = form.get('location_id')
        equipment.location_id = int(location_id) if location_id and location_id.isdigit() else None
    if 'strategies' in form or 'asset_level' in form:
        from app.blueprints.assets.models import STRATEGY_LABELS
        equipment.strategies = ','.join(s for s in form.getlist('strategies') if s in STRATEGY_LABELS) or None
    if 'warranty_notes' in form:
        equipment.warranty_notes = form.get('warranty_notes') or None
    if 'responsible_id' in form:
        rid = form.get('responsible_id')
        equipment.responsible_id = int(rid) if rid and rid.isdigit() else None
    for name, size in (('external_code', 60), ('fixed_asset_code', 60), ('cost_center', 40)):
        if name in form:
            setattr(equipment, name, (form.get(name) or '').strip()[:size] or None)
    if 'useful_life_years' in form:
        equipment.useful_life_years = _num(form.get('useful_life_years'))
    if 'end_of_support_date' in form:
        equipment.end_of_support_date = _date(form.get('end_of_support_date'))
    if 'spec_key' in form:
        from app.models.tech_spec import TechSpec
        catalog = {t.name.lower(): t for t in TechSpec.query.all()}
        keys, values = form.getlist('spec_key'), form.getlist('spec_value')
        mins, maxs = form.getlist('spec_min'), form.getlist('spec_max')
        specs = {}
        for i, k in enumerate(keys):
            k = (k or '').strip()[:60]
            v = ((values[i] if i < len(values) else '') or '').strip()[:200]
            lo = ((mins[i] if i < len(mins) else '') or '').strip()[:30]
            hi = ((maxs[i] if i < len(maxs) else '') or '').strip()[:30]
            if not k:
                continue
            spec = catalog.get(k.lower())
            if spec is not None:
                k = spec.name
            if spec is not None and spec.kind == 'rango':
                if lo or hi:
                    specs[k] = {'min': _num(lo) if _num(lo) is not None else lo, 'max': _num(hi) if _num(hi) is not None else hi,
                                'unit': spec.unit or ''}
            elif v:
                if spec is not None and spec.kind == 'numero' and spec.unit and not v.lower().endswith(spec.unit.lower()):
                    v = f'{v} {spec.unit}'
                specs[k] = v
        equipment.specs = specs or None
    for name in ('installation_date', 'commissioning_date', 'last_maintenance_date', 'warranty_until'):
        if name in form:
            setattr(equipment, name, _date(form.get(name)))
    if 'estimated_life_hours' in form:
        equipment.estimated_life_hours = _num(form.get('estimated_life_hours'))
    equipment.currency_code = form.get('currency_code') or equipment.currency_code or 'MXN'
    equipment.equipment_cost = _num(form.get('equipment_cost'))
    equipment.downtime_cost = _num(form.get('downtime_cost'))
    equipment.calculate_repair_cost()
    if 'operating_time_method' in form:
        method = form.get('operating_time_method') or None
        equipment.operating_time_method = method
        equipment.daily_operating_hours = _num(form.get('daily_operating_hours')) if method in ('manual_fixed', 'monthly_record') else None
        days = _num(form.get('operating_days_per_week')) if method in ('manual_fixed', 'monthly_record') else None
        equipment.operating_days_per_week = int(days) if days is not None else None
        equipment.initial_counter_value = _num(form.get('initial_counter_value')) if method == 'counter_reading' else None
        equipment.last_counter_value = _num(form.get('last_counter_value')) if method == 'counter_reading' else None
    if equipment.estimated_life_hours and equipment.total_operating_hours is not None:
        equipment.life_remaining_hours = max(0, safe_float(equipment.estimated_life_hours) - safe_float(equipment.total_operating_hours))
    else:
        equipment.life_remaining_hours = None


def _ancestors_of(equipment_id):
    node = db.session.get(Equipment, equipment_id)
    return ([node] + node.ancestors) if node else []


def _form_page(equipment):
    from app.blueprints.assets.models import ASSET_LEVELS, STRATEGIES, AssetLocation
    parents = [p for p in Equipment.query.filter(Equipment.status != 'Retirado').order_by(Equipment.code)
               if not equipment.id or (p.id != equipment.id and equipment.id not in [a.id for a in p.ancestors])]
    return render_template('equipment/form.html', equipment=equipment, systems=System.query.order_by(System.code).all(),
                           currency_choices=get_currency_choices(include_empty=False), asset_levels=ASSET_LEVELS, strategies=STRATEGIES,
                           parents=parents, locations=AssetLocation.query.filter_by(is_active=True).order_by(AssetLocation.code).all(),
                           users=_active_users(), tech_specs=_tech_specs(),
                           spec_kinds={t.name.lower(): {'kind': t.kind, 'unit': t.unit or ''} for t in _tech_specs()},
                           loc_texts=_distinct(Equipment.location), section_texts=_distinct(Equipment.plant_section),
                           specialty_labels=_specialty_labels())


def _specialty_labels():
    from app.services.specialties import choices
    base = ['Electromecánico', 'Eléctrico', 'Mecánico', 'Electrónico', 'Neumático', 'Hidráulico']
    from app.services.specialties import canonical
    have = {canonical(b) for b in base}
    return base + [label for value, label in choices() if value not in have and canonical(label) not in have]


def _distinct(column):
    from app.blueprints.assets.models import AssetLocation
    values = {(v or '').strip() for (v,) in db.session.query(column).distinct() if v and v.strip()}
    if column is Equipment.location:          # los niveles altos de la jerarquía también son ubicaciones
        values |= {n.name for n in AssetLocation.query.filter(AssetLocation.parent_id.is_(None))}
    return sorted(values, key=str.lower)


def _tech_specs():
    from app.models.tech_spec import TechSpec
    return TechSpec.query.filter_by(is_active=True).order_by(TechSpec.name).all()


def _active_users():
    from app.models.user import User
    return User.query.filter(User.is_active.is_(True), User.deleted_at.is_(None)).order_by(User.full_name, User.username).all()


@equipment_bp.route('/create', methods=['GET', 'POST'])
@login_required
@admin_or_supervisor_required
@check_limit('equipment', redirect_url='equipment.list_equipment')
def create_equipment():
    equipment = Equipment(status='Operativo', currency_code='MXN', asset_level='equipo')
    parent = db.session.get(Equipment, request.args.get('padre', type=int) or 0)
    if parent and request.method == 'GET':   # alta de un componente desde la ficha del equipo
        equipment.parent_id, equipment.asset_level = parent.id, 'componente'
        equipment.location_id, equipment.system_id = parent.location_id, parent.system_id
        equipment.location, equipment.plant_section = parent.location, parent.plant_section
    if request.method == 'POST':
        from app.core.record_codes import take
        code, code_error = take('equipment', request.form)
        try:
            _fill_equipment(equipment, request.form)
        except ValueError as exc:
            flash(str(exc), 'danger')
            return _form_page(equipment)
        if code_error:
            flash(code_error, 'danger')
            return _form_page(equipment)
        equipment.code = code
        db.session.add(equipment)
        equipment.update_operating_hours()
        db.session.commit()
        LicenseService.increment_count('equipment')
        remaining = LicenseService.get_remaining('equipment')
        if 0 < remaining <= 3 and not LicenseService.is_unlimited():
            flash(f'Te quedan {remaining} equipos disponibles en el plan gratuito.', 'info')
        flash(f'Equipo {equipment.code} · {equipment.name} registrado.', 'success')
        return redirect(url_for('equipment.view_equipment', id=equipment.id))
    return _form_page(equipment)


@equipment_bp.route('/edit/<int:id>', methods=['GET', 'POST'])
@login_required
@admin_or_supervisor_required
def edit_equipment(id):
    equipment = Equipment.query.get_or_404(id)
    if request.method == 'POST':
        from app.core.record_codes import take
        code, code_error = take('equipment', request.form, equipment)
        try:
            _fill_equipment(equipment, request.form)
            if code_error:
                raise ValueError(code_error)
        except ValueError as exc:
            db.session.rollback()
            flash(str(exc), 'danger')
            return redirect(url_for('equipment.edit_equipment', id=id))
        equipment.code = code
        equipment.update_operating_hours()
        equipment.updated_at = datetime.utcnow()
        db.session.commit()
        flash(f'Equipo {equipment.code} actualizado', 'success')
        return redirect(url_for('equipment.view_equipment', id=equipment.id))
    return _form_page(equipment)


def _history_of(equipment_id):
    """Registros que dependen del equipo (no se borra si tiene historia)."""
    from app.models.preventive_schedule import PreventiveSchedule
    from app.blueprints.incidents.models import Incident
    from app.blueprints.assets.models import AssetChange
    from app.blueprints.consumables.models import ConsumptionRecord
    from app.blueprints.documents.models import DocumentLink
    from app.blueprints.external_services.models import ExternalService
    from app.blueprints.reliability.models import AssetFunction
    from app.blueprints.spare_parts.models import EquipmentSparePart
    from app.models.measurement import OperatingMonth, ProcessVariable, SamplingPlan
    from app.models.preventive_execution_log import PreventiveExecutionLog
    checks = (('órdenes de trabajo', WorkOrder.query.filter_by(equipment_id=equipment_id)),
              ('avisos', Incident.query.filter_by(equipment_id=equipment_id)),
              ('lecturas', EquipmentReading.query.filter_by(equipment_id=equipment_id)),
              ('programas preventivos', PreventiveSchedule.query.filter_by(equipment_id=equipment_id)),
              ('ejecuciones de preventivo', PreventiveExecutionLog.query.filter_by(equipment_id=equipment_id)),
              ('consumos de material', ConsumptionRecord.query.filter_by(equipment_id=equipment_id)),
              ('servicios externos', ExternalService.query.filter_by(equipment_id=equipment_id)),
              ('refacciones ligadas', EquipmentSparePart.query.filter_by(equipment_id=equipment_id)),
              ('documentos', DocumentLink.query.filter_by(equipment_id=equipment_id)),
              ('análisis RCM', AssetFunction.query.filter_by(equipment_id=equipment_id)),
              ('variables de proceso', ProcessVariable.query.filter_by(equipment_id=equipment_id)),
              ('muestreos', SamplingPlan.query.filter_by(equipment_id=equipment_id)),
              ('meses de tiempo operativo', OperatingMonth.query.filter_by(equipment_id=equipment_id)),
              ('cambios registrados', AssetChange.query.filter_by(equipment_id=equipment_id)))
    out = []
    for label, q in checks:
        try:
            n = q.count()
        except Exception:   # noqa: BLE001 - tabla de un módulo ausente
            db.session.rollback()
            continue
        if n:
            out.append((label, n))
    return out


@equipment_bp.route('/delete/<int:id>', methods=['POST'])
@login_required
@admin_or_supervisor_required
def delete_equipment(id):
    equipment = Equipment.query.get_or_404(id)
    code = equipment.code
    history = _history_of(id)
    if equipment.components:
        history.append(('componentes', len(equipment.components)))
    if history:
        equipment.status = 'Retirado'
        db.session.commit()
        flash(f'{code} tiene historial ({", ".join(f"{n} {l}" for l, n in history)}): se marcó como «Retirado» en lugar de '
              'borrarlo, para no perder ese historial.', 'warning')
        return redirect(url_for('equipment.view_equipment', id=id))
    try:
        db.session.delete(equipment)
        db.session.commit()
    except Exception as exc:
        db.session.rollback()
        current_app.logger.exception('Borrar equipo')
        flash(f'No se pudo borrar {code}: está relacionado con otros registros. Márcalo como «Retirado».', 'danger')
        return redirect(url_for('equipment.view_equipment', id=id))
    LicenseService.decrement_count('equipment')
    flash(f'Equipo {code} eliminado', 'success')
    return redirect(url_for('equipment.list_equipment'))


@equipment_bp.route('/systems')
@login_required
def systems():
    edit = db.session.get(System, request.args.get('editar', type=int) or 0)
    return render_template('equipment/systems.html', systems=System.query.order_by(System.code).all(), edit=edit,
                           can_edit=current_user.role in ('admin', 'supervisor'))


@equipment_bp.route('/systems/save', methods=['POST'])
@login_required
@admin_or_supervisor_required
def system_save():
    system = db.session.get(System, request.form.get('system_id', type=int) or 0) or System()
    from app.core.record_codes import take
    code, code_error = take('system', request.form, system)
    if code_error:
        flash(code_error, 'danger')
        return redirect(url_for('equipment.systems', editar=system.id) if system.id else url_for('equipment.systems'))
    system.code = code
    system.name = request.form.get('name')
    system.location = request.form.get('location') or None
    system.description = request.form.get('description') or None
    if not system.id:
        db.session.add(system)
    db.session.commit()
    flash(f'Sistema {system.code} guardado.', 'success')
    return redirect(url_for('equipment.systems'))


@equipment_bp.route('/systems/<int:system_id>/delete', methods=['POST'])
@login_required
@admin_or_supervisor_required
def system_delete(system_id):
    system = System.query.get_or_404(system_id)
    if system.equipment:
        flash('Tiene equipos: muévelos a otro sistema antes de borrarlo.', 'danger')
    else:
        db.session.delete(system)
        db.session.commit()
        flash(f'Sistema {system.code} borrado.', 'success')
    return redirect(url_for('equipment.systems'))


@equipment_bp.route('/suggest_code', methods=['POST'])
@login_required
def suggest_code():
    data = request.get_json()
    code = Equipment.generate_code(
        category=data.get('category'),
        location=data.get('location'),
        plant_section=data.get('plant_section')
    )
    return jsonify({'code': code})


@equipment_bp.route('/upload_photo/<int:id>', methods=['POST'])
@login_required
@admin_or_supervisor_required
def upload_photo(id):
    equipment = Equipment.query.get_or_404(id)

    if 'photo' not in request.files:
        flash('No se seleccionó ningún archivo', 'danger')
        return redirect(url_for('equipment.view_equipment', id=id))

    file = request.files['photo']
    if file.filename == '':
        flash('No se seleccionó ningún archivo', 'danger')
        return redirect(url_for('equipment.view_equipment', id=id))

    if file and allowed_file(file.filename):
        filename = secure_filename(f"{equipment.code}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.jpg")

        upload_folder = upload_dir( 'equipment')
        os.makedirs(upload_folder, exist_ok=True)

        file_path = os.path.join(upload_folder, filename)
        file.save(file_path)

        equipment.photo_filename = filename
        db.session.commit()
        flash('Foto actualizada exitosamente', 'success')
    else:
        flash('Formato no permitido. Use JPG, PNG o GIF', 'danger')

    return redirect(url_for('equipment.view_equipment', id=id))


@equipment_bp.route('/tree')
@login_required
def tree_view():
    from app.models.system import System
    systems = System.query.order_by(System.code).all()
    orphans = Equipment.query.filter(Equipment.system_id.is_(None)).order_by(Equipment.code).all()
    return render_template('equipment/tree.html', systems=systems, orphans=orphans)


@equipment_bp.route('/reading_history/<int:id>')
@login_required
def reading_history(id):
    equipment = Equipment.query.get_or_404(id)
    readings = EquipmentReading.query.filter_by(equipment_id=id).order_by(EquipmentReading.reading_date.desc()).all()
    return render_template('equipment/reading_history.html', equipment=equipment, readings=readings)


@equipment_bp.route('/add_reading/<int:id>', methods=['GET', 'POST'])
@login_required
@admin_or_supervisor_required
def add_reading(id):
    equipment = Equipment.query.get_or_404(id)

    if request.method == 'POST':
        reading_value = request.form.get('reading_value')
        notes = request.form.get('notes')

        previous = equipment.last_counter_value
        if reading_value and previous is not None and safe_float(reading_value) < safe_float(previous) \
                and not request.form.get('counter_replaced'):
            flash(f'La lectura ({reading_value} h) es menor que la anterior ({previous:g} h). Si se cambió o reinició el '
                  'horómetro, marca «Se cambió el horómetro».', 'danger')
            return redirect(url_for('equipment.add_reading', id=equipment.id))
        if reading_value and reading_value != '':
            if request.form.get('counter_replaced') and previous is not None:
                notes = ((notes or '') + f' [Cambio de horómetro; lectura anterior {previous:g} h]').strip()
            reading = EquipmentReading(
                equipment_id=equipment.id,
                reading_value=safe_float(reading_value),
                operator_id=current_user.id,
                notes=notes
            )
            db.session.add(reading)

            equipment.last_counter_value = safe_float(reading_value)
            equipment.last_counter_reading_date = datetime.now().date()
            equipment.update_operating_hours()

            db.session.commit()
            flash(f'Lectura de {reading_value} horas registrada para {equipment.code}', 'success')
        else:
            flash('Debe ingresar un valor de lectura', 'danger')

        return redirect(url_for('equipment.reading_history', id=equipment.id))

    return render_template('equipment/add_reading.html', equipment=equipment)


@equipment_bp.route('/create_system', methods=['POST'])
@login_required
@admin_or_supervisor_required
def create_system():
    from app.models.system import System

    code = request.form.get('code')
    name = request.form.get('name')
    description = request.form.get('description')

    if not code or not name:
        return jsonify({'success': False, 'error': 'Código y nombre son requeridos'})

    existing = System.query.filter_by(code=code).first()
    if existing:
        return jsonify({'success': False, 'error': f'El código {code} ya existe'})

    system = System(code=code, name=name, description=description)
    db.session.add(system)
    db.session.commit()

    return jsonify({
        'success': True,
        'system': {
            'id': system.id,
            'code': system.code,
            'name': system.name,
            'description': system.description
        }
    })


@equipment_bp.route('/<int:id>/ram-data', methods=['POST'])
@login_required
def ram_data(id):
    """API para obtener datos RAM con filtro de fechas"""
    from app.services.ram_service import calculate_ram_indicators
    import json

    equipment = Equipment.query.get_or_404(id)
    data = request.get_json()

    date_from = data.get('date_from')
    date_to = data.get('date_to')

    mtbf, mttr, availability, failure_count = calculate_ram_indicators(id, date_from, date_to)

    return jsonify({
        'success': True,
        'mtbf': mtbf,
        'mttr': mttr,
        'availability': availability,
        'failure_count': failure_count
    })


@equipment_bp.route('/<int:id>/export-analysis', methods=['POST'])
@login_required
def export_analysis(id):
    """Exporta el análisis CAR/CAS como archivo de texto"""
    from datetime import datetime
    import json

    equipment = Equipment.query.get_or_404(id)
    data = request.get_json()

    if not data:
        return jsonify({'success': False, 'message': 'No hay datos para exportar'}), 400

    # Construir el contenido del archivo
    lines = []
    lines.append("=" * 60)
    lines.append(f"ANÁLISIS CAR/CAS - EQUIPO: {equipment.code} - {equipment.name}")
    lines.append("=" * 60)
    lines.append("")
    lines.append(f"Fecha del análisis: {datetime.now().strftime('%d/%m/%Y %H:%M')}")
    lines.append("")
    lines.append("-" * 40)
    lines.append("RESULTADO DEL ANÁLISIS")
    lines.append("-" * 40)
    lines.append(data.get('resultado', ''))
    lines.append("")
    lines.append("-" * 40)
    lines.append("DATOS DE ENTRADA")
    lines.append("-" * 40)
    lines.append(f"Costo de Reparación (CR): {data.get('cr', 0)} {equipment.currency_code or 'MXN'}")
    lines.append(f"Costo de Sustitución (CS): {data.get('cs', 0)} {equipment.currency_code or 'MXN'}")
    lines.append(f"Vida Útil Remanente (RUL): {data.get('rul_hours', 0)} horas")
    lines.append(f"Vida útil máquina nueva: {data.get('new_life_years', 0)} años")
    lines.append(f"Umbral de sustitución: {data.get('umbral', 70)}%")
    lines.append("")
    lines.append(f"Puntuación de sustitución: {data.get('score', 0):.0f}/100")
    lines.append(f"Decisión: {data.get('decision', 'No definida')}")
    lines.append("")
    lines.append("=" * 60)
    lines.append("Análisis generado por el Sistema de Gestión de Mantenimiento")
    lines.append("=" * 60)

    content = "\n".join(lines)

    return jsonify({
        'success': True,
        'content': content,
        'filename': f"analisis_{equipment.code}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.txt"
    })


# ============================================================
# FICHA 360: secciones que se cargan al abrir cada pestaña
# ============================================================
EQUIPMENT_SECTIONS = ('mantenimiento', 'ordenes', 'fallas', 'refacciones', 'costos', 'mediciones', 'documentos', 'historial')


@equipment_bp.route('/<int:id>/seccion/<name>')
@login_required
def equipment_section(id, name):
    from app.services import equipment_360 as e360
    equipment = Equipment.query.get_or_404(id)
    if name not in EQUIPMENT_SECTIONS:
        return ('Sección desconocida', 404)
    ctx = {'equipment': equipment}
    if name == 'mantenimiento':
        ctx['m'] = e360.maintenance(equipment)
    elif name == 'ordenes':
        ctx['orders'] = e360.orders(equipment, request.args.get('estado'))
        ctx['estado'] = request.args.get('estado') or ''
    elif name == 'fallas':
        ctx['f'] = e360.failures(equipment)
    elif name == 'refacciones':
        ctx['p'] = e360.parts(equipment)
    elif name == 'costos':
        ctx['c'] = e360.costs(equipment)
    elif name == 'mediciones':
        ctx['m'] = e360.measurements(equipment)
    elif name == 'documentos':
        ctx['docs'] = e360.documents(equipment)
    elif name == 'historial':
        kinds = request.args.getlist('tipo') or None
        ctx['events'] = e360.timeline(equipment, limit=300, kinds=kinds)
        ctx['kinds'] = kinds or []
    return render_template(f'equipment/sections/{name}.html', **ctx)


@equipment_bp.route('/<int:id>/expediente.xlsx')
@login_required
def equipment_dossier_export(id):
    """Expediente completo del equipo en Excel: ficha, órdenes, preventivos, fallas, refacciones, costos e historial."""
    import io
    import openpyxl
    from openpyxl.styles import Font
    from flask import send_file
    from app.services import equipment_360 as e360
    from app.services.money import fmt
    e = Equipment.query.get_or_404(id)
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = 'Ficha'
    rows = [('Código', e.code), ('Nombre', e.name), ('Tipo', e.category), ('Estado', e.status), ('Criticidad', e.criticality),
            ('Modelo de mantenimiento', e.maintenance_model), ('Fabricante', e.manufacturer), ('Modelo', e.model), ('Serie', e.serial_number),
            ('Ubicación', e.location_node.name if e.location_node else e.location), ('Responsable', (e.responsible.full_name or e.responsible.username) if e.responsible else None),
            ('Instalación', e.installation_date), ('Puesta en marcha', e.commissioning_date), ('Valor', float(e.equipment_cost) if e.equipment_cost else None),
            ('Moneda', e.currency_code), ('Vida útil (años)', e.useful_life_years), ('Fin de soporte', e.end_of_support_date),
            ('Código ERP', e.external_code), ('Activo fijo', e.fixed_asset_code), ('Centro de costo', e.cost_center)]
    from app.models.tech_spec import spec_text
    rows += [(f'Dato técnico · {k}', spec_text(v)) for k, v in (e.specs or {}).items()]
    for r in rows:
        ws.append(list(r))
    for row in ws.iter_rows(max_col=1):
        row[0].font = Font(bold=True)
    ws.column_dimensions['A'].width = 28
    ws.column_dimensions['B'].width = 50

    def sheet(title, header, data):
        sh = wb.create_sheet(title)
        sh.append(header)
        for c in sh[1]:
            c.font = Font(bold=True)
        for d in data:
            sh.append(list(d))
    sheet('Órdenes', ['Folio', 'Tipo', 'Estado', 'Prioridad', 'Creada', 'Terminada', 'Horas de paro', 'Horas hombre', 'Descripción'],
          [(o.number, o.work_type, o.status, o.priority_level, o.created_at, o.completion_date, o.downtime_hours, o.labor_hours,
            (o.problem_description or '')[:300]) for o in e360.orders(e)])
    m = e360.maintenance(e)
    sheet('Preventivos', ['Gama', 'Frecuencia', 'Próxima fecha', 'Situación'],
          [(s.group.name, s.group.frequency_label, s.next_due_date, st[2]) for s, st in m['schedules']])
    f = e360.failures(e)
    sheet('Fallas', ['Modo de falla', 'Veces', 'Horas de paro'],
          [(k, n, round(dict(f['downtime_by_mode']).get(k, 0), 1)) for k, n in f['by_mode']])
    p = e360.parts(e)
    sheet('Refacciones', ['Código', 'Refacción', 'Por equipo', 'Existencia', 'Consumido (histórico)'],
          [(x['part'].code, x['part'].name, x['qty'], x['stock'], next((u['qty'] for u in p['used'] if u['part'] and u['part'].id == x['part'].id), 0)) for x in p['bom']]
          + [(u['part'].code, u['part'].name, '', '', u['qty']) for u in p['used'] if u['part'] and u['part'].id not in {x['part'].id for x in p['bom']}])
    c = e360.costs(e)
    sheet('Costos', ['Rubro', f'Monto ({c["summary"].currency})'], [(label, float(t.amount)) for label, t in c['rubros']]
          + [('Total', float(c['summary'].total.amount))] + [('', '')] + [(f'Año {y}', round(v, 2)) for y, v in c['by_year'].items()])
    sheet('Historial', ['Fecha', 'Tipo', 'Evento', 'Detalle'], [(ev['when'], ev['kind'], ev['title'], ev['detail']) for ev in e360.timeline(e, limit=1000)])
    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return send_file(buf, as_attachment=True, download_name=f'expediente_{e.code}.xlsx',
                     mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
