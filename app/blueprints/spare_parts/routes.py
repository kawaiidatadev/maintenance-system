# app/blueprints/spare_parts/routes.py

import os
import re
from datetime import datetime, timedelta
from functools import wraps
from decimal import Decimal

from app import db
from app.blueprints.spare_parts.forms import SparePartForm
from app.blueprints.spare_parts.models import ActivitySparePart, EquipmentSparePart, InventoryStock, SparePart, \
    SparePartDocument, SparePartMovement, StockAlert
from app.models.equipment import Equipment
from app.models.preventive_activity import PreventiveActivity
from app.models.system import System
from flask import current_app, flash, jsonify, redirect, render_template, request, send_from_directory, url_for
from flask_login import current_user, login_required
from werkzeug.utils import secure_filename

from . import spare_parts_bp
from .services import get_or_create_stock, register_movement, transfer_stock
from app.decorators import check_limit
from app.services.license_service import LicenseService
from flask import current_app, flash, jsonify, redirect, render_template, request, send_from_directory, url_for
from app.storage import upload_dir, static_path

# ============================================================
# FUNCIONES AUXILIARES DE SEGURIDAD
# ============================================================

def safe_float(value, default=0.0):
    """Convierte a float de forma segura, manejando None, Decimal, str."""
    if value is None:
        return default
    if isinstance(value, Decimal):
        return float(value)
    try:
        return float(value)
    except (ValueError, TypeError):
        return default


def safe_int(value, default=0):
    """Convierte a int de forma segura."""
    if value is None:
        return default
    try:
        return int(value)
    except (ValueError, TypeError):
        return default


# Configuración de extensiones permitidas
ALLOWED_EXTENSIONS = {'pdf', 'jpg', 'jpeg', 'png', 'gif', 'doc', 'docx', 'xls', 'xlsx', 'zip', 'rar', 'stl', '3ds',
                      'step'}


def admin_required(func):
    @wraps(func)
    def decorated_view(*args, **kwargs):
        if not current_user.is_authenticated or current_user.role != 'admin':
            flash('Acceso denegado. Se requieren permisos de administrador.', 'danger')
            return redirect(url_for('dashboard.index'))
        return func(*args, **kwargs)

    return decorated_view


def save_uploaded_file(file, part_id):
    """Guarda la imagen subida y retorna la ruta relativa"""
    if not file or file.filename == '':
        return None
    ext = file.filename.rsplit('.', 1)[1].lower()
    filename = f"spare_{part_id}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.{ext}"
    upload_folder = upload_dir( 'spare_parts')
    os.makedirs(upload_folder, exist_ok=True)
    filepath = os.path.join(upload_folder, filename)
    file.save(filepath)
    return f'uploads/spare_parts/{filename}'


# ------------------- Catálogo de refacciones -------------------
@spare_parts_bp.route('/')
@login_required
def index():
    parts = SparePart.query.filter_by(is_active=True).order_by(SparePart.code).all()
    return render_template('spare_parts/index.html', parts=parts)


def _apply_master_fields(part):
    """Código del ERP y obsolescencia (descontinuada y la refacción que la reemplaza)."""
    part.external_code = (request.form.get('external_code') or '').strip()[:60] or None
    part.is_discontinued = request.form.get('is_discontinued') == '1'
    if 'stock_class' in request.form:                     # clase A/B/C (también se decide con el diagrama)
        part.stock_class = request.form.get('stock_class') if request.form.get('stock_class') in ('A', 'B', 'C') else None
    code = (request.form.get('replacement_code') or '').strip()
    repl = SparePart.query.filter(SparePart.code == code).first() if code else None
    part.replacement_part_id = repl.id if repl and repl.id != part.id else None
    if code and not part.replacement_part_id:
        flash(f'No se encontró la refacción {code} para marcarla como reemplazo.', 'warning')
    if 'emergency_condition' in request.form:             # sección «emergencia» del formulario
        _apply_emergency(part, request.form.get('is_emergency') in ('y', '1', 'on', 'True', 'true'),
                         request.form.get('emergency_condition'), request.form.get('emergency_notes'))


def _apply_emergency(part, flag, condition=None, notes=None):
    from app.blueprints.spare_parts.models import EMERGENCY_CONDITIONS
    if flag and not part.is_emergency:
        part.emergency_since = datetime.utcnow()
    part.is_emergency = bool(flag)
    if flag:
        part.emergency_condition = condition if condition in EMERGENCY_CONDITIONS else (part.emergency_condition or 'usada')
        if notes is not None:
            part.emergency_notes = (notes or '').strip()[:255] or None
    if 'emergency_condition' in request.form:             # sección «emergencia» del formulario
        _apply_emergency(part, request.form.get('is_emergency') in ('y', '1', 'on', 'True', 'true'),
                         request.form.get('emergency_condition'), request.form.get('emergency_notes'))


def _apply_emergency(part, flag, condition=None, notes=None):
    from app.blueprints.spare_parts.models import EMERGENCY_CONDITIONS
    if flag and not part.is_emergency:
        part.emergency_since = datetime.utcnow()
    part.is_emergency = bool(flag)
    if flag:
        part.emergency_condition = condition if condition in EMERGENCY_CONDITIONS else (part.emergency_condition or 'usada')
        if notes is not None:
            part.emergency_notes = (notes or '').strip()[:255] or None


@spare_parts_bp.route('/<int:id>')
@login_required
def view(id):
    part = SparePart.query.get_or_404(id)
    stock = InventoryStock.query.filter_by(spare_part_id=id).first()
    movements = SparePartMovement.query.filter_by(spare_part_id=id).order_by(
        SparePartMovement.created_at.desc()).limit(20).all()

    from app.models.equipment import Equipment
    from app.models.system import System

    # ✅ CORREGIDO: System NO tiene is_active, se quita el filtro
    systems = System.query.order_by(System.name).all()
    all_equipments = Equipment.query.order_by(Equipment.code).all()
    return render_template('spare_parts/view.html',
                           part=part,
                           stock=stock,
                           movements=movements,
                           systems=systems,
                           all_equipments=all_equipments)


