import os
from flask import Blueprint, render_template, request, redirect, url_for, flash, jsonify, current_app
from flask_login import login_required, current_user
from app import db
from app.models.work_order import WorkOrder
from app.models.equipment import Equipment
from app.models.user import User
from datetime import datetime, timedelta
from app.notifications_helper import create_notification
from flask import url_for
from app.models.work_order_report import WorkOrderReport
from app.models.setting import Setting
from app.email_dispatcher import send_work_order_closed_email, send_preventive_completed_email
from app.models.preventive_schedule import PreventiveSchedule
from app.models.preventive_execution_log import PreventiveExecutionLog
from sqlalchemy import asc, desc, or_
from app.blueprints.spare_parts.models import SparePartMovement
from app.decorators import check_limit
from app.services.license_service import LicenseService
from app.utils.work_order_utils import generate_work_order_number
from app.services.pdf_generator import generate_work_order_pdf
from app.storage import static_path


# ============================================================
# FUNCIÓN AUXILIAR DE SEGURIDAD
# ============================================================

def safe_float(value, default=0.0):
    """Convierte a float de forma segura, manejando None, Decimal, str."""
    if value is None:
        return default
    try:
        return float(value)
    except (ValueError, TypeError):
        return default


work_orders_bp = Blueprint('work_orders', __name__, url_prefix='/work-orders')


def admin_or_supervisor_required(func):
    from functools import wraps
    @wraps(func)
    def decorated_view(*args, **kwargs):
        if not current_user.is_authenticated or current_user.role not in ['admin', 'supervisor']:
            flash('Acceso denegado. Se requieren permisos de administrador o supervisor.', 'danger')
            return redirect(url_for('dashboard.index'))
        return func(*args, **kwargs)

    return decorated_view


@work_orders_bp.route('/')
@login_required
def list_orders():
    try:
        tipo = request.args.get('tipo', 'todos')
        status = request.args.get('status', '')
        page = request.args.get('page', 1, type=int)
        per_page = 15
        sort_by = request.args.get('sort', 'created_at')
        sort_order = request.args.get('order', 'desc')

        if current_user.role in ['admin', 'supervisor']:
            query = WorkOrder.query
        else:
            query = WorkOrder.query.filter_by(assigned_to_id=current_user.id)

        if tipo == 'corrective':
            query = query.filter(WorkOrder.work_type == 'corrective')
        elif tipo == 'preventive':
            query = query.filter(WorkOrder.work_type == 'preventive')

        if status:
            query = query.filter(WorkOrder.status == status)

        sort_columns = {
            'number': WorkOrder.number,
            'equipment': WorkOrder.equipment_id,
            'type': WorkOrder.work_type,
            'problem': WorkOrder.problem_description,
            'assigned_to': WorkOrder.assigned_to_id,
            'status': WorkOrder.status,
            'created_at': WorkOrder.created_at
        }

        if sort_by == 'equipment':
            query = query.outerjoin(Equipment).order_by(
                asc(Equipment.name) if sort_order == 'asc' else desc(Equipment.name)
            )
        else:
            column = sort_columns.get(sort_by, WorkOrder.created_at)
            if sort_order == 'asc':
                query = query.order_by(asc(column))
            else:
                query = query.order_by(desc(column))

        vista = request.args.get('vista') or 'tabla'
        if vista == 'tarjetas':
            # Tarjetas por etapa (mismos filtros): las abiertas completas y las últimas cerradas
            from app.core.status_catalog import info as _status_info
            from app.services.cards import work_order_cards
            stages = ('open', 'assigned', 'in_progress', 'completed', 'closed')
            lanes = []
            for st in stages:
                if status and st != status:
                    continue
                rows = query.filter(WorkOrder.status == st).limit(12 if st == 'closed' else 60).all()
                lanes.append((st, _status_info('work_order', st)[0], _status_info('work_order', st)[2], work_order_cards(rows)))
            return render_template('work_orders/list.html', orders=[], pagination=None, lanes=lanes, vista=vista,
                                   tipo_actual=tipo, status_actual=status, sort_by=sort_by, sort_order=sort_order,
                                   total=sum(len(l[3]) for l in lanes))

        pagination = query.paginate(page=page, per_page=per_page, error_out=False)
        orders = pagination.items

        return render_template('work_orders/list.html',
                               orders=orders,
                               pagination=pagination,
                               tipo_actual=tipo,
                               status_actual=status,
                               sort_by=sort_by,
                               sort_order=sort_order, vista=vista, total=pagination.total)
    except Exception as e:
        current_app.logger.exception(f"Error en list_orders: {str(e)}")
        flash('Ocurrió un error al cargar la lista de órdenes. Por favor, intente nuevamente.', 'danger')
        return render_template('work_orders/list.html', orders=[], pagination=None, vista='tabla', total=0,
                               tipo_actual='todos', status_actual='', sort_by='created_at', sort_order='desc')


