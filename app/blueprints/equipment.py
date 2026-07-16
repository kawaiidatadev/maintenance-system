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

# 🔥 NUEVA IMPORTACIÓN: funciones de moneda
from app.utils.currency_utils import get_currency_choices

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
    equipments = Equipment.query.order_by(Equipment.code).all()
    # 🔥 CORREGIDO: Ya no pasamos 'systems' porque no se usa en list.html
    # 🔥 Pasamos currency_choices por si se necesita en el template
    currency_choices = get_currency_choices(include_empty=False)
    return render_template('equipment/list.html', equipments=equipments, currency_choices=currency_choices)


from app.services.ram_service import calculate_ram_indicators


@equipment_bp.route('/<int:id>')
@login_required
def view_equipment(id):
    equipment = Equipment.query.get_or_404(id)

    # Calcular indicadores RAM (solo una vez)
    ram_data = calculate_ram_indicators(equipment.id)
    print("RAM DATA KEYS:", ram_data.keys() if ram_data else "None")
    if ram_data:
        print("RAM DATA KEYS:", list(ram_data.keys()))
        print("period_operating_hours:", ram_data.get('period_operating_hours'))
    else:
        print("RAM DATA is None")

    # Obtener últimas lecturas si existen
    readings = EquipmentReading.query.filter_by(equipment_id=id).order_by(
        EquipmentReading.reading_date.desc()
    ).limit(5).all()

    return render_template('equipment/view.html',
                           equipment=equipment,
                           readings=readings,
                           ram_data=ram_data)


@equipment_bp.route('/create', methods=['GET', 'POST'])
@login_required
@admin_or_supervisor_required
@check_limit('equipment', redirect_url='equipment.list_equipment')
def create_equipment():
    if request.method == 'POST':
        code = request.form.get('code')
        name = request.form.get('name')
        category = request.form.get('category')
        location = request.form.get('location')
        plant_section = request.form.get('plant_section')
        system_id = request.form.get('system_id')
        system_id = int(system_id) if system_id and system_id != '' else None
        status = request.form.get('status')
        description = request.form.get('description')

        if Equipment.query.filter_by(code=code).first():
            flash('El código de equipo ya existe', 'danger')
            return redirect(url_for('equipment.create_equipment'))

        equipment = Equipment(
            code=code,
            name=name,
            category=category,
            location=location,
            plant_section=plant_section,
            system_id=system_id,
            status=status,
            description=description,
            # 🔥 NUEVOS CAMPOS ECONÓMICOS
            currency_code=request.form.get('currency_code') or 'MXN',
            equipment_cost=float(request.form.get('equipment_cost')) if request.form.get(
                'equipment_cost') and request.form.get('equipment_cost') != '' else None,
            downtime_cost=float(request.form.get('downtime_cost')) if request.form.get(
                'downtime_cost') and request.form.get('downtime_cost') != '' else None
        )
        # 🔥 Calcular repair_cost automáticamente
        equipment.calculate_repair_cost()

        db.session.add(equipment)
        db.session.commit()

        # ============================================
        # INCREMENTAR CONTADOR DE LICENCIA
        # ============================================
        LicenseService.increment_count('equipment')

        # Mostrar advertencia si quedan pocos registros
        remaining = LicenseService.get_remaining('equipment')
        if remaining <= 3 and remaining > 0 and not LicenseService.is_unlimited():
            flash(
                f'⚠️ Te quedan {remaining} equipos disponibles en el plan gratuito. Considera actualizar a ilimitado.',
                'info')

        flash(f'Equipo {code} - {name} creado exitosamente', 'success')
        return redirect(url_for('equipment.list_equipment'))

    # ============================================
    # GET: Mostrar formulario
    # ============================================
    systems = System.query.order_by(System.code).all()
    # 🔥 OBTENER OPCIONES DE MONEDA PARA EL FORMULARIO
    currency_choices = get_currency_choices(include_empty=False)
    return render_template('equipment/create.html', systems=systems, currency_choices=currency_choices)