@spare_parts_bp.route('/create', methods=['GET', 'POST'])
@login_required
@admin_required
@check_limit('spare_parts', redirect_url='spare_parts.index')
def create():
    form = SparePartForm()

    # ============================================
    # OBTENER UBICACIONES EXISTENTES PARA EL DATALIST
    # ============================================
    from app.blueprints.spare_parts.models import InventoryStock
    existing_locations = db.session.query(InventoryStock.location_shelf).distinct().filter(
        InventoryStock.location_shelf.isnot(None),
        InventoryStock.location_shelf != ''
    ).all()
    existing_locations = [loc[0] for loc in existing_locations if loc[0]]

    # ============================================
    # FUNCIÓN PARA VALIDAR DUPLICADOS DE UBICACIÓN
    # ============================================
    def validate_location_shelf(warehouse, location_shelf, exclude_stock_id=None):
        """Verifica si ya existe una combinación warehouse + location_shelf (case-insensitive)."""
        if not location_shelf:
            return True  # No validar vacío

        query = InventoryStock.query.filter(
            db.func.lower(InventoryStock.warehouse) == warehouse.lower(),
            db.func.lower(InventoryStock.location_shelf) == location_shelf.lower()
        )
        if exclude_stock_id:
            query = query.filter(InventoryStock.id != exclude_stock_id)
        return query.first() is None

    code_error = None
    if request.method == 'POST':
        from app.core.record_codes import take
        code, code_error = take('spare_part', request.form)
        if code_error:
            flash(code_error, 'danger')
        else:
            form.code.data = code
    if not code_error and form.validate_on_submit():
        import json
        tech_data = None
        if form.technical_data.data:
            try:
                tech_data = json.loads(form.technical_data.data)
            except:
                tech_data = form.technical_data.data

        # ✅ Conversión segura de valores numéricos
        unit_price = safe_float(form.unit_price.data)
        shipping_cost = safe_float(form.shipping_cost.data)
        estimated_life_hours = safe_float(form.estimated_life_hours.data)
        estimated_life_years = safe_float(form.estimated_life_years.data)
        minimum_stock = safe_float(form.minimum_stock.data)
        maximum_stock = safe_float(form.maximum_stock.data)
        reorder_point = safe_float(form.reorder_point.data)

        part = SparePart(
            code=form.code.data,
            name=form.name.data,
            description=form.description.data,
            item_type=form.item_type.data,
            brand=form.brand.data,
            model=form.model.data,
            serial_number=form.serial_number.data,
            supplier=form.supplier.data,
            supplier_part_number=form.supplier_part_number.data,
            category=form.category.data,
            technical_data=tech_data,
            unit=form.unit.data,
            criticality=form.criticality.data,
            purchase_url=form.purchase_url.data,
            unit_price=unit_price,
            shipping_cost=shipping_cost,
            currency_code=form.currency_code.data or 'MXN',
            estimated_life_hours=estimated_life_hours,
            estimated_life_years=estimated_life_years,
            image_path=None,
            barcode=form.barcode.data,
            is_emergency=form.is_emergency.data
        )
        _apply_master_fields(part)
        db.session.add(part)
        db.session.commit()

        # Incrementar contador de licencia
        LicenseService.increment_count('spare_parts')

        # Mostrar advertencia si quedan pocos registros
        remaining = LicenseService.get_remaining('spare_parts')
        if remaining <= 10 and remaining > 0 and not LicenseService.is_unlimited():
            flash(f'⚠️ Te quedan {remaining} refacciones disponibles en el plan gratuito. Actualiza a ilimitado.',
                  'info')

        # ============================================
        # 1. PRIMERO: Determinar la ubicación (con soporte para selección/creación)
        # ============================================
        location_option = request.form.get('location_option', 'existing')
        location_shelf = None

        if location_option == 'existing':
            location_shelf = form.location_shelf.data
        else:
            location_shelf = request.form.get('location_shelf_new', '').strip()

        # Si no se especificó ninguna, usar el valor por defecto
        if not location_shelf:
            location_shelf = 'Consumibles MTTO'

        # ============================================
        # 2. VALIDAR DUPLICADOS DE UBICACIÓN
        # ============================================
        stock = get_or_create_stock(part.id)

        # Verificar si la ubicación ya existe (case-insensitive)
        if not validate_location_shelf(stock.warehouse, location_shelf):
            flash(
                f'⚠️ Ya existe una ubicación "{stock.warehouse} > {location_shelf}". Por favor, selecciona una existente o usa otro nombre.',
                'warning')
            db.session.rollback()
            return render_template('spare_parts/form.html',
                                   form=form,
                                   title='Nueva Refacción',
                                   part=None,
                                   existing_locations=existing_locations)

        # ============================================
        # 3. CREAR EL STOCK CON LA UBICACIÓN VALIDADA
        # ============================================
        stock.minimum_stock = minimum_stock
        stock.maximum_stock = maximum_stock
        stock.reorder_point = reorder_point
        stock.location_shelf = location_shelf
        db.session.commit()

        # ============================================
        # 4. GENERAR CÓDIGOS QR Y BARRAS
        # ============================================
        from app.blueprints.spare_parts.barcode_utils import generate_barcode_and_qr
        try:
            barcode_path, qr_path = generate_barcode_and_qr(part, force=True)
            if barcode_path:
                part.barcode_image = barcode_path
            if qr_path:
                part.qr_image = qr_path
            db.session.commit()
        except Exception as e:
            print(f"Error generando códigos: {e}")

        # ============================================
        # 5. SUBIR IMAGEN (si existe)
        # ============================================
        if form.image.data:
            image_path = save_uploaded_file(form.image.data, part.id)
            if image_path:
                part.image_path = image_path
                db.session.commit()

        flash(f'Refacción {part.code} creada correctamente en ubicación "{stock.warehouse} > {location_shelf}"',
              'success')
        return redirect(url_for('spare_parts.index'))

    return render_template('spare_parts/form.html',
                           form=form,
                           title='Nueva Refacción',
                           part=None,
                           existing_locations=existing_locations)


@spare_parts_bp.route('/edit/<int:id>', methods=['GET', 'POST'])
@login_required
@admin_required
def edit(id):
    from wtforms.validators import DataRequired, Length
    part = SparePart.query.get_or_404(id)
    form = SparePartForm(obj=part)
    form.code.validators = [DataRequired(), Length(max=50)]
    form.id.data = part.id
    code_error = None
    if request.method == 'POST':
        from app.core.record_codes import take
        code, code_error = take('spare_part', request.form, part)
        if code_error:
            flash(code_error, 'danger')
        else:
            form.code.data = code

    stock = InventoryStock.query.filter_by(spare_part_id=part.id).first()
    if not stock:
        stock = InventoryStock(spare_part_id=part.id, current_stock=0)
        db.session.add(stock)
        db.session.commit()

    if request.method == 'GET':
        # ✅ Convertir valores a float para mostrarlos en el formulario
        form.minimum_stock.data = safe_float(stock.minimum_stock)
        form.maximum_stock.data = safe_float(stock.maximum_stock)
        form.reorder_point.data = safe_float(stock.reorder_point)
        form.location_shelf.data = stock.location_shelf
        form.currency_code.data = part.currency_code or 'MXN'

    if request.method == 'POST' and not code_error:
        if form.validate_on_submit():
            # ✅ Conversión segura de valores numéricos
            unit_price = safe_float(form.unit_price.data)
            shipping_cost = safe_float(form.shipping_cost.data)
            estimated_life_hours = safe_float(form.estimated_life_hours.data)
            estimated_life_years = safe_float(form.estimated_life_years.data)
            minimum_stock = safe_float(form.minimum_stock.data)
            maximum_stock = safe_float(form.maximum_stock.data)
            reorder_point = safe_float(form.reorder_point.data)

            # ============================================
            # 1. PRIMERO: Actualizar datos de la refacción
            # ============================================
            part.code = form.code.data
            part.name = form.name.data
            part.description = form.description.data
            part.item_type = form.item_type.data
            part.brand = form.brand.data
            part.model = form.model.data
            part.serial_number = form.serial_number.data
            part.supplier = form.supplier.data
            part.supplier_part_number = form.supplier_part_number.data
            part.category = form.category.data
            part.technical_data = form.technical_data.data
            part.unit = form.unit.data
            part.criticality = form.criticality.data
            part.purchase_url = form.purchase_url.data
            part.unit_price = unit_price
            part.shipping_cost = shipping_cost
            part.currency_code = form.currency_code.data or 'MXN'
            part.estimated_life_hours = estimated_life_hours
            part.estimated_life_years = estimated_life_years
            _apply_master_fields(part)
            part.barcode = form.barcode.data
            db.session.commit()

            # ============================================
            # 2. SEGUNDO: Actualizar stock
            # ============================================
            stock.minimum_stock = minimum_stock
            stock.maximum_stock = maximum_stock
            stock.reorder_point = reorder_point
            stock.location_shelf = form.location_shelf.data
            db.session.commit()

            # ============================================
            # 3. TERCERO: Regenerar códigos QR y barras (con stock actualizado)
            # ============================================
            from app.blueprints.spare_parts.barcode_utils import generate_barcode_and_qr
            try:
                barcode_path, qr_path = generate_barcode_and_qr(part, force=True)
                if barcode_path:
                    part.barcode_image = barcode_path
                if qr_path:
                    part.qr_image = qr_path
                db.session.commit()
            except Exception as e:
                print(f"Error regenerando códigos: {e}")

            # ============================================
            # 4. CUARTO: Actualizar imagen (si se subió nueva)
            # ============================================
            if form.image.data:
                if part.image_path and os.path.exists(static_path(part.image_path)):
                    os.remove(static_path(part.image_path))
                image_path = save_uploaded_file(form.image.data, part.id)
                if image_path:
                    part.image_path = image_path
                    db.session.commit()

            flash(f'Refacción {part.code} actualizada', 'success')
            return redirect(url_for('spare_parts.view', id=part.id))
        else:
            for field, errors in form.errors.items():
                for error in errors:
                    flash(f'Error en el campo {field}: {error}', 'danger')

    return render_template('spare_parts/form.html', form=form, title='Editar Refacción', part=part)


@spare_parts_bp.route('/delete/<int:id>', methods=['POST'])
@login_required
@admin_required
def delete(id):
    part = SparePart.query.get_or_404(id)
    activity_count = ActivitySparePart.query.filter_by(spare_part_id=part.id).count()
    equipment_count = EquipmentSparePart.query.filter_by(spare_part_id=part.id).count()
    if activity_count > 0 or equipment_count > 0:
        flash(f'La refacción sigue ligada a {activity_count} actividad(es) y {equipment_count} equipo(s): las ligas se conservan '
              'como historial (aparecerá como inactiva). Si la reemplaza otra, márcalo en «Reemplazo».', 'warning')
    part.is_active = False
    db.session.commit()

    # Decrementar contador de licencia
    LicenseService.decrement_count('spare_parts')

    flash(f'Refacción {part.code} desactivada correctamente.', 'success')
    return redirect(url_for('spare_parts.index'))