@work_orders_bp.route('/create', methods=['GET', 'POST'])
@login_required
@check_limit('work_orders', redirect_url='work_orders.list_orders')
def create_order():
    try:
        if request.method == 'POST':
            work_type = request.form.get('work_type', 'corrective')
            if work_type != 'corrective':
                flash('No se permiten órdenes preventivas manuales. Use el módulo de mantenimiento preventivo.',
                      'warning')
                return redirect(url_for('work_orders.create_order'))

            from app.core.record_codes import CodeError, insert as insert_with_code, take
            number, code_error = take('work_order', request.form)
            if code_error:
                flash(code_error, 'danger')
                return render_template('work_orders/create.html', equipments=Equipment.query.order_by(Equipment.code).all())

            equipment_option = request.form.get('equipment_option')
            equipment_id = request.form.get('equipment_id')
            if equipment_id == '' or equipment_id == 'None':
                equipment_id = None
            else:
                equipment_id = int(equipment_id) if equipment_id else None

            if equipment_option == 'existing' and equipment_id:
                work_order = WorkOrder(
                    number=number,
                    equipment_id=equipment_id,
                    problem_description=request.form.get('problem_description'),
                    created_by_id=current_user.id,
                    status='open',
                    needs_equipment_registration=False,
                    work_type='corrective'
                )
            else:
                work_order = WorkOrder(
                    number=number,
                    equipment_id=None,
                    problem_description=request.form.get('problem_description'),
                    temporary_location=request.form.get('temporary_location'),
                    temporary_description=request.form.get('temporary_description'),
                    created_by_id=current_user.id,
                    status='open',
                    needs_equipment_registration=True,
                    work_type='corrective'
                )

            work_order.failure_type = request.form.get('failure_type') or None
            work_order.root_cause = request.form.get('root_cause') or None
            work_order.work_performed = request.form.get('work_performed') or None
            work_order.parts_used = request.form.get('parts_used') or None
            work_order.downtime_hours = safe_float(request.form.get('downtime_hours'))

            try:
                insert_with_code(work_order, 'work_order', request.form, commit=True)
            except CodeError as exc:
                db.session.rollback()
                flash(str(exc), 'danger')
                return render_template('work_orders/create.html', equipments=Equipment.query.order_by(Equipment.code).all())
            number = work_order.number
            try:
                from app.blueprints.workflows.engine import start_if_required
                if start_if_required('work_order', work_order, current_user):
                    flash(f'La OT {number} requiere liberación: quedó pendiente de aprobación.', 'info')
            except Exception:
                db.session.rollback()
                current_app.logger.exception('No se pudo evaluar el flujo de trabajo de la OT')

            LicenseService.increment_count('work_orders')

            remaining = LicenseService.get_remaining('work_orders')
            if remaining <= 5 and remaining > 0 and not LicenseService.is_unlimited():
                flash(
                    f'⚠️ Te quedan {remaining} órdenes disponibles en el plan gratuito. Considera actualizar a ilimitado.',
                    'info')

            flash(f'OT {number} creada exitosamente', 'success')
            return redirect(url_for('work_orders.list_orders'))

        equipments = Equipment.query.order_by(Equipment.code).all()
        return render_template('work_orders/create.html', equipments=equipments)
    except Exception as e:
        current_app.logger.error(f"Error en create_order: {str(e)}")
        flash('Ocurrió un error al crear la orden. Por favor, intente nuevamente.', 'danger')
        return redirect(url_for('work_orders.list_orders'))


@work_orders_bp.route('/<int:id>')
@login_required
def view_order(id):
    try:
        order = WorkOrder.query.get_or_404(id)
        if current_user.role not in ['admin', 'supervisor'] and order.assigned_to_id != current_user.id:
            flash('No tienes permiso para ver esta OT', 'danger')
            return redirect(url_for('work_orders.list_orders'))

        from app.blueprints.spare_parts.models import SparePartMovement, EquipmentSparePart, SparePart, InventoryStock

        spare_part_movements = SparePartMovement.query.filter_by(work_order_id=id, movement_type='out').all()

        equipment_spare_parts = []
        if order.equipment_id and order.work_type == 'corrective':
            equipment_spare_parts = EquipmentSparePart.query.filter_by(equipment_id=order.equipment_id).all()
            for esp in equipment_spare_parts:
                esp.spare_part = SparePart.query.get(esp.spare_part_id)
                if esp.spare_part:
                    stocks = InventoryStock.query.filter_by(spare_part_id=esp.spare_part_id).all()
                    esp.stock_locations = stocks
                    esp.total_stock = sum(safe_float(s.current_stock) for s in stocks)

        from app.blueprints.safety import services as safety
        from app.blueprints.safety.models import SafetyLockout, SafetyProcedure
        from app.blueprints.incidents.models import Incident
        from app.blueprints.incidents.services import can_revert
        safety_ctx = {
            'procedures': safety.procedures_for_work_order(order),
            'lockouts': SafetyLockout.query.filter(
                (SafetyLockout.work_order_id == order.id) |
                ((SafetyLockout.context_type == 'work_order') & (SafetyLockout.context_key == str(order.id)))
            ).order_by(SafetyLockout.applied_at.desc()).all(),
            'all_procedures': SafetyProcedure.query.filter_by(is_active=True).order_by(SafetyProcedure.code).all(),
        }
        return render_template('work_orders/view.html',
                               order=order,
                               equipment_spare_parts=equipment_spare_parts,
                               spare_part_movements=spare_part_movements,
                               safety_ctx=safety_ctx,
                               source_incident=Incident.query.filter_by(work_order_id=order.id).first(),
                               can_revert_to_incident=can_revert(order))
    except Exception as e:
        current_app.logger.error(f"Error en view_order para ID {id}: {str(e)}")
        flash('Ocurrió un error al cargar la orden. Por favor, intente nuevamente.', 'danger')
        return redirect(url_for('work_orders.list_orders'))


