from app.blueprints.preventive import preventive_bp
from flask import render_template, flash, redirect, url_for, request, jsonify, current_app
from flask_login import login_required, current_user
from app import db
from app.models.frequency_group import FrequencyGroup
from app.models.preventive_schedule import PreventiveSchedule
from app.models.work_order import WorkOrder
from app.models.equipment import Equipment
from app.models.user import User
from app.models.setting import Setting
from app.services import schedule_service
from collections import Counter
from datetime import datetime
import logging
from app.utils import format_date

logger = logging.getLogger(__name__)


# ============================================================
# DASHBOARD Y TAREAS (un registro por equipo)
# ============================================================

@preventive_bp.route('/')
@login_required
def dashboard():
    """Actividades preventivas por equipo: cada equipo tiene su propio programa."""
    schedule_service.sync_all_groups()
    tasks = []
    for schedule in schedule_service.visible_schedules(current_user):
        days_left, status_class, status_text = schedule_service.status_for(schedule)
        tasks.append({
            'group': schedule.group,
            'equipment': schedule.equipment,
            'schedule': schedule,
            'last_execution_date': schedule.last_execution_date,
            'days_left': days_left,
            'next_date': schedule.next_due_date,
            'status_class': status_class,
            'status_text': status_text,
        })
    tasks.sort(key=lambda t: ((t['group'].name or '').lower(), t['group'].id, t['next_date']))   # agrupado por gama
    per_group = {}
    for t in tasks:
        info = per_group.setdefault(t['group'].id, {'equipos': 0, 'vencidos': 0})
        info['equipos'] += 1
        info['vencidos'] += 1 if t['days_left'] < 0 else 0
    return render_template('preventive/dashboard.html', tasks=tasks, per_group=per_group,
                           _timestamp=datetime.utcnow().timestamp())


@preventive_bp.route('/tasks')
@login_required
def tasks():
    """Lista todas las tareas preventivas programadas (por equipo)."""
    schedule_service.sync_all_groups()
    return render_template('preventive/tasks.html', tasks=schedule_service.visible_schedules(current_user))


# ============================================================
# EJECUCIÓN DE UN GRUPO EN UN EQUIPO
# ============================================================

def _next_preventive_number():
    """Serie de folios de órdenes preventivas: PRE-2026-0001."""
    from app.utils.work_order_utils import generate_work_order_number
    return generate_work_order_number(kind='PRE')


def _save_measure_photos(work_order, activities, completed_ids):
    from app.models.attachment import Attachment
    from app.services.common import UploadError, save_upload
    for act in activities:
        photo = request.files.get(f'photo_{act.id}')
        if str(act.id) not in completed_ids or not (photo and photo.filename):
            continue
        try:
            info = save_upload(photo, 'work_orders', str(work_order.id), allowed={'jpg', 'jpeg', 'png', 'webp', 'heic', 'gif', 'bmp'})
        except UploadError as exc:
            flash(f'La foto de «{act.name}» no se guardó: {exc}', 'warning')
            continue
        db.session.add(Attachment(work_order_id=work_order.id, filename=info['stored_name'], original_filename=info['original_name'],
                                  file_path=info['relative_path'], file_size=info['size'], file_type=info['mime'],
                                  description=f'Foto de medición: {act.name}'[:200], uploaded_by_id=current_user.id))


def _ppe_for(group, equipment, activities):
    """EPP exigido para ejecutar la gama en el equipo (sin repetir)."""
    try:
        from app.models.ppe import required_for
    except Exception:   # noqa: BLE001
        return []
    seen = {}
    for item in required_for(equipment=equipment, group=group, user=current_user):
        seen[item.id] = item
    for act in activities:
        for item in required_for(activity=act):
            seen[item.id] = item
    return list(seen.values())