# ------------------- Inventario y movimientos -------------------
@spare_parts_bp.route('/inventory')
@login_required
def inventory():
    """Inventario agrupado por refacción con stock total"""
    from collections import defaultdict
    from sqlalchemy import func

    # Obtener todos los stocks con sus refacciones
    stocks = InventoryStock.query.join(SparePart).filter(
        SparePart.is_active == True
    ).all()

    # Agrupar por spare_part_id
    grouped = defaultdict(lambda: {
        'total_stock': 0,
        'min_stock': 0,
        'reorder': 0,
        'locations': [],
        'first_stock': None
    })

    for stock in stocks:
        part_id = stock.spare_part_id
        grouped[part_id]['total_stock'] += float(stock.current_stock or 0)
        grouped[part_id]['locations'].append({
            'warehouse': stock.warehouse,
            'location_shelf': stock.location_shelf,
            'stock': float(stock.current_stock or 0)
        })

        # Guardar el primer stock como referencia para min/max/reorder
        if grouped[part_id]['first_stock'] is None:
            grouped[part_id]['first_stock'] = stock
            grouped[part_id]['min_stock'] = float(stock.minimum_stock or 0)
            grouped[part_id]['reorder'] = float(stock.reorder_point or 0)

    # Convertir a diccionario con objetos SparePart como claves
    grouped_stocks = {}
    for part_id, data in grouped.items():
        part = SparePart.query.get(part_id)
        if part:
            grouped_stocks[part] = data

    return render_template('spare_parts/inventory.html', grouped_stocks=grouped_stocks)


@spare_parts_bp.route('/movements/<int:part_id>')
@login_required
def movements(part_id):
    part = SparePart.query.get_or_404(part_id)
    movements = SparePartMovement.query.filter_by(spare_part_id=part_id).order_by(
        SparePartMovement.created_at.desc()).all()
    return render_template('spare_parts/movements.html', part=part, movements=movements)


# ============================================
# MOVIMIENTOS MANUALES (entradas/salidas) - Opcional, se mantiene por compatibilidad
# ============================================
@spare_parts_bp.route('/movement/add/<int:part_id>', methods=['GET', 'POST'])
@login_required
@admin_required
def add_movement(part_id):
    # ============================================
    # 🔥 NUEVO: Si part_id es 0, mostrar selector de refacción
    # ============================================
    if part_id == 0:
        if request.method == 'GET':
            return render_template('spare_parts/select_part_for_movement.html')
        # POST: recibir la refacción seleccionada
        selected_part_id = request.form.get('part_id')
        if selected_part_id:
            return redirect(url_for('spare_parts.add_movement', part_id=selected_part_id))
        flash('Debes seleccionar una refacción.', 'danger')
        return render_template('spare_parts/select_part_for_movement.html')

    # ============================================
    # Comportamiento normal (part_id > 0)
    # ============================================
    part = SparePart.query.get_or_404(part_id)
    if request.method == 'POST':
        movement_type = request.form.get('movement_type')
        # ✅ Conversión segura a int
        quantity = safe_float(request.form.get('quantity'))      # admite decimales (litros, metros…)
        warehouse = (request.form.get('warehouse') or 'General').strip() or 'General'
        reference_number = request.form.get('reference_number', '')
        description = request.form.get('description', '')

        if quantity <= 0:
            flash('La cantidad debe ser mayor a cero', 'danger')
            return redirect(request.url)

        success = register_movement(
            spare_part_id=part.id,
            quantity=quantity,
            movement_type=movement_type,
            warehouse=warehouse,
            reference=reference_number,
            description=description,
            performed_by_id=current_user.id
        )
        if success:
            flash(f'Movimiento registrado correctamente', 'success')
            return redirect(url_for('spare_parts.view', id=part.id))
        else:
            flash('Error: Stock insuficiente para la salida', 'danger')
            return redirect(request.url)
    stocks = InventoryStock.query.filter_by(spare_part_id=part.id).order_by(InventoryStock.warehouse).all()
    warehouses = sorted({w for (w,) in db.session.query(InventoryStock.warehouse).distinct() if w} | {'General'})
    return render_template('spare_parts/movement_form.html', part=part, stocks=stocks, warehouses=warehouses)


# ============================================
# ASIGNACIÓN DE REFACCIONES A ACTIVIDADES PREVENTIVAS
# ============================================
@spare_parts_bp.route('/assign-activity')
@login_required
@admin_required
def assign_activity():
    activities = PreventiveActivity.query.filter_by(is_active=True).all()
    spare_parts = SparePart.query.filter_by(is_active=True).all()
    # ✅ CORREGIDO: Equipment usa status='Operativo', no is_active
    q = Equipment.query
    if hasattr(Equipment, 'deleted_at'):
        q = q.filter(Equipment.deleted_at.is_(None))
    equipments = q.order_by(Equipment.name).all()     # todos: el filtro por grupo/especialidad los acota
    from app.services.specialties import label as _spec_label
    return render_template('spare_parts/assign_activity.html', specialty_label=_spec_label,
                           activities=activities,
                           spare_parts=spare_parts,
                           equipments=equipments)


@spare_parts_bp.route('/assign-activity', methods=['POST'])
@login_required
@admin_required
def assign_activity_post():
    """Asigna una refacción a una actividad preventiva Y automáticamente la relaciona con el equipo"""
    from app.models.preventive_activity import PreventiveActivity
    from app.models.frequency_group import FrequencyGroup
    from app.models.equipment import Equipment
    from app.blueprints.spare_parts.models import SparePart, EquipmentSparePart

    activity_id = request.form.get('activity_id')
    spare_part_id = request.form.get('spare_part_id')
    equipment_id = request.form.get('equipment_id')
    quantity_required = safe_int(request.form.get('quantity_required', 1))

    if not activity_id or not spare_part_id or not equipment_id:
        flash('Debe seleccionar una actividad, una refacción y un equipo', 'danger')
        return redirect(url_for('spare_parts.assign_activity'))

    if quantity_required <= 0:
        flash('La cantidad requerida debe ser mayor a cero', 'danger')
        return redirect(url_for('spare_parts.assign_activity'))

    # Obtener objetos
    activity = PreventiveActivity.query.get_or_404(activity_id)
    spare_part = SparePart.query.get_or_404(spare_part_id)
    equipment = Equipment.query.get_or_404(equipment_id)

    # ============================================
    # 1. CREAR ASIGNACIÓN EN activity_spare_parts
    # ============================================
    existing = ActivitySparePart.query.filter_by(
        preventive_activity_id=activity_id,
        spare_part_id=spare_part_id
    ).first()

    if existing:
        flash(f'La refacción {spare_part.code} ya está asignada a esta actividad', 'warning')
        return redirect(url_for('spare_parts.assign_activity'))

    assignment = ActivitySparePart(
        preventive_activity_id=activity_id,
        spare_part_id=spare_part_id,
        quantity_required=quantity_required
    )
    db.session.add(assignment)

    # ============================================
    # 2. CREAR RELACIÓN EN equipment_spare_parts (AUTOMÁTICO)
    # ============================================
    # Verificar si ya existe la relación equipo-refacción
    existing_equipment_relation = EquipmentSparePart.query.filter_by(
        equipment_id=equipment_id,
        spare_part_id=spare_part_id
    ).first()

    if not existing_equipment_relation:
        # Crear la relación automáticamente
        equip_rel = EquipmentSparePart(
            equipment_id=equipment_id,
            spare_part_id=spare_part_id,
            notes=f"Relación automática desde actividad: {activity.name}"
        )
        db.session.add(equip_rel)
        flash(f'✅ También se creó la relación entre {spare_part.code} y el equipo {equipment.code} automáticamente.',
              'success')
    else:
        flash(f'ℹ️ La refacción {spare_part.code} ya estaba relacionada con el equipo {equipment.code}.', 'info')

    db.session.commit()

    flash(f'Refacción {spare_part.code} asignada a "{activity.name}" con cantidad {quantity_required}', 'success')

    # Redirigir de vuelta al grupo si se proporcionó
    if request.referrer and 'group_activities' in request.referrer:
        return redirect(request.referrer)

    return redirect(url_for('spare_parts.assign_activity'))