@work_orders_bp.route('/<int:id>/edit', methods=['GET', 'POST'])
@login_required
def edit_order(id):
    try:
        order = WorkOrder.query.get_or_404(id)

        if not (current_user.role in ['admin', 'supervisor'] or
                (order.assigned_to_id == current_user.id and order.status not in ['completed', 'closed', 'cancelled'])):
            flash('No tienes permiso para editar esta orden', 'danger')
            return redirect(url_for('work_orders.list_orders'))

        if request.method == 'POST':
            order.problem_description = request.form.get('problem_description')

            if request.form.get('assign_equipment') == 'yes':
                equipment_id = request.form.get('equipment_id')
                if equipment_id and equipment_id != '':
                    order.equipment_id = int(equipment_id)
                    order.needs_equipment_registration = False
                    order.temporary_location = None
                    order.temporary_description = None

            assigned_to = request.form.get('assigned_to_id')
            new_assigned_id = int(assigned_to) if assigned_to and assigned_to != '' else None
            old_assigned_id = order.assigned_to_id
            order.assigned_to_id = new_assigned_id

            if new_assigned_id and new_assigned_id != old_assigned_id:
                if order.work_type == 'corrective':
                    create_notification(
                        user_id=new_assigned_id,
                        title=f"Nueva OT asignada: {order.number}",
                        message=f"Se te ha asignado la orden {order.number}.",
                        event_type='work_order_assigned',
                        related_id=order.id,
                        link=url_for('work_orders.view_order', id=order.id, _external=True)
                    )

            new_status = request.form.get('status')
            if new_status and new_status != order.status:
                from app.core.states import can_transition, state_label
                if not can_transition('work_order', order.status, new_status):
                    if current_user.role != 'admin' or not (request.form.get('state_reason') or '').strip():
                        db.session.rollback()
                        flash(f'No se puede pasar de «{state_label("work_order", order.status)[0]}» a '
                              f'«{state_label("work_order", new_status)[0]}». Sólo un administrador puede hacerlo, escribiendo el motivo.',
                              'danger')
                        return redirect(request.url)
                order.status = new_status
                if new_status == 'in_progress' and not order.start_date:
                    order.start_date = datetime.utcnow()
                elif new_status == 'completed' and not order.completion_date:
                    order.completion_date = datetime.utcnow()
                elif new_status == 'assigned' and not order.assigned_at:
                    order.assigned_at = datetime.utcnow()

                # ============================================================
                # 🔥 VALIDACIÓN: Asegurar que start_date >= created_at
                # ============================================================
                if order.start_date and order.created_at and order.start_date < order.created_at:
                    flash('La fecha de inicio no puede ser anterior a la fecha de creación.', 'danger')
                    db.session.rollback()
                    return redirect(request.url)

                # ============================================================
                # 🔥 VALIDACIÓN: Asegurar que completion_date >= start_date
                # ============================================================
                if order.completion_date and order.start_date and order.completion_date < order.start_date:
                    flash('La fecha de completado no puede ser anterior a la fecha de inicio.', 'danger')
                    db.session.rollback()
                    return redirect(request.url)

            if order.work_type == 'corrective':
                order.failure_type = request.form.get('failure_type') or None
                order.root_cause = request.form.get('root_cause') or None
                order.work_performed = request.form.get('work_performed') or None
                order.parts_used = request.form.get('parts_used') or None
                order.downtime_hours = safe_float(request.form.get('downtime_hours'))

            raw_est = (request.form.get('estimated_hours') or '').strip()
            if raw_est or 'estimated_hours' in request.form:
                order.estimated_hours = safe_float(raw_est, default=None) if raw_est else None   # capacidad del personal
            order.resolution_summary = request.form.get('resolution_summary') or None
            order.updated_at = datetime.utcnow()

            # ============================================================
            # 🔥 VALIDACIÓN FINAL ANTES DE GUARDAR (usando el modelo)
            # ============================================================
            try:
                order.validate_dates()
            except ValueError as ve:
                flash(f'⚠️ Error de validación: {str(ve)}', 'danger')
                db.session.rollback()
                return redirect(request.url)

            db.session.commit()

            flash(f'OT {order.number} actualizada', 'success')
            return redirect(url_for('work_orders.view_order', id=id))

        equipments = Equipment.query.order_by(Equipment.code).all()
        from app.services.capacity import suggest_assignees
        technicians = [c['user'] for c in suggest_assignees(order.equipment_id)]   # por idoneidad; incluye perfiles propios
        status_choices = [
            ('open', 'Abierta'),
            ('assigned', 'Asignada'),
            ('in_progress', 'En Progreso'),
            ('completed', 'Completada'),
            ('closed', 'Cerrada'),
            ('cancelled', 'Cancelada')
        ]

        return render_template('work_orders/edit.html',
                               order=order,
                               equipments=equipments,
                               technicians=technicians,
                               status_choices=status_choices)
    except Exception as e:
        current_app.logger.error(f"Error en edit_order para ID {id}: {str(e)}")
        flash('Ocurrió un error al cargar el formulario de edición.', 'danger')
        return redirect(url_for('work_orders.view_order', id=id))


@work_orders_bp.route('/<int:id>/start', methods=['POST'])
@login_required
def start_order(id):
    try:
        order = WorkOrder.query.get_or_404(id)
        if not order.can_start(current_user):
            flash('No puedes iniciar esta OT', 'danger')
            return redirect(url_for('work_orders.list_orders'))

        # Flujo de trabajo: una OT pendiente de liberación (o rechazada) no puede iniciarse
        from app.blueprints.workflows.engine import can_proceed
        if not can_proceed('work_order', order):
            flash('Esta OT requiere liberación (aprobación) antes de iniciarse. Consulta su estatus o la '
                  'bandeja de aprobación.', 'warning')
            return redirect(url_for('work_orders.view_order', id=order.id))

        # Seguridad: si la OT/equipo tiene procedimientos LOTO, exigir bloqueo con evidencia
        from app.blueprints.safety import services as safety
        if safety.procedures_for_work_order(order) and not safety.open_lockout('work_order', str(order.id), current_user.id):
            flash('Antes de iniciar aplica el procedimiento de bloqueo/etiquetado con evidencia.', 'warning')
            return redirect(url_for('safety.lockout_start', context_type='work_order', context_key=str(order.id),
                                    next=url_for('work_orders.view_order', id=order.id)))

        order.status = 'in_progress'
        order.start_date = datetime.utcnow()

        # ============================================================
        # 🔥 VALIDACIÓN: Asegurar que start_date >= created_at
        # ============================================================
        if order.start_date and order.created_at and order.start_date < order.created_at:
            flash('La fecha de inicio no puede ser anterior a la fecha de creación.', 'danger')
            db.session.rollback()
            return redirect(url_for('work_orders.view_order', id=id))

        db.session.commit()
        flash(f'OT {order.number} iniciada', 'success')
        return redirect(url_for('work_orders.view_order', id=id))
    except Exception as e:
        current_app.logger.error(f"Error en start_order para ID {id}: {str(e)}")
        flash('Ocurrió un error al iniciar la orden. Por favor, intente nuevamente.', 'danger')
        return redirect(url_for('work_orders.view_order', id=id))