@preventive_bp.route('/execute-group/<int:group_id>/<int:equipment_id>', methods=['GET', 'POST'])
@login_required
def execute_group_for_equipment(group_id, equipment_id):
    from app.blueprints.qr.services import presence_redirect
    from app.blueprints.safety import services as safety
    from app.blueprints.tools import services as tools_service
    from app.blueprints.consumables import services as consumption

    group = FrequencyGroup.query.get_or_404(group_id)
    equipment = Equipment.query.get_or_404(equipment_id)

    if equipment not in group.equipments:
        flash('Este equipo no está asociado a este grupo.', 'danger')
        return redirect(url_for('preventive.tasks'))

    if not schedule_service.user_can_see(group, current_user):
        flash('No tienes permiso para ejecutar este grupo.', 'danger')
        return redirect(url_for('preventive.tasks'))

    # Llave de ejecución: presencia física comprobada por QR (si está activada)
    qr_redirect = presence_redirect(equipment, next_url=request.url)
    if qr_redirect:
        return qr_redirect

    activities = [act for act in group.activities if act.is_active]
    procedures = safety.procedures_for_group(group, activities, equipment)
    context_key = safety.preventive_key(group.id, equipment.id)
    lockout = safety.open_lockout('preventive', context_key, current_user.id) if procedures else None

    # Seguridad: LOTO aplicado con evidencia antes de iniciar
    if procedures and not lockout:
        flash('Antes de iniciar debes aplicar el procedimiento de seguridad (bloqueo/etiquetado) con evidencia.', 'warning')
        return redirect(url_for('safety.lockout_start', context_type='preventive', context_key=context_key,
                                next=request.url))

    schedule = schedule_service.get_schedule(group, equipment.id)
    db.session.commit()
    from app.services import units as units_svc

    if request.method == 'GET':
        from app.blueprints.spare_parts.models import InventoryStock, SparePart

        spare_part_ids = {link.spare_part_id for act in activities for link in act.spare_parts_links}
        stock_data = {}
        for sp_id in spare_part_ids:
            part = db.session.get(SparePart, sp_id)
            stocks = InventoryStock.query.filter_by(spare_part_id=sp_id).all()
            stock_data[sp_id] = {
                'current_stock': sum(float(s.current_stock or 0) for s in stocks),
                'is_active': part.is_active if part else False,
                'unit': part.unit if part else 'pieza',
                'name': part.name if part else 'Desconocido',
                'code': part.code if part else ''
            }

        return render_template('preventive/checklist.html',
                               group=group,
                               equipment=equipment,
                               activities=activities,
                               stock_data=stock_data,
                               schedule=schedule,
                               required_tools=tools_service.tools_for_activities(activities),
                               required_ppe=_ppe_for(group, equipment, activities),
                               lockout=lockout,
                               procedures=procedures,
                               photo_rules={a.id: units_svc.photo_required(a) for a in activities})

    # =========================
    # POST: procesar checklist
    # =========================
    completed_ids = request.form.getlist('completed_activities')
    general_notes = request.form.get('general_notes', '')
    try:
        total_duration_seconds = int(request.form.get('total_duration', 0) or 0)
    except ValueError:
        total_duration_seconds = 0

    # Seguridad: evidencia de retiro de candados obligatoria
    if lockout:
        missing = safety.release_requirements_missing(lockout, request.files)
        if missing:
            flash(missing, 'danger')
            return redirect(request.url)

    # EPP: quien ejecuta confirma que cuenta con cada elemento exigido (equipo, gama, actividades y su perfil)
    missing_ppe = [p.name for p in _ppe_for(group, equipment, activities) if request.form.get(f'ppe_ok_{p.id}') != '1']
    if missing_ppe:
        flash('Confirma que cuentas con el equipo de protección personal: ' + ', '.join(missing_ppe) + '.', 'danger')
        return redirect(request.url)

    # Mediciones: valor obligatorio y, si la regla está activa, foto del instrumento
    measure_errors = []
    for act in activities:
        if str(act.id) not in completed_ids or act.measure_unit is None:
            continue
        if act.measure_points:
            empty = [p.label for p in act.measure_points if not (request.form.get(f'point_{act.id}_{p.id}') or '').strip()]
            if empty:
                measure_errors.append(f'«{act.name}»: falta la lectura de {", ".join(empty)}')
        elif not request.form.get(f'measurement_{act.id}', '').strip():
            measure_errors.append(f'«{act.name}»: falta el valor medido')
        photo = request.files.get(f'photo_{act.id}')
        if units_svc.photo_required(act) and not (photo and photo.filename):
            measure_errors.append(f'«{act.name}»: falta la foto de la medición')
    if measure_errors:
        flash('No se puede terminar: ' + '; '.join(measure_errors) + '.', 'danger')
        return redirect(request.url)

    measurements = {}
    for act in activities:
        act_id = str(act.id)
        try:
            duration_seconds = int(request.form.get(f'duration_{act.id}', 0) or 0)
        except ValueError:
            duration_seconds = 0
        measurements[act_id] = {
            'name': act.name,
            'completed': act_id in completed_ids,
            'duration_seconds': duration_seconds,
            'measured_value': request.form.get(f'measurement_{act.id}', '').strip(),
            'unit': request.form.get(f'unit_{act.id}', '').strip()
        }
        if act.measure_unit is not None and act.measure_points:
            points = []
            for p in act.measure_points:
                value = (request.form.get(f'point_{act.id}_{p.id}') or '').strip()
                lo = p.min_value if p.min_value is not None else act.measure_min
                hi = p.max_value if p.max_value is not None else act.measure_max
                try:
                    v = float(value.replace(',', '.'))
                    bad = (lo is not None and v < lo) or (hi is not None and v > hi)
                except ValueError:
                    bad = False
                points.append({'label': p.label, 'value': value, 'min': lo, 'max': hi, 'out_of_range': bad})
            measurements[act_id]['points'] = points
            measurements[act_id]['measured_value'] = '; '.join(f"{x['label']}: {x['value']}" for x in points if x['value'])
            measurements[act_id]['out_of_range'] = any(x['out_of_range'] for x in points)
        elif act.measure_unit is not None and measurements[act_id]['measured_value']:
            measurements[act_id]['out_of_range'] = bool(units_svc.out_of_range(act, measurements[act_id]['measured_value']))

    # Refacciones / consumibles requeridos (sólo actividades completadas)
    from app.blueprints.spare_parts.services import check_stock_availability
    from app.blueprints.spare_parts.models import SparePart

    completed_acts = [act for act in activities if str(act.id) in completed_ids]
    required_parts = {}
    for act in completed_acts:
        for asp in act.spare_parts_links:
            qty_key = f'consumed_qty_{asp.spare_part_id}'
            if qty_key in request.form and asp.spare_part_id not in required_parts:
                try:
                    qty = float(request.form.get(qty_key, 0) or 0)
                except ValueError:
                    flash('Cantidad inválida para la refacción', 'danger')
                    return redirect(request.url)
                if qty > 0:
                    required_parts[asp.spare_part_id] = qty

    insufficient = []
    for part_id, total_qty in required_parts.items():
        part = db.session.get(SparePart, part_id)
        if not part or not part.is_active:
            insufficient.append(f"Refacción {part.code if part else 'ID ' + str(part_id)} está inactiva o no existe")
        else:
            available, current = check_stock_availability(part_id, total_qty)
            if not available:
                insufficient.append(f"{part.code} - requiere {total_qty}, disponible {current}")
    from app.core.settings_schema import cfg
    if insufficient and cfg('inventory.block_insufficient_stock'):
        flash(f"No se puede completar el mantenimiento: {', '.join(insufficient)}", 'danger')
        return redirect(request.url)
    if insufficient:
        flash(f"Atención, existencia insuficiente: {', '.join(insufficient)}", 'warning')
    if cfg('tools.require_confirmation'):
        missing_tools = [t for t in request.form.getlist('required_tool_ids') if request.form.get(f'tool_ok_{t}') != '1']
        if missing_tools:
            flash('Confirma que cuentas con todas las herramientas requeridas antes de finalizar.', 'danger')
            return redirect(request.url)

    measurements['_metadata'] = {
        'group_name': group.name,
        'freq_value': group.freq_value,
        'freq_type': group.freq_type,
        'freq_display': group.frequency_suggested,
        'scheduled_date': format_date(schedule.next_due_date) if schedule.next_due_date else 'N/A',
        'total_duration_seconds': total_duration_seconds,
        'total_duration_minutes': round(total_duration_seconds / 60, 2) if total_duration_seconds > 0 else 0
    }

    completed_names = [act.name for act in completed_acts]
    description = (
        f"Mantenimiento preventivo programado - Grupo: {group.name}\n"
        f"Equipo: {equipment.code} - {equipment.name}\n"
        f"Ejecutado por: {current_user.username}\n\n"
        f"Actividades realizadas: {', '.join(completed_names) if completed_names else 'Ninguna'}\n"
        f"Observaciones: {general_notes}\n"
        f"Tiempo total: {total_duration_seconds // 60} minutos"
    )

    now = datetime.utcnow()
    work_order = WorkOrder(
        number=_next_preventive_number(),
        equipment_id=equipment.id,
        problem_description=description,
        created_by_id=current_user.id,
        assigned_to_id=current_user.id,
        status='completed',
        needs_equipment_registration=False,
        work_type='preventive',
        preventive_schedule_id=schedule.id,
        measurements=measurements,
        start_date=now,
        completion_date=now,
        closed_by_id=current_user.id,
        closed_at=now,
        resolution_summary=general_notes,
        estimated_hours=round(group.estimated_minutes / 60.0, 2) if group.estimated_minutes else None,
    )
    from app.services.folios import insert_with_folio
    insert_with_folio(work_order, 'number', _next_preventive_number)

    from app.models.preventive_execution_log import PreventiveExecutionLog
    log = PreventiveExecutionLog(
        group_id=group.id,
        equipment_id=equipment.id,
        executed_at=now,
        executed_by_id=current_user.id,
        work_order_id=work_order.id,
        notes=general_notes,
        duration_minutes=total_duration_seconds // 60,
        completed_activities=len(completed_acts),
        total_activities=len(activities)
    )
    db.session.add(log)
    db.session.flush()

    # Sólo se reprograma el equipo ejecutado (no el resto del grupo)
    schedule_service.register_execution(schedule, current_user.id, executed_at=now, notes=general_notes)
    db.session.commit()

    # Consumo de refacciones + detalle por actividad para reportes
    for part_id, total_qty in required_parts.items():
        consumption.consume_from_any(part_id, total_qty, f"Preventivo {group.name} / {equipment.code}",
                                     current_user.id, preventive_execution_log_id=log.id)
        consumption.record_distributed(part_id, total_qty, completed_acts, current_user.id,
                                       execution_log_id=log.id, work_order_id=work_order.id,
                                       equipment_id=equipment.id)

    # Fotos de las mediciones: quedan como adjuntos de la orden
    _save_measure_photos(work_order, activities, completed_ids)

    # Herramientas confirmadas por el técnico
    tools_service.record_usage_from_form(request.form, current_user.id, work_order_id=work_order.id,
                                         execution_log_id=log.id)

    # Liberación LOTO con evidencia
    if lockout:
        safety.release_lockout(lockout, request.files, current_user.id, request.form.get('release_notes'),
                               work_order_id=work_order.id)

    db.session.commit()

    # PDF
    from app.services.pdf_generator import generate_work_order_pdf
    from app.models.work_order_report import WorkOrderReport
    pdf_info = None
    try:
        pdf_info = generate_work_order_pdf(work_order)
        db.session.add(WorkOrderReport(
            work_order_id=work_order.id,
            file_path=pdf_info['file_path'],
            filename=pdf_info['filename'],
            file_size=pdf_info['file_size']
        ))
        db.session.commit()
        flash('Mantenimiento preventivo completado y PDF generado correctamente.', 'success')
    except Exception as e:
        db.session.rollback()
        current_app.logger.exception(f"Error generando PDF para OT {work_order.id}")
        flash(f'Mantenimiento completado pero hubo un error al generar el PDF: {str(e)}', 'warning')

    # Notificaciones
    from app.services.common import notify_roles, rule_roles
    roles = rule_roles('preventive_executed', '')
    if roles:
        notify_roles(roles, "✅ Mantenimiento preventivo completado",
                     f"Se completó '{group.name}' en el equipo {equipment.code}. OT: {work_order.number}",
                     'preventive_executed', related_id=work_order.id, endpoint='work_orders.view_order',
                     id=work_order.id)

    if __import__('app.services.mailer', fromlist=['x']).mail_enabled() and pdf_info:
        from app.email_dispatcher import send_preventive_completed_email
        try:
            if not send_preventive_completed_email(work_order, pdf_info['absolute_path']):
                flash('Mantenimiento completado, pero no se pudo enviar el correo (conexión o límite diario).',
                      'warning')
        except Exception as e:
            flash(f'Mantenimiento completado pero hubo un error al enviar el correo: {str(e)}', 'warning')

    return redirect(url_for('work_orders.view_order', id=work_order.id))