@spare_parts_bp.route('/assign-activity/delete/<int:assignment_id>')
@login_required
@admin_required
def delete_activity_assignment(assignment_id):
    """Elimina una asignación de refacción a actividad"""
    from app.models.equipment import Equipment
    from app.models.preventive_activity import PreventiveActivity
    from app.blueprints.spare_parts.models import EquipmentSparePart

    assignment = ActivitySparePart.query.get_or_404(assignment_id)
    activity_id = assignment.preventive_activity_id
    spare_part_id = assignment.spare_part_id

    # Obtener la actividad y el grupo
    activity = PreventiveActivity.query.get(activity_id)
    equipment = None
    group = None

    if activity and activity.group_id:
        from app.models.frequency_group import FrequencyGroup
        group = FrequencyGroup.query.get(activity.group_id)
        if group:
            # 🔥 CORREGIDO: group.equipments es una lista, usar indexación o len()
            if group.equipments and len(group.equipments) > 0:
                equipment = group.equipments[0]  # Tomar el primer equipo

    # Eliminar la asignación
    db.session.delete(assignment)
    db.session.commit()

    # Si hay equipo, verificar si eliminar la relación
    if equipment:
        # Buscar otras asignaciones de esta refacción en actividades del mismo equipo
        other_assignments = ActivitySparePart.query.join(
            PreventiveActivity
        ).filter(
            ActivitySparePart.spare_part_id == spare_part_id,
            PreventiveActivity.group_id == group.id if group else None,
            ActivitySparePart.id != assignment_id
        ).count()

        if other_assignments == 0:
            # Si no hay otras asignaciones, eliminar la relación equipo-refacción
            EquipmentSparePart.query.filter_by(
                equipment_id=equipment.id,
                spare_part_id=spare_part_id
            ).delete()
            db.session.commit()
            flash(f'✅ También se eliminó la relación entre la refacción y el equipo {equipment.code}.', 'info')

    flash('Eliminada asignación de refacción a actividad', 'success')
    return redirect(url_for('spare_parts.assign_activity'))


@spare_parts_bp.route('/api/activity-spare-parts/<int:activity_id>')
@login_required
def api_activity_spare_parts(activity_id):
    activity = PreventiveActivity.query.get_or_404(activity_id)
    assignments = activity.spare_parts_links.all()
    data = []
    for assignment in assignments:
        data.append({
            'id': assignment.id,
            'spare_part_id': assignment.spare_part_id,
            'code': assignment.spare_part.code if assignment.spare_part else '',
            'name': assignment.spare_part.name if assignment.spare_part else '',
            'quantity_required': safe_float(assignment.quantity_required),
            'unit': assignment.spare_part.unit if assignment.spare_part else 'pieza'
        })
    return jsonify(data)


@spare_parts_bp.route('/api/equipment-spare-parts/<int:equipment_id>')
@login_required
def api_equipment_spare_parts(equipment_id):
    assignments = EquipmentSparePart.query.filter_by(equipment_id=equipment_id).all()
    data = []
    for assignment in assignments:
        if assignment.spare_part and assignment.spare_part.is_active:
            stock = assignment.spare_part.stocks[0] if assignment.spare_part.stocks else None
            current_stock = safe_float(stock.current_stock) if stock else 0
            data.append({
                'id': assignment.id,
                'spare_part_id': assignment.spare_part_id,
                'code': assignment.spare_part.code,
                'name': assignment.spare_part.name,
                'quantity_required': safe_float(assignment.quantity_required),
                'unit': assignment.spare_part.unit,
                'current_stock': current_stock
            })
    return jsonify(data)


# ============================================
# SUGERIR Y VALIDAR CÓDIGO
# ============================================
@spare_parts_bp.route('/suggest-code', methods=['GET'])
@login_required
def suggest_code():     # se conserva por compatibilidad; el formulario usa /codigos/spare_part/siguiente
    from app.core.record_codes import next_code
    item_type = request.args.get('item_type', 'spare').strip().lower()
    code = next_code('spare_part', item_type=item_type)
    return jsonify({'code': code, 'prefix': 'REF' if item_type == 'spare' else 'CON'})


@spare_parts_bp.route('/validate-code', methods=['GET'])
@login_required
def validate_code():
    code = request.args.get('code', '').strip()
    part_id = request.args.get('id')
    if not code:
        return jsonify({'valid': False, 'message': 'Código vacío'})
    query = SparePart.query.filter(SparePart.code == code)
    if part_id:
        query = query.filter(SparePart.id != int(part_id))
    exists = query.first()
    if exists:
        return jsonify({'valid': False, 'message': 'Código ya existe'})
    else:
        return jsonify({'valid': True, 'message': 'Código disponible'})


# ============================================
# DOCUMENTOS ADJUNTOS
# ============================================
def allowed_file(filename):
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS


@spare_parts_bp.route('/<int:id>/upload-doc', methods=['POST'])
@login_required
def upload_document(id):
    part = SparePart.query.get_or_404(id)
    if 'file' not in request.files:
        flash('No se seleccionó ningún archivo', 'danger')
        return redirect(url_for('spare_parts.view', id=part.id))
    file = request.files['file']
    if file.filename == '':
        flash('No se seleccionó ningún archivo', 'danger')
        return redirect(url_for('spare_parts.view', id=part.id))
    if not allowed_file(file.filename):
        flash('Tipo de archivo no permitido. Formatos aceptados: PDF, Word, Excel, imágenes, ZIP, 3DS, STL, STEP',
              'danger')
        return redirect(url_for('spare_parts.view', id=part.id))
    original_name = secure_filename(file.filename)
    timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
    stored_name = f"{part.id}_{timestamp}_{original_name}"
    upload_folder = upload_dir( 'spare_part_docs')
    os.makedirs(upload_folder, exist_ok=True)
    filepath = os.path.join(upload_folder, stored_name)
    file.save(filepath)
    doc = SparePartDocument(
        spare_part_id=part.id,
        filename=original_name,
        stored_filename=stored_name,
        file_path=f'uploads/spare_part_docs/{stored_name}',
        file_size=os.path.getsize(filepath),
        mime_type=file.mimetype,
        description=request.form.get('description', ''),
        uploaded_by_id=current_user.id
    )
    db.session.add(doc)
    db.session.commit()
    flash(f'Archivo "{original_name}" subido correctamente', 'success')
    return redirect(url_for('spare_parts.view', id=part.id))


@spare_parts_bp.route('/doc/<int:doc_id>')
@login_required
def download_document(doc_id):
    doc = SparePartDocument.query.get_or_404(doc_id)
    full_path = static_path(doc.file_path)
    directory = os.path.dirname(full_path)
    filename = os.path.basename(full_path)
    if not os.path.exists(full_path):
        flash(f'El archivo «{doc.filename}» ya no está en la carpeta de datos. Súbelo de nuevo.', 'warning')
        return redirect(url_for('spare_parts.view', id=doc.spare_part_id))
    inline = request.args.get('ver') == '1' and (doc.mime_type or '').startswith(('image/', 'application/pdf'))
    return send_from_directory(directory, filename, as_attachment=not inline, download_name=doc.filename)


@spare_parts_bp.route('/doc/delete/<int:doc_id>', methods=['POST'])
@login_required
@admin_required
def delete_document(doc_id):
    doc = SparePartDocument.query.get_or_404(doc_id)
    part_id = doc.spare_part_id
    full_path = static_path(doc.file_path)
    if os.path.exists(full_path):
        os.remove(full_path)
    db.session.delete(doc)
    db.session.commit()
    flash('Documento eliminado', 'success')
    return redirect(url_for('spare_parts.view', id=part_id))


# ============================================
# API PARA REFACCIONES Y STOCK
# ============================================
@spare_parts_bp.route('/api/spare-parts')
@login_required
def api_spare_parts():
    parts = SparePart.query.filter_by(is_active=True).all()
    data = []
    for part in parts:
        stock = InventoryStock.query.filter_by(spare_part_id=part.id).first()
        current_stock = safe_float(stock.current_stock) if stock else 0
        data.append({
            'id': part.id,
            'code': part.code,
            'name': part.name,
            'current_stock': current_stock,
            'unit': part.unit
        })
    return jsonify(data)


@spare_parts_bp.route('/api/stock-locations/<int:spare_part_id>')
@login_required
def api_stock_locations(spare_part_id):
    stocks = InventoryStock.query.filter_by(spare_part_id=spare_part_id).all()
    data = [{
        'id': s.id,
        'warehouse': s.warehouse,
        'location_shelf': s.location_shelf,
        'current_stock': safe_float(s.current_stock)
    } for s in stocks if safe_float(s.current_stock) > 0]
    return jsonify(data)


# ============================================
# TRANSFERENCIA DE STOCK ENTRE UBICACIONES (GET)
# ============================================
@spare_parts_bp.route('/transfer', methods=['GET'])
@login_required
@admin_required
def transfer():
    preselected_id = request.args.get('spare_part_id', type=int)
    spare_parts = SparePart.query.filter_by(is_active=True).order_by(SparePart.code).all()
    warehouses = db.session.query(InventoryStock.warehouse).distinct().all()
    warehouses = [w[0] for w in warehouses if w[0]]
    return render_template('spare_parts/transfer.html',
                           spare_parts=spare_parts,
                           warehouses=warehouses,
                           preselected_id=preselected_id)