@work_orders_bp.route('/<int:id>/complete', methods=['GET', 'POST'])
@login_required
def complete_order(id):
    try:
        order = WorkOrder.query.get_or_404(id)
        if not order.can_complete(current_user):
            flash('No puedes completar esta OT', 'danger')
            return redirect(url_for('work_orders.list_orders'))

        equipment_spare_parts = []
        if order.equipment_id and order.work_type == 'corrective':
            from app.blueprints.spare_parts.models import EquipmentSparePart, SparePart, InventoryStock
            equipment_spare_parts = EquipmentSparePart.query.filter_by(equipment_id=order.equipment_id).all()
            for esp in equipment_spare_parts:
                esp.spare_part = SparePart.query.get(esp.spare_part_id)
                stocks = InventoryStock.query.filter_by(spare_part_id=esp.spare_part_id).all()
                esp.stock_locations = stocks
                esp.total_stock = sum(safe_float(s.current_stock) for s in stocks)

        from app.blueprints.safety import services as safety
        lockout = safety.open_lockout('work_order', str(order.id))

        try:
            from app.models.ppe import required_for
            required_ppe = required_for(equipment=order.equipment, user=current_user) if order.equipment else required_for(user=current_user)
        except Exception:   # noqa: BLE001
            required_ppe = []
        if request.method == 'POST':
            if lockout:
                missing = safety.release_requirements_missing(lockout, request.files)
                if missing:
                    flash(missing, 'danger')
                    return redirect(request.url)
            missing_ppe = [p.name for p in required_ppe if request.form.get(f'ppe_ok_{p.id}') != '1']
            if missing_ppe:
                flash('Confirma que cuentas con el equipo de protección personal: ' + ', '.join(missing_ppe) + '.', 'danger')
                return redirect(request.url)
            order.status = 'completed'
            order.completion_date = datetime.utcnow()
            order.resolution = request.form.get('resolution')
            order.downtime_hours = safe_float(request.form.get('downtime_hours'))
            if (request.form.get('labor_hours') or '').strip():
                order.labor_hours = safe_float(request.form.get('labor_hours'), default=None)   # horas hombre (mano de obra)
            order.failure_type = request.form.get('failure_type') or None
            fm = request.form.get('failure_mode_id') or ''
            order.failure_mode_id = int(fm) if fm.isdigit() else None   # modo de falla del catálogo
            order.root_cause = request.form.get('root_cause') or None
            order.work_performed = request.form.get('work_performed') or None
            order.parts_used = request.form.get('parts_used') or None
            order.closed_by_id = current_user.id

            # ============================================================
            # 🔥 VALIDACIÓN: Asegurar que completion_date >= created_at
            # ============================================================
            if order.completion_date and order.created_at and order.completion_date < order.created_at:
                flash('La fecha de completado no puede ser anterior a la fecha de creación.', 'danger')
                db.session.rollback()
                return redirect(request.url)

            # ============================================================
            # 🔥 VALIDACIÓN: Asegurar que completion_date >= start_date
            # ============================================================
            if order.completion_date and order.start_date and order.completion_date < order.start_date:
                flash('La fecha de completado no puede ser anterior a la fecha de inicio.', 'danger')
                db.session.rollback()
                return redirect(request.url)

            # ============================================================
            # 🔥 VALIDACIÓN FINAL (usando el modelo)
            # ============================================================
            try:
                order.validate_dates()
            except ValueError as ve:
                flash(f'⚠️ Error de validación: {str(ve)}', 'danger')
                db.session.rollback()
                return redirect(request.url)

            db.session.commit()

            if order.work_type == 'corrective' and order.equipment_id:
                import json
                from app.blueprints.spare_parts.services import consume_spare_part
                from app.blueprints.spare_parts.models import SparePart
                consumptions_json = request.form.get('consumptions', '[]')
                try:
                    consumptions = json.loads(consumptions_json)
                except:
                    consumptions = []

                for item in consumptions:
                    spare_part_id = item['spare_part_id']
                    stock_id = item['stock_id']
                    quantity = safe_float(item.get('quantity', 0))
                    if quantity <= 0:
                        continue

                    stock_record = InventoryStock.query.get(stock_id)
                    if not stock_record:
                        flash(f'Ubicación de stock no encontrada para refacción ID {spare_part_id}', 'warning')
                        continue

                    current_stock = safe_float(stock_record.current_stock)
                    if current_stock < quantity:
                        part = SparePart.query.get(spare_part_id)
                        flash(
                            f'⚠️ Stock insuficiente de {part.name} en {stock_record.warehouse}. Disponible: {current_stock}',
                            'warning')
                        continue

                    success = consume_spare_part(
                        spare_part_id=spare_part_id,
                        quantity=quantity,
                        warehouse=stock_record.warehouse,
                        reference=f'Correctivo OT {order.number}',
                        performed_by_id=current_user.id,
                        work_order_id=order.id,
                        preventive_execution_log_id=None
                    )
                    if success:
                        part = SparePart.query.get(spare_part_id)
                        from app.blueprints.consumables.services import record_distributed
                        record_distributed(spare_part_id, quantity, [], current_user.id, work_order_id=order.id,
                                           equipment_id=order.equipment_id, work_type='corrective')
                        db.session.commit()
                        flash(f'✅ Consumido {quantity} de {part.name} desde {stock_record.warehouse}', 'info')
                    else:
                        part = SparePart.query.get(spare_part_id)
                        flash(f'❌ No se pudo registrar consumo de {part.name} desde {stock_record.warehouse}', 'danger')

            if order.created_by_id and order.created_by_id != current_user.id:
                if order.work_type == 'corrective':
                    create_notification(
                        user_id=order.created_by_id,
                        title=f"OT completada: {order.number}",
                        message=f"La orden {order.number} ha sido completada por {current_user.username}.",
                        event_type='work_order_completed',
                        related_id=order.id,
                        link=url_for('work_orders.view_order', id=order.id, _external=True)
                    )

            if lockout:
                safety.release_lockout(lockout, request.files, current_user.id, request.form.get('release_notes'),
                                       work_order_id=order.id)
                db.session.commit()

            flash(f'OT {order.number} completada', 'success')
            return redirect(url_for('work_orders.view_order', id=order.id))

        return render_template('work_orders/complete.html',
                               order=order,
                               equipment_spare_parts=equipment_spare_parts,
                               lockout=lockout, required_ppe=required_ppe)
    except Exception as e:
        current_app.logger.error(f"Error en complete_order para ID {id}: {str(e)}")
        flash('Ocurrió un error al completar la orden. Por favor, intente nuevamente.', 'danger')
        return redirect(url_for('work_orders.view_order', id=id))