@equipment_bp.route('/edit/<int:id>', methods=['GET', 'POST'])
@login_required
@admin_or_supervisor_required
def edit_equipment(id):
    equipment = Equipment.query.get_or_404(id)

    if request.method == 'POST':
        # ============================================
        # CAMPOS BÁSICOS
        # ============================================
        equipment.code = request.form.get('code')
        equipment.name = request.form.get('name')
        equipment.category = request.form.get('category')
        equipment.location = request.form.get('location')
        equipment.plant_section = request.form.get('plant_section')

        system_id = request.form.get('system_id')
        equipment.system_id = int(system_id) if system_id and system_id != '' else None

        equipment.status = request.form.get('status')
        equipment.description = request.form.get('description')

        # ============================================
        # ATRIBUTOS TÉCNICOS
        # ============================================
        equipment.manufacturer = request.form.get('manufacturer') or None
        equipment.model = request.form.get('model') or None
        equipment.serial_number = request.form.get('serial_number') or None
        inst_date = request.form.get('installation_date')
        equipment.installation_date = datetime.strptime(inst_date, '%Y-%m-%d').date() if inst_date else None

        # ============================================
        # ATRIBUTOS AVANZADOS
        # ============================================
        estimated_life = request.form.get('estimated_life_hours')
        equipment.estimated_life_hours = float(estimated_life) if estimated_life and estimated_life != '' else None

        commissioning_date = request.form.get('commissioning_date')
        equipment.commissioning_date = datetime.strptime(commissioning_date,
                                                         '%Y-%m-%d').date() if commissioning_date else None

        equipment.recommended_specialty = request.form.get('recommended_specialty') or None

        last_maintenance = request.form.get('last_maintenance_date')
        equipment.last_maintenance_date = datetime.strptime(last_maintenance,
                                                            '%Y-%m-%d').date() if last_maintenance else None

        # ============================================
        # 🔥 DATOS ECONÓMICOS Y MONEDA
        # ============================================
        equipment.currency_code = request.form.get('currency_code') or 'MXN'
        equipment_cost = request.form.get('equipment_cost')
        equipment.equipment_cost = float(equipment_cost) if equipment_cost and equipment_cost != '' else None
        downtime_cost = request.form.get('downtime_cost')
        equipment.downtime_cost = float(downtime_cost) if downtime_cost and downtime_cost != '' else None
        # Calcular repair_cost automáticamente
        equipment.calculate_repair_cost()

        # ============================================
        # MEDICIÓN DE TIEMPO DE OPERACIÓN
        # ============================================
        operating_method = request.form.get('operating_time_method')
        equipment.operating_time_method = operating_method if operating_method else None

        if operating_method == 'manual_fixed':
            daily_hours = request.form.get('daily_operating_hours')
            equipment.daily_operating_hours = float(daily_hours) if daily_hours and daily_hours != '' else None
            days_per_week = request.form.get('operating_days_per_week')
            equipment.operating_days_per_week = int(days_per_week) if days_per_week and days_per_week != '' else None
            equipment.initial_counter_value = None
            equipment.last_counter_value = None
        elif operating_method == 'counter_reading':
            initial_value = request.form.get('initial_counter_value')
            equipment.initial_counter_value = float(initial_value) if initial_value and initial_value != '' else None
            last_value = request.form.get('last_counter_value')
            equipment.last_counter_value = float(last_value) if last_value and last_value != '' else None
            equipment.daily_operating_hours = None
            equipment.operating_days_per_week = None
        else:
            equipment.daily_operating_hours = None
            equipment.operating_days_per_week = None
            equipment.initial_counter_value = None
            equipment.last_counter_value = None

        # ============================================
        # CÁLCULOS AUTOMÁTICOS
        # ============================================
        if equipment.estimated_life_hours and equipment.total_operating_hours is not None:
            equipment.life_remaining_hours = max(0, equipment.estimated_life_hours - equipment.total_operating_hours)
        else:
            equipment.life_remaining_hours = None

        equipment.update_operating_hours()
        equipment.updated_at = datetime.utcnow()
        db.session.commit()

        flash(f'Equipo {equipment.code} actualizado', 'success')
        return redirect(url_for('equipment.view_equipment', id=equipment.id))

    # ============================================
    # GET: Mostrar formulario
    # ============================================
    systems = System.query.order_by(System.code).all()
    # 🔥 OBTENER OPCIONES DE MONEDA
    currency_choices = get_currency_choices(include_empty=False)
    return render_template('equipment/edit.html',
                           equipment=equipment,
                           systems=systems,
                           currency_choices=currency_choices)


@equipment_bp.route('/delete/<int:id>')
@login_required
@admin_or_supervisor_required
def delete_equipment(id):
    equipment = Equipment.query.get_or_404(id)
    code = equipment.code
    db.session.delete(equipment)
    db.session.commit()

    # ============================================
    # DECREMENTAR CONTADOR DE LICENCIA
    # ============================================
    LicenseService.decrement_count('equipment')

    flash(f'Equipo {code} eliminado', 'success')
    return redirect(url_for('equipment.list_equipment'))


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

        upload_folder = os.path.join(current_app.root_path, 'static', 'uploads', 'equipment')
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
    roots = Equipment.query.filter_by(parent_id=None).order_by(Equipment.code).all()
    return render_template('equipment/tree.html', roots=roots)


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

        if reading_value and reading_value != '':
            reading = EquipmentReading(
                equipment_id=equipment.id,
                reading_value=float(reading_value),
                operator_id=current_user.id,
                notes=notes
            )
            db.session.add(reading)

            equipment.last_counter_value = float(reading_value)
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