@spare_parts_bp.route('/transfer', methods=['POST'])
@login_required
@admin_required
def transfer_post():
    spare_part_id = request.form.get('spare_part_id', type=int)
    from_warehouse = request.form.get('from_warehouse')
    to_warehouse = request.form.get('to_warehouse')
    quantity = safe_int(request.form.get('quantity'))
    comment = request.form.get('comment', '').strip()

    # Leer ubicación destino
    location_option = request.form.get('location_option', 'existing')
    destination_location = None

    if location_option == 'existing':
        destination_location = request.form.get('destination_location_select', '').strip()
    else:
        destination_location = request.form.get('destination_location_new', '').strip()

    # Si no se especificó ubicación, usar la del origen
    if not destination_location:
        from_stock = InventoryStock.query.filter_by(spare_part_id=spare_part_id, warehouse=from_warehouse).first()
        destination_location = from_stock.location_shelf if from_stock else 'Consumibles MTTO'

    # Manejar nuevo almacén
    if to_warehouse == '__NEW__':
        to_warehouse = request.form.get('new_warehouse', '').strip()
        if not to_warehouse:
            flash('Debe especificar el nombre del nuevo almacén', 'danger')
            return redirect(url_for('spare_parts.transfer'))

    # Validaciones
    if not spare_part_id or not from_warehouse or not to_warehouse or not quantity:
        flash('Todos los campos son obligatorios', 'danger')
        return redirect(url_for('spare_parts.transfer'))

    if from_warehouse == to_warehouse:
        flash('El origen y destino no pueden ser iguales', 'danger')
        return redirect(url_for('spare_parts.transfer'))

    if quantity <= 0:
        flash('La cantidad debe ser mayor a cero', 'danger')
        return redirect(url_for('spare_parts.transfer'))

    from_stock = InventoryStock.query.filter_by(spare_part_id=spare_part_id, warehouse=from_warehouse).first()
    if not from_stock or safe_float(from_stock.current_stock) < quantity:
        flash(f'Stock insuficiente en {from_warehouse}', 'danger')
        return redirect(url_for('spare_parts.transfer'))

    # 🔥 LOG DE DEPURACIÓN
    print(f"🔍 TRANSFER: from={from_warehouse}, to={to_warehouse}, loc={destination_location}")

    # Ejecutar transferencia
    success, msg = transfer_stock(
        spare_part_id=spare_part_id,
        from_warehouse=from_warehouse,
        to_warehouse=to_warehouse,
        quantity=quantity,
        performed_by_id=current_user.id,
        comment=comment,
        destination_location=destination_location
    )

    if success:
        flash(msg, 'success')
        return redirect(url_for('spare_parts.inventory'))
    else:
        flash(msg, 'danger')
        return redirect(url_for('spare_parts.transfer'))


# ============================================
# API DE BÚSQUEDA Y STOCK DETALLADO
# ============================================
@spare_parts_bp.route('/api/spare-parts-search')
@login_required
def api_spare_parts_search():
    q = request.args.get('q', '').strip()
    query = SparePart.query.filter(SparePart.is_active == True)  # noqa: E712
    if q:                                    # sin texto: las primeras refacciones (la lista se ve sin escribir nada)
        query = query.filter(db.or_(SparePart.code.ilike(f'%{q}%'), SparePart.name.ilike(f'%{q}%')))
    parts = query.order_by(SparePart.code).limit(30 if q else 50).all()
    stock = {}
    if parts:
        for pid, wh, qty in db.session.query(InventoryStock.spare_part_id, InventoryStock.warehouse, InventoryStock.current_stock)                 .filter(InventoryStock.spare_part_id.in_([p.id for p in parts])):
            stock.setdefault(pid, []).append((wh or 'General', float(qty or 0)))
    data = [{'id': p.id, 'code': p.code, 'name': p.name, 'unit': p.unit or 'pza',
             'current_stock': round(sum(v for _, v in stock.get(p.id, [])), 2),
             'by_warehouse': [{'warehouse': w, 'stock': v} for w, v in stock.get(p.id, [])]} for p in parts]
    return jsonify(data)



# ============================================
# LISTADO DE MOVIMIENTOS CON PAGINACIÓN Y FILTROS
# ============================================
@spare_parts_bp.route('/movements-list')
@login_required
def movements_list():
    page = request.args.get('page', 1, type=int)
    per_page = 20
    spare_part_search = request.args.get('spare_part', '')
    movement_type = request.args.get('type', '')
    warehouse = request.args.get('warehouse', '')
    from_date = request.args.get('from_date', '')
    to_date = request.args.get('to_date', '')

    query = SparePartMovement.query
    if spare_part_search:
        query = query.join(SparePart).filter(
            db.or_(
                SparePart.code.ilike(f'%{spare_part_search}%'),
                SparePart.name.ilike(f'%{spare_part_search}%')
            )
        )
    if movement_type:
        query = query.filter_by(movement_type=movement_type)
    if warehouse:
        query = query.filter_by(warehouse=warehouse)
    if from_date:
        query = query.filter(SparePartMovement.created_at >= datetime.strptime(from_date, '%Y-%m-%d'))
    if to_date:
        query = query.filter(SparePartMovement.created_at <= datetime.strptime(to_date, '%Y-%m-%d') + timedelta(days=1))

    pagination = query.order_by(SparePartMovement.created_at.desc()).paginate(page=page, per_page=per_page,
                                                                              error_out=False)
    movements = pagination.items

    warehouses = db.session.query(SparePartMovement.warehouse).distinct().all()
    warehouses = [w[0] for w in warehouses if w[0]]

    reversed_ids = {r for (r,) in db.session.query(SparePartMovement.reversal_of_id).filter(SparePartMovement.reversal_of_id.isnot(None))}
    return render_template('spare_parts/movements_list.html', reversed_ids=reversed_ids,
                           movements=movements,
                           pagination=pagination,
                           spare_part_search=spare_part_search,
                           movement_type=movement_type,
                           warehouse=warehouse,
                           from_date=from_date,
                           to_date=to_date,
                           warehouses=warehouses)


# ============================================
# INVENTARIO POR STOCK (PAGINADO Y CON FILTROS)
# ============================================
@spare_parts_bp.route('/stock-inventory')
@login_required
def stock_inventory():
    page = request.args.get('page', 1, type=int)
    per_page = 20
    search = request.args.get('search', '')
    warehouse = request.args.get('warehouse', '')
    status_filter = request.args.get('status', '')

    query = InventoryStock.query.join(SparePart).filter(SparePart.is_active == True)
    if search:
        query = query.filter(
            db.or_(
                SparePart.code.ilike(f'%{search}%'),
                SparePart.name.ilike(f'%{search}%')
            )
        )
    if warehouse:
        query = query.filter(InventoryStock.warehouse == warehouse)
    if status_filter == 'low':
        query = query.filter(InventoryStock.current_stock <= InventoryStock.minimum_stock)
    elif status_filter == 'reorder':
        query = query.filter(
            InventoryStock.current_stock <= InventoryStock.reorder_point,
            InventoryStock.current_stock > InventoryStock.minimum_stock)
    elif status_filter == 'normal':
        query = query.filter(InventoryStock.current_stock > InventoryStock.reorder_point)

    pagination = query.order_by(SparePart.code).paginate(page=page, per_page=per_page, error_out=False)
    stocks = pagination.items

    warehouses = db.session.query(InventoryStock.warehouse).distinct().all()
    warehouses = [w[0] for w in warehouses if w[0]]

    return render_template('spare_parts/stock_inventory.html',
                           stocks=stocks,
                           pagination=pagination,
                           search=search,
                           warehouse=warehouse,
                           status_filter=status_filter,
                           warehouses=warehouses)


# ============================================
# AYUDA Y DOCUMENTACIÓN DEL MÓDULO DE INVENTARIO
# ============================================
@spare_parts_bp.route('/help')
@login_required
def help():
    """Página de documentación con conceptos de almacén, ubicación y procesos"""
    return render_template('spare_parts/help.html')


# ============================================================
# ENDPOINTS PARA ASIGNACIÓN REFACCIÓN ↔ EQUIPOS (DESDE LA REFACCIÓN)
# ============================================================