@work_orders_bp.route('/<int:id>/close', methods=['POST'])
@login_required
def close_order(id):
    try:
        from app.services.pdf_generator import generate_work_order_pdf

        order = WorkOrder.query.get_or_404(id)
        if not order.can_close(current_user):
            flash('No tienes permiso para cerrar esta OT', 'danger')
            return redirect(url_for('work_orders.list_orders'))

        if not order.equipment_id:
            flash('Antes de cerrar la OT, ligala al equipo correspondiente (edítala): sin equipo su costo y su falla '
                  'no quedan en el historial de ningún activo.', 'warning')
            return redirect(url_for('work_orders.view_order', id=id))

        closure_notes = request.form.get('closure_notes', '')
        if closure_notes:
            order.resolution_summary = closure_notes

        duration_minutes = None
        if order.start_date and order.completion_date:
            duration_minutes = int((order.completion_date - order.start_date).total_seconds() / 60)

        order.status = 'closed'
        order.closed_by_id = current_user.id
        order.closed_at = datetime.utcnow()

        # ============================================================
        # 🔥 VALIDACIÓN: Asegurar que closed_at >= completion_date
        # ============================================================
        if order.closed_at and order.completion_date and order.closed_at < order.completion_date:
            flash('La fecha de cierre no puede ser anterior a la fecha de completado.', 'danger')
            db.session.rollback()
            return redirect(request.url)

        # ============================================================
        # 🔥 VALIDACIÓN: Asegurar que closed_at >= created_at
        # ============================================================
        if order.closed_at and order.created_at and order.closed_at < order.created_at:
            flash('La fecha de cierre no puede ser anterior a la fecha de creación.', 'danger')
            db.session.rollback()
            return redirect(request.url)

        # ============================================================
        # 🔥 VALIDACIÓN FINAL (usando el modelo)
        # ============================================================
        try:
            order.validate_dates()
        except ValueError as ve:
            flash(f'⚠️ Error de validación: {str(ve)}', 'danger')
            db.session.rollback()
            return redirect(request.url)

        db.session.commit()

        if order.work_type == 'preventive' and order.preventive_schedule_id:
            schedule = PreventiveSchedule.query.get(order.preventive_schedule_id)
            if schedule:
                log = PreventiveExecutionLog(
                    group_id=schedule.group_id,
                    equipment_id=order.equipment_id,
                    executed_at=datetime.utcnow(),
                    executed_by_id=current_user.id,
                    work_order_id=order.id,
                    notes=order.resolution_summary,
                    duration_minutes=duration_minutes,
                    total_activities=None
                )
                db.session.add(log)

                schedule.last_completion_date = datetime.utcnow()
                schedule.next_due_date = schedule.compute_next_due(schedule.last_completion_date)
                schedule.status = 'done'
                db.session.add(schedule)
                db.session.commit()
                flash('Calendario preventivo actualizado y ejecución registrada', 'info')

        pdf_generated = False
        try:
            existing_report = WorkOrderReport.query.filter_by(work_order_id=order.id).first()
            if existing_report:
                pdf_info = {
                    'file_path': existing_report.file_path,
                    'filename': existing_report.filename,
                    'file_size': existing_report.file_size,
                    'absolute_path': static_path(existing_report.file_path)
                }
                flash(f'OT {order.number} cerrada. Reporte PDF ya existente.', 'info')
                pdf_generated = True
            else:
                pdf_info = generate_work_order_pdf(order)
                report = WorkOrderReport(
                    work_order_id=order.id,
                    file_path=pdf_info['file_path'],
                    filename=pdf_info['filename'],
                    file_size=pdf_info['file_size']
                )
                db.session.add(report)
                db.session.commit()
                flash(f'OT {order.number} cerrada. Reporte PDF generado.', 'success')
                pdf_generated = True
        except Exception as pdf_error:
            current_app.logger.error(f"Error generando PDF para OT {order.id}: {str(pdf_error)}")
            flash('No se pudo generar el reporte PDF. Por favor, contacte al administrador.', 'danger')
            return redirect(url_for('work_orders.view_order', id=order.id))

        if __import__('app.services.mailer', fromlist=['x']).mail_enabled() and order.work_type == 'corrective' and pdf_generated:
            try:
                success = send_work_order_closed_email(order, pdf_info['absolute_path'])
                if success:
                    flash('Correo con reporte enviado al técnico/supervisor', 'info')
                    order.email_sent = True
                    order.email_failed_at = None
                else:
                    flash('OT cerrada, pero no se pudo enviar el correo (error de conexión o límite diario).',
                          'warning')
                    order.email_sent = False
                    order.email_failed_at = datetime.utcnow()
                db.session.commit()
            except Exception as email_error:
                current_app.logger.error(f"Error enviando correo para OT {order.id}: {str(email_error)}")
                flash(f'OT cerrada pero no se pudo enviar el correo: {str(email_error)}', 'warning')
                order.email_sent = False
                order.email_failed_at = datetime.utcnow()
                db.session.commit()

        elif __import__('app.services.mailer', fromlist=['x']).mail_enabled() and order.work_type == 'preventive' and pdf_generated:
            try:
                success = send_preventive_completed_email(order, pdf_info['absolute_path'])
                if success:
                    flash('Correo preventivo enviado', 'info')
                    order.email_sent = True
                    order.email_failed_at = None
                else:
                    flash(
                        'Mantenimiento completado, pero no se pudo enviar el correo (error de conexión o límite diario).',
                        'warning')
                    order.email_sent = False
                    order.email_failed_at = datetime.utcnow()
                db.session.commit()
            except Exception as email_error:
                current_app.logger.error(f"Error enviando correo preventivo para OT {order.id}: {str(email_error)}")
                flash(f'Mantenimiento completado pero no se pudo enviar el correo: {str(email_error)}', 'warning')
                order.email_sent = False
                order.email_failed_at = datetime.utcnow()
                db.session.commit()

        return redirect(url_for('work_orders.view_order', id=order.id))
    except Exception as e:
        current_app.logger.error(f"Error en close_order para ID {id}: {str(e)}")
        flash('Ocurrió un error al cerrar la orden. Por favor, intente nuevamente.', 'danger')
        return redirect(url_for('work_orders.view_order', id=id))