@preventive_bp.route('/postpone/<int:schedule_id>', methods=['POST'])
@login_required
def postpone(schedule_id):
    schedule = PreventiveSchedule.query.get_or_404(schedule_id)
    if not schedule_service.user_can_see(schedule.group, current_user):
        flash('No tienes permiso para reprogramar este mantenimiento.', 'danger')
        return redirect(url_for('preventive.dashboard'))
    from app.core.settings_schema import cfg
    if current_user.role not in ('admin', 'supervisor') and not cfg('preventive.allow_tech_postpone'):
        flash('Tu perfil no puede posponer mantenimientos; solicita a un supervisor.', 'warning')
        return redirect(url_for('preventive.dashboard'))
    try:
        days = int(request.form.get('days', 7))
    except ValueError:
        days = 7
    reason = (request.form.get('reason') or '').strip()
    if abs(days) > cfg('preventive.max_postpone_days'):
        flash(f"No se puede reprogramar más de {cfg('preventive.max_postpone_days')} días.", 'danger')
        return redirect(url_for('preventive.dashboard'))
    if cfg('preventive.require_reason') and not reason:
        flash('Indica el motivo de la reprogramación.', 'danger')
        return redirect(url_for('preventive.dashboard'))

    if schedule_service.reschedule(schedule, current_user.id, shift_days=days, reason=reason):
        db.session.commit()
        flash(f'Actividad reprogramada para {format_date(schedule.next_due_date)}', 'info')
        schedule_service.notify_rescheduled([schedule], reason, actor_id=current_user.id)
    return redirect(url_for('preventive.dashboard'))