@spare_parts_bp.route('/<int:id>/equipment/assign', methods=['POST'])
@login_required
def assign_equipment(id):
    """
    Asigna una lista de equipos a una refacción (reemplaza las existentes).
    Usa el modelo EquipmentSparePart que ya existe.
    """
    part = SparePart.query.get_or_404(id)
    data = request.get_json()
    equipment_ids = data.get('equipment_ids', [])

    # Limpiar relaciones anteriores de esta refacción
    EquipmentSparePart.query.filter_by(spare_part_id=id).delete()

    # Crear nuevas relaciones
    for eq_id in equipment_ids:
        if Equipment.query.get(eq_id):
            db.session.add(EquipmentSparePart(equipment_id=eq_id, spare_part_id=id))

    db.session.commit()
    return jsonify({'success': True, 'message': 'Equipos actualizados'}), 200


@spare_parts_bp.route('/<int:id>/equipment', methods=['GET'])
@login_required
def get_equipment_for_part(id):
    """
    Devuelve los IDs de los equipos asignados a esta refacción.
    """
    part = SparePart.query.get_or_404(id)
    assigned_ids = [rel.equipment_id for rel in part.equipment_links]
    return jsonify({'assigned_ids': assigned_ids}), 200


# ============================================================
# NUEVO ENDPOINT: OBTENER EQUIPOS POR SISTEMA
# ============================================================
@spare_parts_bp.route('/equipment-by-system/<int:system_id>', methods=['GET'])
@login_required
def get_equipment_by_system_api(system_id):
    """
    Devuelve los IDs de equipos activos que pertenecen a un sistema específico.
    """
    from app.models.system import System

    system = System.query.get(system_id)
    if not system:
        return jsonify({'equipment_ids': []}), 200

    equipments = Equipment.query.filter_by(
        system_id=system_id,
        status='Operativo'
    ).all()

    return jsonify({'equipment_ids': [eq.id for eq in equipments]}), 200


# ============================================================
# 🔥 PASO 8: RUTAS DE CONVERSIÓN (EMERGENCIA)
# ============================================================

@spare_parts_bp.route('/<int:id>/convert-to-emergency', methods=['POST'])
@login_required
@admin_required
def convert_to_emergency(id):
    """Convertir una refacción normal a emergencia."""
    part = SparePart.query.get_or_404(id)
    if part.is_emergency:
        flash('Ya es una refacción de emergencia.', 'warning')
        return redirect(url_for('spare_parts.view', id=id))

    _apply_emergency(part, True, request.form.get('emergency_condition'), request.form.get('emergency_notes'))
    db.session.commit()
    flash(f'Refacción {part.code} marcada como de emergencia ({part.emergency_label}). Ya no afectará los indicadores de stock; '
          'cada uso pedirá confirmar su condición y dejará pendiente el reemplazo definitivo.', 'success')
    return redirect(url_for('spare_parts.view', id=id))


@spare_parts_bp.route('/<int:id>/unconvert-from-emergency', methods=['POST'])
@login_required
@admin_required
def unconvert_from_emergency(id):
    """Quitar la marca de emergencia (volver a normal)."""
    part = SparePart.query.get_or_404(id)
    if not part.is_emergency:
        flash('No es una refacción de emergencia.', 'warning')
        return redirect(url_for('spare_parts.view', id=id))

    part.is_emergency = False
    db.session.commit()
    flash(f'Refacción {part.code} ya no es de emergencia. Volverá a considerarse en alertas de stock.', 'success')
    return redirect(url_for('spare_parts.view', id=id))


# ============================================================
# 🔥 NUEVA RUTA: MAPA DE UBICACIONES
# ============================================================

@spare_parts_bp.route('/location-map')
@login_required
def location_map():
    """
    Vista jerárquica de todas las ubicaciones y su stock.
    Muestra un árbol: Almacén → Estante → Refacciones con stock.
    """
    from collections import defaultdict

    # Obtener todos los stocks con sus refacciones activas
    stocks = InventoryStock.query.join(SparePart).filter(
        SparePart.is_active == True
    ).all()

    # Construir árbol: warehouse → location_shelf → lista de refacciones
    tree = defaultdict(lambda: defaultdict(list))
    total_stock = 0

    for stock in stocks:
        warehouse = stock.warehouse or 'Sin almacén'
        shelf = stock.location_shelf or 'Sin estante'
        part = stock.spare_part

        # Solo incluir si hay stock > 0 para limpiar la vista
        if stock.current_stock and stock.current_stock > 0:
            tree[warehouse][shelf].append({
                'id': part.id,
                'code': part.code,
                'name': part.name,
                'stock': float(stock.current_stock),
                'unit': part.unit or 'pieza',
                'is_emergency': part.is_emergency
            })
            total_stock += float(stock.current_stock)

    # Convertir a diccionario normal para el template
    tree_dict = {}
    for wh, shelves in tree.items():
        tree_dict[wh] = {
            'total_stock': sum(sum(item['stock'] for item in items) for items in shelves.values()),
            'locations': dict(shelves)
        }

    # Contar total de ubicaciones (warehouses + shelves con stock)
    total_locations = sum(len(data['locations']) for data in tree_dict.values())

    return render_template('spare_parts/location_map.html',
                           tree=tree_dict,
                           total_locations=total_locations,
                           total_stock=total_stock)

# ============================================================
# ADMINISTRACIÓN DE UBICACIONES (sin cambiar modelo de datos)
# ============================================================

@spare_parts_bp.route('/locations-admin')
@login_required
@admin_required
def locations_admin():
    """Panel para gestionar ubicaciones (renombrar, eliminar, fusionar)"""
    from collections import defaultdict
    import json

    stocks = InventoryStock.query.join(SparePart).filter(SparePart.is_active == True).all()

    locations = defaultdict(lambda: {'total_stock': 0, 'count': 0})
    for s in stocks:
        warehouse = s.warehouse or 'Sin almacén'
        shelf = s.location_shelf or 'Sin ubicación'
        key = f"{warehouse}|{shelf}"
        locations[key]['total_stock'] += float(s.current_stock or 0)
        locations[key]['count'] += 1

    active = {k: v for k, v in locations.items() if v['total_stock'] > 0}
    empty = {k: v for k, v in locations.items() if v['total_stock'] == 0}

    # Datos para autocompletado
    warehouses = []
    warehouse_counts = {}
    for key, data in locations.items():
        wh, shelf = key.split('|')
        warehouse_counts[wh] = warehouse_counts.get(wh, 0) + data['count']

    autocomplete = {
        'warehouses': [{'name': wh, 'count': c} for wh, c in warehouse_counts.items()],
        'locations': [{'warehouse': wh, 'shelf': shelf, 'count': data['count']}
                      for key, data in locations.items()
                      for wh, shelf in [key.split('|')]]
    }

    return render_template('spare_parts/locations_admin.html',
                           all_locations=locations,
                           active_locations=active,
                           empty_locations=empty,
                           total_locations=len(locations),
                           active_count=len(active),
                           empty_count=len(empty),
                           total_stock=sum(v['total_stock'] for v in locations.values()),
                           autocomplete=autocomplete,
                           autocomplete_json=json.dumps(autocomplete))


@spare_parts_bp.route('/locations-admin/rename', methods=['POST'])
@login_required
@admin_required
def rename_location():
    """Renombrar una ubicación (warehouse + location_shelf)"""
    old_warehouse = request.form.get('old_warehouse', '').strip()
    old_shelf = request.form.get('old_shelf', '').strip()
    new_warehouse = request.form.get('new_warehouse', '').strip()
    new_shelf = request.form.get('new_shelf', '').strip()

    if not all([old_warehouse, old_shelf, new_warehouse, new_shelf]):
        flash('Todos los campos son obligatorios.', 'danger')
        return redirect(url_for('spare_parts.locations_admin'))

    # Verificar que exista la ubicación antigua
    stocks = InventoryStock.query.filter_by(warehouse=old_warehouse, location_shelf=old_shelf).all()
    if not stocks:
        flash('No se encontró la ubicación especificada.', 'danger')
        return redirect(url_for('spare_parts.locations_admin'))

    # Verificar que no exista ya la nueva combinación (para evitar duplicados)
    existing = InventoryStock.query.filter_by(warehouse=new_warehouse, location_shelf=new_shelf).first()
    if existing and (new_warehouse != old_warehouse or new_shelf != old_shelf):
        flash(f'Ya existe una ubicación "{new_warehouse} > {new_shelf}". No se puede renombrar a un nombre existente.', 'danger')
        return redirect(url_for('spare_parts.locations_admin'))

    # Actualizar todos los registros
    for stock in stocks:
        stock.warehouse = new_warehouse
        stock.location_shelf = new_shelf

    db.session.commit()
    flash(f'Ubicación "{old_warehouse} > {old_shelf}" renombrada a "{new_warehouse} > {new_shelf}".', 'success')
    return redirect(url_for('spare_parts.locations_admin'))