@work_orders_bp.route('/<int:id>/delete', methods=['POST'])
@login_required
def delete_order(id):
    try:
        order = WorkOrder.query.get_or_404(id)
        if current_user.role not in ['admin', 'supervisor']:
            flash('No tienes permiso para eliminar órdenes de trabajo', 'danger')
            return redirect(url_for('work_orders.view_order', id=id))

        # Una OT es historia del equipo (costos, consumos, evidencias, indicadores): nunca se borra.
        # Abierta, asignada o en ejecución se CANCELA con motivo; terminada o cerrada no se toca.
        if order.status in ('completed', 'closed'):
            flash(f'La OT {order.number} ya está terminada o cerrada: forma parte del historial del equipo y no se elimina.', 'warning')
            return redirect(url_for('work_orders.view_order', id=id))
        if order.status == 'cancelled':
            flash(f'La OT {order.number} ya está cancelada.', 'info')
            return redirect(url_for('work_orders.view_order', id=id))
        from flask import g
        from app.blueprints.spare_parts.reservations import MaterialReservation
        g.state_reason = (request.form.get('reason') or 'Cancelada desde «Eliminar»').strip()[:500]
        order.status = 'cancelled'
        released = 0
        for r in MaterialReservation.query.filter_by(work_order_id=order.id, status='reservada'):
            r.status, r.closed_at = 'liberada', datetime.utcnow()
            released += 1
        db.session.commit()
        from app.core.access import audit
        audit('work_orders', 'OT cancelada', f'{order.number}: {g.state_reason}')
        flash(f'OT {order.number} cancelada (se conserva en el historial del equipo)'
              + (f'; se liberaron {released} reserva(s) de material.' if released else '.'), 'success')
        return redirect(url_for('work_orders.view_order', id=id))
    except Exception as e:
        current_app.logger.error(f"Error en delete_order para ID {id}: {str(e)}")
        flash('Ocurrió un error al eliminar la orden. Por favor, intente nuevamente.', 'danger')
        return redirect(url_for('work_orders.view_order', id=id))


@work_orders_bp.route('/<int:id>/resend-email', methods=['POST'])
@login_required
def resend_email(id):
    try:
        order = WorkOrder.query.get_or_404(id)

        if order.status != 'closed':
            flash('Esta orden no está cerrada, no se puede reenviar el correo.', 'danger')
            return redirect(url_for('work_orders.view_order', id=order.id))

        report = WorkOrderReport.query.filter_by(work_order_id=order.id).first()
        if not report:
            flash('No se encontró el reporte PDF asociado a esta orden.', 'danger')
            return redirect(url_for('work_orders.view_order', id=order.id))

        pdf_path = static_path(report.file_path)
        if not os.path.exists(pdf_path):
            flash('El archivo PDF no existe en el servidor.', 'danger')
            return redirect(url_for('work_orders.view_order', id=order.id))

        if order.work_type == 'corrective':
            success = send_work_order_closed_email(order, pdf_path)
        else:
            success = send_preventive_completed_email(order, pdf_path)

        if success:
            order.email_sent = True
            order.email_failed_at = None
            db.session.commit()
            flash('✅ Correo reenviado exitosamente', 'success')
        else:
            order.email_failed_at = datetime.utcnow()
            db.session.commit()
            flash('❌ No se pudo enviar el correo (error de conexión o límite diario). Intente más tarde.', 'warning')
        return redirect(url_for('work_orders.view_order', id=order.id))
    except Exception as e:
        current_app.logger.error(f"Error en resend_email para ID {id}: {str(e)}")
        flash('Ocurrió un error al reenviar el correo. Por favor, intente más tarde.', 'danger')
        return redirect(url_for('work_orders.view_order', id=id))


# ============================================================
# RUTA: EDITAR FECHAS DE UNA ORDEN DE TRABAJO (SIMPLIFICADA)
# ============================================================

@work_orders_bp.route('/<int:id>/edit-dates', methods=['GET', 'POST'])
@login_required
@admin_or_supervisor_required
def edit_dates(id):
    """
    Editar las fechas de una orden de trabajo (solo admin/supervisor).
    Al guardar, se regenera el PDF automáticamente.
    """
    from app.utils import parse_local_datetime, localize_datetime

    # ============================================================
    # 🔥 CRÍTICO: Limpiar la sesión antes de cualquier operación
    # ============================================================
    try:
        db.session.rollback()
    except:
        pass

    order = WorkOrder.query.get_or_404(id)

    # Solo permitir editar órdenes completadas o cerradas
    if order.status not in ['completed', 'closed']:
        flash('Solo se pueden editar fechas de órdenes completadas o cerradas.', 'warning')
        return redirect(url_for('work_orders.view_order', id=order.id))

    def format_for_input(dt):
        if dt:
            local_dt = localize_datetime(dt)
            return local_dt.strftime('%Y-%m-%dT%H:%M')
        return ''

    if request.method == 'POST':
        # ============================================================
        # 🔥 Usar begin_nested() para tener un savepoint
        # ============================================================
        try:
            with db.session.begin_nested():
                # 1. Leer y parsear fechas
                if request.form.get('created_at'):
                    order.created_at = parse_local_datetime(request.form.get('created_at'))
                if request.form.get('start_date'):
                    order.start_date = parse_local_datetime(request.form.get('start_date'))
                if request.form.get('completion_date'):
                    order.completion_date = parse_local_datetime(request.form.get('completion_date'))
                if request.form.get('closed_at'):
                    order.closed_at = parse_local_datetime(request.form.get('closed_at'))

                downtime_hours_str = request.form.get('downtime_hours')
                if downtime_hours_str and downtime_hours_str.strip():
                    order.downtime_hours = safe_float(downtime_hours_str)
                else:
                    if order.start_date and order.completion_date:
                        delta = order.completion_date - order.start_date
                        order.downtime_hours = delta.total_seconds() / 3600.0
                    else:
                        order.downtime_hours = 0.0

        except ValueError as ve:
            flash(f'Error en el formato de fecha: {str(ve)}', 'danger')
            db.session.rollback()
            return render_template('work_orders/edit_dates.html',
                                   order=order,
                                   created_at=format_for_input(order.created_at),
                                   start_date=format_for_input(order.start_date),
                                   completion_date=format_for_input(order.completion_date),
                                   closed_at=format_for_input(order.closed_at))

        # 2. Validación antes del commit
        errors = order.validate_dates()
        if errors:
            db.session.rollback()
            for err in errors:
                flash(f'⚠️ {err}', 'danger')
            return render_template('work_orders/edit_dates.html',
                                   order=order,
                                   created_at=format_for_input(order.created_at),
                                   start_date=format_for_input(order.start_date),
                                   completion_date=format_for_input(order.completion_date),
                                   closed_at=format_for_input(order.closed_at))

        # 3. Guardar (el evento before_update hará la validación final)
        try:
            db.session.commit()
            flash('✅ Fechas actualizadas correctamente.', 'success')
        except ValueError as ve:
            db.session.rollback()
            flash(f'⚠️ {str(ve)}', 'danger')
            return render_template('work_orders/edit_dates.html',
                                   order=order,
                                   created_at=format_for_input(order.created_at),
                                   start_date=format_for_input(order.start_date),
                                   completion_date=format_for_input(order.completion_date),
                                   closed_at=format_for_input(order.closed_at))
        except Exception as e:
            db.session.rollback()
            flash(f'Error al guardar: {str(e)}', 'danger')
            return render_template('work_orders/edit_dates.html',
                                   order=order,
                                   created_at=format_for_input(order.created_at),
                                   start_date=format_for_input(order.start_date),
                                   completion_date=format_for_input(order.completion_date),
                                   closed_at=format_for_input(order.closed_at))

        # 4. Regenerar PDF (solo si se guardó correctamente)
        try:
            pdf_info = generate_work_order_pdf(order)
            report = WorkOrderReport.query.filter_by(work_order_id=order.id).first()

            if report:
                report.file_path = pdf_info['file_path']
                report.filename = pdf_info['filename']
                report.file_size = pdf_info['file_size']
            else:
                report = WorkOrderReport(
                    work_order_id=order.id,
                    file_path=pdf_info['file_path'],
                    filename=pdf_info['filename'],
                    file_size=pdf_info['file_size']
                )
                db.session.add(report)

            db.session.commit()
            flash('✅ PDF regenerado correctamente.', 'success')

        except Exception as pdf_error:
            current_app.logger.error(f"Error regenerando PDF: {str(pdf_error)}")
            flash('⚠️ Fechas actualizadas pero hubo un error al regenerar el PDF.', 'warning')

        return redirect(url_for('work_orders.view_order', id=order.id))

    # GET: mostrar formulario con valores actuales
    return render_template('work_orders/edit_dates.html',
                           order=order,
                           created_at=format_for_input(order.created_at),
                           start_date=format_for_input(order.start_date),
                           completion_date=format_for_input(order.completion_date),
                           closed_at=format_for_input(order.closed_at))