@preventive_bp.route('/api/stats')
@login_required
def api_stats():
    counts = Counter(s.next_due_date.strftime('%Y-%m') for s in schedule_service.active_schedules_query().all())
    return jsonify({'monthly': [{'month': m, 'count': c} for m, c in sorted(counts.items())]})


@preventive_bp.route('/calendar')
@login_required
def calendar():
    groups = FrequencyGroup.query.filter_by(is_active=True).all()
    equipments = Equipment.query.order_by(Equipment.name).all()
    return render_template('preventive/calendar.html', groups=groups, equipments=equipments)


@preventive_bp.route('/calendar/events')
@login_required
def calendar_events():
    start_str = request.args.get('start')
    end_str = request.args.get('end')
    if not start_str or not end_str:
        return jsonify([])

    start_date = datetime.fromisoformat(start_str[:19]).date()
    end_date = datetime.fromisoformat(end_str[:19]).date()

    equipment_id = request.args.get('equipment_id', type=int)
    responsible = request.args.get('responsible')
    freq_type = request.args.get('freq_type')
    status_filter = request.args.get('status')

    events = []
    for schedule in schedule_service.visible_schedules(current_user):
        group, equipment = schedule.group, schedule.equipment
        next_date = schedule.next_due_date
        if not (start_date <= next_date.date() <= end_date):
            continue
        if equipment_id and equipment.id != equipment_id:
            continue
        if responsible and group.responsible_role != responsible:
            continue
        if freq_type and group.freq_type != freq_type:
            continue

        days_left, _, status_text = schedule_service.status_for(schedule)
        if status_filter == 'overdue' and days_left >= 0:
            continue
        if status_filter == 'due_soon' and (days_left < 0 or days_left > group.tolerance_days):
            continue
        if status_filter == 'ok' and days_left <= group.tolerance_days:
            continue

        if days_left < 0:
            color, text_color = '#dc3545', 'white'
        elif days_left <= group.tolerance_days:
            color, text_color = '#ffc107', 'black'
        else:
            color, text_color = '#28a745', 'white'

        events.append({
            'id': f"{group.id}_{equipment.id}",
            'title': f"{group.name} - {equipment.code}",
            'start': next_date.isoformat(),
            'allDay': True,
            'color': color,
            'textColor': text_color,
            'extendedProps': {
                'group_id': group.id,
                'equipment_id': equipment.id,
                'schedule_id': schedule.id,
                'group_name': group.name,
                'equipment_name': equipment.name,
                'equipment_code': equipment.code,
                'responsible_role': group.responsible_role_es,
                'frequency': group.frequency_suggested,
                'days_left': days_left,
                'status': status_text,
            }
        })
    return jsonify(events)


@preventive_bp.route('/get-schedule-id')
@login_required
def get_schedule_id():
    group_id = request.args.get('group_id', type=int)
    equipment_id = request.args.get('equipment_id', type=int)
    if not group_id:
        return jsonify({'error': 'group_id required'}), 400
    group = FrequencyGroup.query.get_or_404(group_id)
    if equipment_id:
        schedule = schedule_service.get_schedule(group, equipment_id)
        db.session.commit()
    else:
        schedule = schedule_service.active_schedules_query().filter(
            PreventiveSchedule.group_id == group_id).order_by(PreventiveSchedule.next_due_date).first()
    return jsonify({'schedule_id': schedule.id if schedule else None})