@spare_parts_bp.route('/locations-admin/delete', methods=['POST'])
@login_required
@admin_required
def delete_location():
    """Eliminar una ubicación vacía (solo si no tiene stock)"""
    warehouse = request.form.get('warehouse', '').strip()
    shelf = request.form.get('shelf', '').strip()

    if not warehouse or not shelf:
        flash('Datos incompletos.', 'danger')
        return redirect(url_for('spare_parts.locations_admin'))

    # Verificar si tiene stock
    total_stock = db.session.query(db.func.sum(InventoryStock.current_stock)).filter_by(
        warehouse=warehouse,
        location_shelf=shelf
    ).scalar() or 0

    if total_stock > 0:
        flash(f'No se puede eliminar "{warehouse} > {shelf}" porque tiene {total_stock} unidades en stock.', 'danger')
        return redirect(url_for('spare_parts.locations_admin'))

    # Eliminar registros con stock 0
    InventoryStock.query.filter_by(
        warehouse=warehouse,
        location_shelf=shelf,
        current_stock=0
    ).delete()
    db.session.commit()

    flash(f'Ubicación "{warehouse} > {shelf}" eliminada correctamente.', 'success')
    return redirect(url_for('spare_parts.locations_admin'))


def _merge_plan(src_wh, src_shelf, dst_wh, dst_shelf):
    """Qué pasará con cada refacción al unir la ubicación origen en la destino.

    Cada refacción del origen: si ya tiene renglón en el destino se suman las existencias (y se conserva el mayor
    mínimo/máximo/punto de pedido); si no, su renglón se cambia de ubicación. Las cantidades se calculan en Decimal
    para no perder fracciones."""
    from decimal import Decimal
    rows = InventoryStock.query.filter_by(warehouse=src_wh, location_shelf=src_shelf).all()
    plan = []
    for st in rows:
        part = SparePart.query.get(st.spare_part_id)
        # Una refacción tiene un solo renglón por almacén: si ya está en el almacén destino (en otro renglón) se suma ahí
        target = InventoryStock.query.filter(InventoryStock.spare_part_id == st.spare_part_id, InventoryStock.warehouse == dst_wh,
                                             InventoryStock.id != st.id).first()
        qty = Decimal(str(st.current_stock or 0))
        before = Decimal(str(target.current_stock or 0)) if target else Decimal('0')
        plan.append({'stock': st, 'target': target, 'part': part, 'qty': qty, 'before': before, 'after': before + qty})
    return plan


def _merge_check(src_wh, src_shelf, dst_wh, dst_shelf):
    if not all([src_wh, src_shelf, dst_wh, dst_shelf]):
        return 'Elige el almacén, la ubicación origen y la destino.'
    if src_wh == dst_wh and src_shelf.strip().lower() == dst_shelf.strip().lower():
        return 'El origen y el destino son la misma ubicación.'
    return None


@spare_parts_bp.route('/locations-admin/merge', methods=['POST'])
@login_required
@admin_required
def merge_locations():
    """Une la ubicación origen en la destino: el origen queda vacío y las existencias totales no cambian."""
    from decimal import Decimal
    from app.core.access import audit
    src_wh = request.form.get('source_warehouse', '').strip()
    src_shelf = request.form.get('source_shelf', '').strip()
    dst_wh = request.form.get('target_warehouse', '').strip() or src_wh
    dst_shelf = request.form.get('target_shelf', '').strip()
    error = _merge_check(src_wh, src_shelf, dst_wh, dst_shelf)
    if error:
        flash(error, 'danger')
        return redirect(url_for('spare_parts.locations_admin'))
    plan = _merge_plan(src_wh, src_shelf, dst_wh, dst_shelf)
    if not plan:
        flash('La ubicación origen no tiene refacciones.', 'warning')
        return redirect(url_for('spare_parts.locations_admin'))

    def total(wh):
        return sum((Decimal(str(x.current_stock or 0)) for x in InventoryStock.query.filter_by(warehouse=wh)), Decimal('0'))
    whs = {src_wh, dst_wh}
    before = {wh: total(wh) for wh in whs}
    moved = combined = 0
    for item in plan:
        st, target = item['stock'], item['target']
        if target is not None and target.id != st.id:
            target.current_stock = item['after']
            for f in ('minimum_stock', 'maximum_stock', 'reorder_point'):
                if hasattr(target, f):
                    setattr(target, f, max(Decimal(str(getattr(target, f) or 0)), Decimal(str(getattr(st, f) or 0))))
            if not target.location_shelf:
                target.location_shelf = dst_shelf
            db.session.delete(st)
            combined += 1
        else:
            st.warehouse, st.location_shelf = dst_wh, dst_shelf
            moved += 1
    db.session.flush()
    # Verificación: las existencias del conjunto de almacenes no cambian y el origen queda vacío
    after = {wh: total(wh) for wh in whs}
    left = InventoryStock.query.filter_by(warehouse=src_wh, location_shelf=src_shelf).count()
    if sum(before.values()) != sum(after.values()) or left:
        db.session.rollback()
        flash('La unión no cuadró (las existencias cambiarían o el origen no quedó vacío). No se hizo ningún cambio.', 'danger')
        return redirect(url_for('spare_parts.locations_admin'))
    db.session.commit()
    units = sum(i['qty'] for i in plan)
    audit('spare_parts', 'Ubicaciones unidas', f'{src_wh} > {src_shelf} → {dst_wh} > {dst_shelf}: {moved} cambiadas de lugar, '
                                                f'{combined} sumadas a un renglón existente, {units:g} unidades')
    flash(f'Ubicaciones unidas: «{src_wh} > {src_shelf}» → «{dst_wh} > {dst_shelf}». {moved} refacción(es) cambiaron de lugar y '
          f'{combined} se sumaron a las que ya estaban en el destino ({units:g} unidades). Las existencias totales no cambiaron; '
          'el origen quedó vacío.', 'success')
    return redirect(url_for('spare_parts.locations_admin'))


@spare_parts_bp.route('/api/locations-data')
@login_required
@admin_required
def api_locations_data():
    """Devuelve datos de todas las ubicaciones para la previsualización"""
    from collections import defaultdict

    locations = defaultdict(lambda: {'total_stock': 0, 'count': 0})
    stocks = InventoryStock.query.join(SparePart).filter(SparePart.is_active == True).all()

    for s in stocks:
        warehouse = s.warehouse or 'Sin almacén'
        shelf = s.location_shelf or 'Sin ubicación'
        key = f"{warehouse}|{shelf}"
        locations[key]['total_stock'] += float(s.current_stock or 0)
        locations[key]['count'] += 1

    return jsonify(locations)

@spare_parts_bp.route('/api/locations-autocomplete')
@login_required
@admin_required
def api_locations_autocomplete():
    """Devuelve lista de almacenes y ubicaciones para autocompletar"""
    from sqlalchemy import func

    # Obtener almacenes únicos
    warehouses = db.session.query(
        InventoryStock.warehouse,
        func.count(InventoryStock.id).label('count')
    ).filter(
        InventoryStock.warehouse.isnot(None),
        InventoryStock.warehouse != ''
    ).group_by(InventoryStock.warehouse).all()

    # Obtener ubicaciones únicas por almacén
    locations = db.session.query(
        InventoryStock.warehouse,
        InventoryStock.location_shelf,
        func.count(InventoryStock.id).label('count')
    ).filter(
        InventoryStock.location_shelf.isnot(None),
        InventoryStock.location_shelf != ''
    ).group_by(InventoryStock.warehouse, InventoryStock.location_shelf).all()

    # Estructurar para el frontend
    result = {
        'warehouses': [{'name': w[0], 'count': w[1]} for w in warehouses],
        'locations': [{'warehouse': l[0], 'shelf': l[1], 'count': l[2]} for l in locations]
    }

    return jsonify(result)



# En app/blueprints/spare_parts/routes.py (o donde tengas las rutas)

@spare_parts_bp.route('/api/inventory-stats')
@login_required
def api_inventory_stats():
    """Devuelve estadísticas en vivo del inventario"""
    from sqlalchemy import func
    from datetime import datetime, timedelta

    total_parts = SparePart.query.filter_by(is_active=True).count()
    total_stock = db.session.query(func.sum(InventoryStock.current_stock)).scalar() or 0
    active_alerts = StockAlert.query.filter_by(resolved_at=None).count()
    today = datetime.utcnow().date()
    start_today = datetime.combine(today, datetime.min.time())
    movements_today = SparePartMovement.query.filter(
        SparePartMovement.created_at >= start_today,
        SparePartMovement.created_at < start_today + timedelta(days=1)
    ).count()
    critical_stock = InventoryStock.query.filter(
        InventoryStock.current_stock <= InventoryStock.minimum_stock
    ).count()
    # COUNT(DISTINCT a, b) sólo existe en MySQL: contar sobre una subconsulta DISTINCT es portable
    total_locations = db.session.query(func.count()).select_from(
        db.session.query(InventoryStock.warehouse, InventoryStock.location_shelf).distinct().subquery()
    ).scalar() or 0

    return jsonify({
        'total_parts': total_parts,
        'total_stock': total_stock,
        'active_alerts': active_alerts,
        'movements_today': movements_today,
        'critical_stock': critical_stock,
        'total_locations': total_locations
    })