# ============================================================
# 🔥 NUEVA RUTA: API DE BÚSQUEDA DE OTs (para servicios externos)
# ============================================================

@work_orders_bp.route('/api/search', methods=['GET'])
@login_required
def api_search_orders():
    """API para buscar OTs con filtros (usado en servicios externos)"""

    # Obtener parámetros de búsqueda
    search = request.args.get('search', '').strip()
    equipment_id = request.args.get('equipment_id', type=int)
    status_filter = request.args.get('status', '')
    date_from = request.args.get('date_from', '')
    date_to = request.args.get('date_to', '')

    query = WorkOrder.query

    # Filtro por búsqueda (número o equipo)
    if search:
        query = query.join(Equipment).filter(
            or_(
                WorkOrder.number.ilike(f'%{search}%'),
                Equipment.name.ilike(f'%{search}%'),
                Equipment.code.ilike(f'%{search}%')
            )
        )

    if equipment_id:
        query = query.filter(WorkOrder.equipment_id == equipment_id)

    if status_filter:
        query = query.filter(WorkOrder.status == status_filter)

    if date_from:
        try:
            from_dt = datetime.strptime(date_from, '%Y-%m-%d')
            query = query.filter(WorkOrder.created_at >= from_dt)
        except:
            pass

    if date_to:
        try:
            to_dt = datetime.strptime(date_to, '%Y-%m-%d') + timedelta(days=1)
            query = query.filter(WorkOrder.created_at < to_dt)
        except:
            pass

    # Ordenar por fecha de creación descendente
    query = query.order_by(WorkOrder.created_at.desc()).limit(50)

    # Preparar respuesta JSON
    results = []
    for wo in query.all():
        results.append({
            'id': wo.id,
            'number': wo.number,
            'equipment_name': wo.equipment.name if wo.equipment else 'Sin equipo',
            'equipment_code': wo.equipment.code if wo.equipment else '',
            'status': wo.status,
            'status_label': {
                'open': 'Abierta',
                'assigned': 'Asignada',
                'in_progress': 'En Progreso',
                'completed': 'Completada',
                'closed': 'Cerrada',
                'cancelled': 'Cancelada'
            }.get(wo.status, wo.status),
            'created_at': wo.created_at.isoformat(),
            'closed_at': wo.closed_at.isoformat() if wo.closed_at else None,
            'downtime_hours': float(wo.downtime_hours) if wo.downtime_hours else 0
        })

    return jsonify({'orders': results})


# ---------------------------------------------------------------------------------------------------------
# Mano de obra por técnico (varias personas y días por OT)
# ---------------------------------------------------------------------------------------------------------
def _local_today():
    from app.utils import localize_datetime
    try:
        return localize_datetime(datetime.utcnow()).date()
    except Exception:   # noqa: BLE001
        return datetime.utcnow().date()


def _labor_people():
    return User.query.filter(User.is_active.is_(True)).order_by(User.full_name, User.username).all()


@work_orders_bp.app_context_processor
def _labor_helpers():
    def labor_panel(order):
        from app.models.personnel import WorkOrderLabor
        from app.services.payroll import labor_conversion
        rows = WorkOrderLabor.query.filter_by(work_order_id=order.id).order_by(WorkOrderLabor.work_date, WorkOrderLabor.id).all()
        conv, note = labor_conversion(order) if rows else (None, '')
        editable = order.status not in ('closed', 'cancelled') and (
            current_user.role in ('admin', 'supervisor') or order.assigned_to_id == current_user.id)
        return {'rows': rows, 'total': sum(float(r.hours or 0) for r in rows), 'cost': conv, 'note': note, 'editable': editable,
                'people': _labor_people() if editable else [], 'today': _local_today()}
    return {'labor_panel': labor_panel}


@work_orders_bp.route('/<int:id>/mano-de-obra', methods=['POST'])
@login_required
def labor_add(id):
    from app.models.personnel import WorkOrderLabor
    order = WorkOrder.query.get_or_404(id)
    if order.status in ('closed', 'cancelled') or not (current_user.role in ('admin', 'supervisor') or order.assigned_to_id == current_user.id):
        flash('No puedes registrar horas en esta orden.', 'warning')
        return redirect(url_for('work_orders.view_order', id=id))
    try:
        hours = float((request.form.get('labor_entry_hours') or '').replace(',', ''))
    except ValueError:
        hours = 0
    user_id = request.form.get('labor_user_id', type=int) or current_user.id
    try:
        work_date = datetime.strptime(request.form.get('labor_date') or '', '%Y-%m-%d').date()
    except ValueError:
        work_date = _local_today()
    if hours <= 0 or hours > 24:
        flash('Escribe las horas trabajadas (entre 0 y 24 por renglón).', 'danger')
        return redirect(url_for('work_orders.view_order', id=id))
    if work_date > datetime.utcnow().date() + timedelta(days=1):
        flash('La fecha del trabajo no puede ser futura.', 'danger')
        return redirect(url_for('work_orders.view_order', id=id))
    db.session.add(WorkOrderLabor(work_order_id=order.id, user_id=user_id, work_date=work_date, hours=hours,
                                  overtime=request.form.get('labor_overtime') == '1',
                                  notes=(request.form.get('labor_notes') or '').strip()[:200] or None, created_by_id=current_user.id))
    db.session.commit()
    flash('Horas registradas.', 'success')
    return redirect(url_for('work_orders.view_order', id=id) + '#mano-de-obra')


@work_orders_bp.route('/mano-de-obra/<int:entry_id>/retirar', methods=['POST'])
@login_required
def labor_withdraw(entry_id):
    """Quita un renglón capturado por error (quien lo capturó o un supervisor), mientras la OT no esté cerrada."""
    from app.models.personnel import WorkOrderLabor
    entry = WorkOrderLabor.query.get_or_404(entry_id)
    order = entry.work_order
    if order.status in ('closed', 'cancelled') or not (current_user.role in ('admin', 'supervisor') or entry.created_by_id == current_user.id):
        flash('No puedes quitar ese renglón.', 'warning')
        return redirect(url_for('work_orders.view_order', id=order.id))
    from app.core.access import audit
    audit('work_orders', 'Horas retiradas', f'{order.number}: {entry.hours:g} h de {entry.user.username if entry.user else entry.user_id} ({entry.work_date})')
    db.session.delete(entry)
    db.session.commit()
    flash('Renglón de horas quitado.', 'info')
    return redirect(url_for('work_orders.view_order', id=order.id) + '#mano-de-obra')


# ---------------------------------------------------------------------------------------------------------
# Paro del equipo (inicio y fin) y costo total de la OT
# ---------------------------------------------------------------------------------------------------------
@work_orders_bp.route('/<int:id>/paro', methods=['POST'])
@login_required
def downtime_mark(id):
    """Marca cuándo el equipo dejó de operar y cuándo volvió; las horas de paro se calculan solas."""
    order = WorkOrder.query.get_or_404(id)
    if order.status in ('closed', 'cancelled'):
        flash('La orden está cerrada.', 'warning')
        return redirect(url_for('work_orders.view_order', id=id))
    action = request.form.get('paro')
    now = datetime.utcnow()
    if action == 'inicio':
        order.downtime_started_at, order.downtime_ended_at = now, None
        flash('Registrado: el equipo está detenido desde ahora.', 'warning')
    elif action == 'fin' and order.downtime_started_at:
        order.downtime_ended_at = now
        order.downtime_hours = round((now - order.downtime_started_at).total_seconds() / 3600.0, 2)
        flash(f'Registrado: el equipo vuelve a estar disponible. Paro de {order.downtime_hours:g} h.', 'success')
    db.session.commit()
    return redirect(url_for('work_orders.view_order', id=id) + '#costo-ot')


@work_orders_bp.route('/<int:id>/finding', methods=['POST'])
@login_required
def create_finding_order(id):
    """Falla encontrada durante esta OT (típicamente un preventivo): abre una OT correctiva ligada a ella."""
    from app.core.access import can
    from app.services.linked_orders import LinkError, order_from_finding
    origin = WorkOrder.query.get_or_404(id)
    if not can(current_user, 'work_orders', 'crear'):
        flash('Tu perfil no puede crear órdenes de trabajo.', 'danger')
        return redirect(url_for('work_orders.view_order', id=id))
    try:
        order = order_from_finding(origin, current_user, request.form.get('finding_description'),
                                   request.form.get('finding_priority') or None)
    except LinkError as exc:
        db.session.rollback()
        flash(str(exc), 'warning')
        return redirect(url_for('work_orders.view_order', id=id) + '#hallazgo')
    flash(f'Se abrió la OT correctiva {order.number}, ligada a {origin.number}.', 'success')
    return redirect(url_for('work_orders.view_order', id=order.id))


@work_orders_bp.app_context_processor
def _cost_helpers():
    def order_cost_panel(order):
        """Costo de la OT por rubro (mismo cálculo que los reportes) más el uso de herramientas."""
        try:
            from app.services.costs import RUBROS, order_cost
            cost = order_cost(order)
        except Exception:   # noqa: BLE001
            return None
        tools_total, tool_lines = 0.0, []
        try:
            from app.blueprints.tools.models import ToolUsage, tool_economics
            for u in ToolUsage.query.filter_by(work_order_id=order.id).all():
                eco = tool_economics(u.tool)
                if eco['per_use']:
                    tools_total += eco['per_use'] * (u.quantity or 1)
                    tool_lines.append((u.tool, eco['per_use'] * (u.quantity or 1)))
        except Exception:   # noqa: BLE001
            pass
        rows = [(RUBROS[k], cost.totals[k]) for k in RUBROS]
        total = float(cost.total.amount) + tools_total
        return {'rows': rows, 'tools': tools_total, 'tool_lines': tool_lines, 'total': total, 'currency': cost.currency,
                'missing': cost.total.missing, 'lines': cost.lines}
    return {'order_cost_panel': order_cost_panel}