@spare_parts_bp.route('/api/last-movements')
@login_required
def api_last_movements():
    """Devuelve los últimos 5 movimientos"""
    movements = SparePartMovement.query.order_by(
        SparePartMovement.created_at.desc()
    ).limit(5).all()
    from app.utils import format_datetime

    result = []
    for m in movements:
        part = SparePart.query.get(m.spare_part_id)
        result.append({
            'date': format_datetime(m.created_at),
            'part_code': part.code if part else 'N/A',
            'movement_type': m.movement_type,
            'quantity': m.quantity,
            'warehouse': m.warehouse
        })
    return jsonify(result)


# ============================================================
# 🔥 ENDPOINTS PARA UBICACIONES (transfer.html)
# ============================================================

@spare_parts_bp.route('/api/all-locations')
@login_required
def api_all_locations():
    """Devuelve todas las combinaciones únicas de warehouse + location_shelf"""
    from app.blueprints.spare_parts.models import InventoryStock

    locations = db.session.query(
        InventoryStock.warehouse,
        InventoryStock.location_shelf
    ).filter(
        InventoryStock.location_shelf.isnot(None),
        InventoryStock.location_shelf != ''
    ).distinct().all()

    result = []
    for wh, shelf in locations:
        if wh and shelf:
            result.append({
                'warehouse': wh,
                'location_shelf': shelf
            })
    return jsonify(result)


@spare_parts_bp.route('/api/locations-by-warehouse/<warehouse>')
@login_required
def api_locations_by_warehouse(warehouse):
    """Devuelve las ubicaciones disponibles en un almacén específico"""
    from app.blueprints.spare_parts.models import InventoryStock

    locations = db.session.query(InventoryStock.location_shelf).filter(
        InventoryStock.warehouse == warehouse,
        InventoryStock.location_shelf.isnot(None),
        InventoryStock.location_shelf != ''
    ).distinct().all()
    return jsonify([loc[0] for loc in locations if loc[0]])


@spare_parts_bp.route('/api/spare-part-stock/<int:id>')
@login_required
def api_spare_part_stock(id):
    try:
        part = SparePart.query.get_or_404(id)
        stocks = InventoryStock.query.filter_by(spare_part_id=id).all()

        origins = []
        all_warehouses = []

        for s in stocks:
            # ORIGEN: mostrar solo con stock > 0
            if safe_float(s.current_stock) > 0:
                origins.append({
                    'warehouse': s.warehouse,
                    'current_stock': safe_float(s.current_stock),
                    'location_shelf': s.location_shelf or ''
                })
            # DESTINO: incluir TODOS los almacenes (incluso con stock 0)
            if s.warehouse and s.warehouse not in all_warehouses:
                all_warehouses.append(s.warehouse)

        # 🔥 FORZAR que "General" esté siempre en la lista de destinos
        if 'General' not in all_warehouses:
            all_warehouses.append('General')

        # Si no hay almacenes, al menos mostrar el origen
        if not all_warehouses and origins:
            all_warehouses = [origins[0]['warehouse']]
        elif not all_warehouses:
            all_warehouses = ['General']

        return jsonify({
            'id': part.id,
            'code': part.code,
            'name': part.name,
            'unit': part.unit or 'pieza',
            'origins': origins,
            'all_warehouses': all_warehouses
        })
    except Exception as e:
        print(f"ERROR en api_spare_part_stock: {e}")
        return jsonify({'error': str(e)}), 500


@spare_parts_bp.route('/locations-admin/preview-merge', methods=['POST'])
@login_required
@admin_required
def preview_merge_locations():
    """Muestra, refacción por refacción, qué pasará al unir las ubicaciones (no cambia nada)."""
    src_wh = request.form.get('source_warehouse', '').strip()
    src_shelf = request.form.get('source_shelf', '').strip()
    dst_wh = request.form.get('target_warehouse', '').strip() or src_wh
    dst_shelf = request.form.get('target_shelf', '').strip()
    error = _merge_check(src_wh, src_shelf, dst_wh, dst_shelf)
    if error:
        return jsonify({'error': error}), 400
    plan = _merge_plan(src_wh, src_shelf, dst_wh, dst_shelf)
    if not plan:
        return jsonify({'error': 'La ubicación origen no tiene refacciones.'}), 400
    dest_rows = InventoryStock.query.filter_by(warehouse=dst_wh, location_shelf=dst_shelf).count()
    items = [{'code': i['part'].code if i['part'] else f'#{i["stock"].spare_part_id}',
              'name': i['part'].name if i['part'] else '',
              'unit': (i['part'].unit if i['part'] else None) or 'pieza',
              'quantity': float(i['qty']), 'target_exists': i['target'] is not None,
              'target_current_stock': float(i['before']), 'new_stock': float(i['after']),
              'target_shelf': (i['target'].location_shelf or dst_shelf) if i['target'] else dst_shelf} for i in plan]
    return jsonify({
        'source': {'warehouse': src_wh, 'shelf': src_shelf, 'total_items': len(plan), 'total_stock': float(sum(i['qty'] for i in plan))},
        'target': {'warehouse': dst_wh, 'shelf': dst_shelf, 'exists': dest_rows > 0, 'rows': dest_rows,
                   'combined': sum(1 for i in items if i['target_exists'])},
        'items': items,
    })


@spare_parts_bp.route('/movimiento/<int:movement_id>/reversar', methods=['POST'])
@login_required
def movement_reverse(movement_id):
    """Corrige un movimiento con su movimiento inverso, ligado al original (como cancelar un documento en un ERP).
    Si la salida se cargó a una OT, también se descuenta su costo con un consumo negativo."""
    from app.blueprints.consumables.models import ConsumptionRecord
    from app.blueprints.spare_parts.services import register_movement
    mov = SparePartMovement.query.get_or_404(movement_id)
    back = request.referrer or url_for('spare_parts.movements_list')
    if mov.reversal_of_id:
        flash('Ese movimiento ya es un reverso; no se revierte otra vez.', 'warning')
        return redirect(back)
    if SparePartMovement.query.filter_by(reversal_of_id=mov.id).first():
        flash('Ese movimiento ya se revirtió.', 'warning')
        return redirect(back)
    reason = (request.form.get('reason') or '').strip()[:200] or 'Corrección'
    opposite = 'in' if mov.movement_type == 'out' else 'out'
    ok = register_movement(spare_part_id=mov.spare_part_id, quantity=float(mov.quantity), movement_type=opposite,
                           warehouse=mov.warehouse or 'General', reference=f'Reverso de movimiento {mov.id}',
                           description=f'Reverso: {reason}', performed_by_id=current_user.id, work_order_id=mov.work_order_id)
    if not ok:
        flash('No hay existencias suficientes para revertir esa entrada.', 'danger')
        return redirect(back)
    new = SparePartMovement.query.filter_by(spare_part_id=mov.spare_part_id, reference_number=f'Reverso de movimiento {mov.id}') \
        .order_by(SparePartMovement.id.desc()).first()
    if new:
        new.reversal_of_id = mov.id
    if mov.movement_type == 'out' and mov.work_order_id:
        rec = ConsumptionRecord.query.filter_by(work_order_id=mov.work_order_id, spare_part_id=mov.spare_part_id) \
            .order_by(ConsumptionRecord.id.desc()).first()
        if rec is not None:
            db.session.add(ConsumptionRecord(spare_part_id=rec.spare_part_id, quantity=-abs(float(mov.quantity)), work_order_id=rec.work_order_id,
                                             equipment_id=rec.equipment_id, work_type=rec.work_type, unit_cost=rec.unit_cost,
                                             currency_code=rec.currency_code, unit_cost_base=rec.unit_cost_base, rate_to_base=rec.rate_to_base))
    db.session.commit()
    from app.core.access import audit
    audit('spare_parts', 'Movimiento revertido', f'mov {mov.id} ({reason})')
    flash(f'Movimiento {mov.id} revertido con un movimiento inverso: {reason}.', 'success')
    return redirect(back)
