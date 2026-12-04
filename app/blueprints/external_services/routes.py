# app/blueprints/external_services/routes.py

from flask import render_template, redirect, url_for, flash, request, send_file
from flask_login import login_required, current_user
from app import db
from . import external_services_bp
from .forms import ExternalServiceForm, DocumentUploadForm
from .models import ExternalService, ExternalServiceDocument, ExternalServiceHistory
from .services import (
    create_external_service, update_external_service, finalize_service,
    save_document, generate_service_pdf, delete_external_service,
    restore_external_service, log_history
)
from app.utils import format_datetime, format_date
import os
from flask import current_app, send_from_directory
from app.models.work_order import WorkOrder
from app.models.equipment import Equipment
from datetime import datetime
from app.storage import static_path


@external_services_bp.route('/')
@login_required
def list_services():
    page = request.args.get('page', 1, type=int)
    per_page = 20
    show_deleted = request.args.get('deleted', 'false').lower() == 'true'

    query = ExternalService.query
    if show_deleted:
        query = query.filter_by(is_deleted=True)
    else:
        query = query.filter_by(is_deleted=False)

    status_filter = request.args.get('status')
    if status_filter in ['en_proceso', 'finalizado']:
        query = query.filter_by(status=status_filter)

    pagination = query.order_by(ExternalService.created_at.desc()).paginate(page=page, per_page=per_page)
    services = pagination.items

    return render_template('external_services/list.html',
                           services=services,
                           pagination=pagination,
                           status_filter=status_filter,
                           show_deleted=show_deleted)


@external_services_bp.route('/create', methods=['GET', 'POST'])
@login_required
def create():
    form = ExternalServiceForm()
    form._service_id = None
    code, code_error = None, None
    if request.method == 'POST':
        from app.core.record_codes import take
        code, code_error = take('external_service', request.form)
        if code_error:
            flash(code_error, 'danger')

    if not code_error and form.validate_on_submit():
        # 🔥 Convertir existing_order_id a int si no está vacío
        existing_order_id = None
        if form.existing_order_id.data and form.existing_order_id.data != '':
            try:
                existing_order_id = int(form.existing_order_id.data)
            except ValueError:
                existing_order_id = None

        data = {
            'code': code,
            'title': form.title.data,
            'description': form.description.data,
            'provider_name': form.provider_name.data,
            'provider_contact': form.provider_contact.data,
            'cost': form.cost.data,
            'currency_code': form.currency_code.data,
            'start_date': form.start_date.data,
            'end_date': form.end_date.data,
            'equipment_id': form.equipment_id.data,
            'affects_ram': form.affects_ram.data,
            'link_to_existing_order': form.link_to_existing_order.data,
            'existing_order_id': existing_order_id,
            'generate_new_order_on_completion': form.generate_new_order_on_completion.data,
            'force_close_order': form.force_close_order.data
        }

        service = create_external_service(data)
        _workflow_check(service)

        # Si se vinculó a una OT existente, guardar la relación
        if form.link_to_existing_order.data and existing_order_id:
            work_order = WorkOrder.query.get(existing_order_id)
            if work_order:
                service.work_order_id = work_order.id
                service.work_order_generated = False

                if work_order.status in ['open', 'assigned', 'in_progress']:
                    work_order.status = 'closed'
                    work_order.closed_at = datetime.utcnow()
                    work_order.closed_by_id = current_user.id
                    note = f"Cerrada por servicio externo: {service.title} (ID {service.id})"
                    if work_order.resolution_summary:
                        work_order.resolution_summary += f"\n\n{note}"
                    else:
                        work_order.resolution_summary = note
                elif work_order.status == 'completed' and form.force_close_order.data:
                    work_order.status = 'closed'
                    work_order.closed_at = datetime.utcnow()
                    work_order.closed_by_id = current_user.id
                    note = f"Forzada a cerrar por servicio externo: {service.title} (ID {service.id})"
                    if work_order.resolution_summary:
                        work_order.resolution_summary += f"\n\n{note}"
                    else:
                        work_order.resolution_summary = note

                db.session.commit()
                flash(f'Servicio vinculado a la OT {work_order.number}.', 'info')

        flash(f'Servicio externo {service.code} creado exitosamente.', 'success')
        _warn_missing_rate(service)
        return redirect(url_for('external_services.view_service', id=service.id))

    return render_template('external_services/create.html', form=form)


@external_services_bp.route('/<int:id>')
@login_required
def view_service(id):
    service = ExternalService.query.get_or_404(id)
    if service.is_deleted:
        flash('Este servicio ha sido eliminado.', 'warning')
    doc_form = DocumentUploadForm()
    history = service.history_entries.order_by(ExternalServiceHistory.created_at.desc()).limit(50).all()
    return render_template('external_services/view.html',
                           service=service,
                           doc_form=doc_form,
                           history=history)


@external_services_bp.route('/<int:id>/edit', methods=['GET', 'POST'])
@login_required
def edit_service(id):
    service = ExternalService.query.get_or_404(id)
    if service.is_deleted:
        flash('No se puede editar un servicio eliminado.', 'danger')
        return redirect(url_for('external_services.view_service', id=id))
    if service.status == 'finalizado':
        flash('No se puede editar un servicio finalizado.', 'warning')
        return redirect(url_for('external_services.view_service', id=id))

    form = ExternalServiceForm(obj=service)
    form._service_id = service.id
    if service.work_order_id:
        form.link_to_existing_order.data = True
        form.existing_order_id.data = str(service.work_order_id)

    if form.validate_on_submit():
        # 🔥 Convertir existing_order_id a int si no está vacío
        existing_order_id = None
        if form.existing_order_id.data and form.existing_order_id.data != '':
            try:
                existing_order_id = int(form.existing_order_id.data)
            except ValueError:
                existing_order_id = None

        data = {
            'title': form.title.data,
            'description': form.description.data,
            'provider_name': form.provider_name.data,
            'provider_contact': form.provider_contact.data,
            'cost': form.cost.data,
            'currency_code': form.currency_code.data,
            'start_date': form.start_date.data,
            'end_date': form.end_date.data,
            'equipment_id': form.equipment_id.data,
            'affects_ram': form.affects_ram.data,
            'link_to_existing_order': form.link_to_existing_order.data,
            'existing_order_id': existing_order_id,
            'generate_new_order_on_completion': form.generate_new_order_on_completion.data,
            'force_close_order': form.force_close_order.data
        }

        new_work_order_id = existing_order_id

        if service.work_order_id and not new_work_order_id:
            service.work_order_id = None
            service.work_order_generated = False
            flash('Se ha desvinculado la OT del servicio.', 'info')

        elif new_work_order_id and new_work_order_id != service.work_order_id:
            work_order = WorkOrder.query.get(new_work_order_id)
            if work_order:
                service.work_order_id = work_order.id
                service.work_order_generated = False

                if work_order.status in ['open', 'assigned', 'in_progress']:
                    work_order.status = 'closed'
                    work_order.closed_at = datetime.utcnow()
                    work_order.closed_by_id = current_user.id
                    note = f"Cerrada por servicio externo: {service.title} (ID {service.id})"
                    if work_order.resolution_summary:
                        work_order.resolution_summary += f"\n\n{note}"
                    else:
                        work_order.resolution_summary = note
                elif work_order.status == 'completed' and form.force_close_order.data:
                    work_order.status = 'closed'
                    work_order.closed_at = datetime.utcnow()
                    work_order.closed_by_id = current_user.id
                    note = f"Forzada a cerrar por servicio externo: {service.title} (ID {service.id})"
                    if work_order.resolution_summary:
                        work_order.resolution_summary += f"\n\n{note}"
                    else:
                        work_order.resolution_summary = note
                db.session.commit()
                flash(f'Servicio vinculado a la OT {work_order.number}.', 'info')

        update_external_service(service, data)
        _workflow_check(service)
        flash('Servicio actualizado correctamente.', 'success')
        _warn_missing_rate(service)
        return redirect(url_for('external_services.view_service', id=id))

    return render_template('external_services/edit.html',
                           form=form,
                           service=service,
                           current_work_order=service.work_order)


# ============================================================
# 🔥 FINALIZE - MODIFICADO (PASO 2)
# ============================================================

@external_services_bp.route('/<int:id>/finalize', methods=['GET', 'POST'])
@login_required
def finalize(id):
    service = ExternalService.query.get_or_404(id)
    if service.is_deleted:
        flash('No se puede finalizar un servicio eliminado.', 'danger')
        return redirect(url_for('external_services.list_services'))
    if service.status == 'finalizado':
        flash('El servicio ya estaba finalizado.', 'info')
        return redirect(url_for('external_services.view_service', id=id))
    from app.blueprints.workflows.engine import can_proceed
    if not can_proceed('external_service', service):
        flash('El servicio tiene una aprobación pendiente o rechazada: no puede finalizarse hasta ser aprobado.',
              'warning')
        return redirect(url_for('external_services.view_service', id=id))

    if request.method == 'GET':
        # 🔥 CAMBIADO: Obtener lista de equipos para el filtro del modal
        equipments = Equipment.query.filter_by(status='Operativo').order_by(Equipment.code).all()
        return render_template('external_services/finalize.html',
                               service=service,
                               equipments=equipments)

    # POST: procesar finalización
    action = request.form.get('order_action')
    existing_order_id = request.form.get('existing_order_id', type=int)
    force_close = request.form.get('force_close', 'false') == 'true'

    if action == 'link_existing':
        if not existing_order_id:
            flash('Debes seleccionar una OT existente para vincular.', 'danger')
            return redirect(url_for('external_services.finalize', id=id))

        work_order = WorkOrder.query.get(existing_order_id)
        if not work_order:
            flash('La OT seleccionada no existe.', 'danger')
            return redirect(url_for('external_services.finalize', id=id))

        # 🔥 NUEVO COMPORTAMIENTO: si la OT está cerrada y force_close está activo, actualizar closed_at
        if work_order.status == 'closed' and force_close:
            work_order.closed_at = datetime.utcnow()
            work_order.resolution_summary = (work_order.resolution_summary or '') + \
                                            f"\n[{datetime.utcnow().strftime('%Y-%m-%d %H:%M')}] Fecha de cierre actualizada por vinculación con servicio externo {service.code}"
            flash(f'OT {work_order.number} ya estaba cerrada, pero se actualizó la fecha de cierre a hoy.', 'info')

        # Si la OT no está cerrada, cerrarla
        if work_order.status != 'closed':
            work_order.status = 'closed'
            work_order.closed_at = datetime.utcnow()
            work_order.closed_by_id = current_user.id
            note = f"Cerrada por servicio externo: {service.title} (ID {service.id})"
            if work_order.resolution_summary:
                work_order.resolution_summary += f"\n\n{note}"
            else:
                work_order.resolution_summary = note
            flash(f'OT {work_order.number} vinculada y cerrada correctamente.', 'success')
        else:
            flash(f'OT {work_order.number} ya estaba cerrada. Se mantiene.', 'info')

        service.work_order_id = work_order.id
        service.work_order_generated = False

    else:  # generate_new
        if not service.equipment_id:
            flash('No se puede generar una OT sin equipo asociado.', 'warning')
            return redirect(url_for('external_services.finalize', id=id))
        if not service.affects_ram:
            flash('Para generar una OT automática, el servicio debe afectar RAM.', 'warning')
            return redirect(url_for('external_services.finalize', id=id))

        service = finalize_service(service)
        if service.work_order_id:
            flash(f'Se ha generado una Orden de Trabajo correctiva (#{service.work_order.number}) vinculada.',
                  'success')
        else:
            flash('No se pudo generar la OT automáticamente.', 'warning')

    service.status = 'finalizado'
    if not service.end_date:
        service.end_date = datetime.utcnow().date()
    db.session.commit()

    flash(f'Servicio {service.code} finalizado.', 'success')
    return redirect(url_for('external_services.view_service', id=service.id))


@external_services_bp.route('/<int:id>/delete', methods=['GET', 'POST'])
@login_required
def delete(id):
    service = ExternalService.query.get_or_404(id)
    if service.is_deleted:
        flash('Este servicio ya está eliminado.', 'warning')
        return redirect(url_for('external_services.list_services'))

    if current_user.role != 'admin' and service.created_by_id != current_user.id:
        flash('No tienes permiso para eliminar este servicio.', 'danger')
        return redirect(url_for('external_services.view_service', id=id))

    if request.method == 'GET':
        return render_template('external_services/delete_options.html', service=service)

    ot_action = request.form.get('ot_action')
    if service.work_order_id and not ot_action:
        flash('Debes seleccionar una opción para manejar la OT asociada.', 'danger')
        return redirect(url_for('external_services.delete', id=id))

    cancel_ot = (ot_action == 'cancel_ot')
    disconnect_ot = (ot_action == 'disconnect_ot')

    success, message, impact = delete_external_service(service, cancel_ot, disconnect_ot)

    if success:
        flash(message, 'success')
        if impact and impact['has_work_order']:
            flash(f"📊 Impacto: {impact['ram_impact']}", 'info')
        return redirect(url_for('external_services.list_services'))
    else:
        flash(message, 'danger')
        return redirect(url_for('external_services.view_service', id=id))


@external_services_bp.route('/<int:id>/restore', methods=['GET', 'POST'])
@login_required
def restore(id):
    service = ExternalService.query.get_or_404(id)
    if not service.is_deleted:
        flash('Este servicio no está eliminado.', 'warning')
        return redirect(url_for('external_services.view_service', id=id))

    if current_user.role != 'admin' and service.created_by_id != current_user.id:
        flash('No tienes permiso para restaurar este servicio.', 'danger')
        return redirect(url_for('external_services.view_service', id=id))

    work_order = None
    if service.work_order_id:
        work_order = WorkOrder.query.get(service.work_order_id)

    if request.method == 'GET':
        return render_template('external_services/restore_options.html',
                               service=service,
                               work_order=work_order)

    ot_action = request.form.get('ot_action', 'keep_cancelled')

    from .services import restore_external_service
    success, message, impact = restore_external_service(service, ot_action)

    if success:
        flash(message, 'success')
        if impact and impact.get('ram_impact'):
            flash(f"📊 Impacto: {impact['ram_impact']}", 'info')
        return redirect(url_for('external_services.list_services'))
    else:
        flash(message, 'danger')
        return redirect(url_for('external_services.view_service', id=id))


@external_services_bp.route('/<int:id>/upload', methods=['POST'])
@login_required
def upload_document(id):
    service = ExternalService.query.get_or_404(id)
    if service.is_deleted:
        flash('No se pueden subir documentos a un servicio eliminado.', 'danger')
        return redirect(url_for('external_services.view_service', id=id))

    form = DocumentUploadForm()
    if form.validate_on_submit():
        if 'document_file' not in request.files:
            flash('No se seleccionó ningún archivo.', 'danger')
            return redirect(url_for('external_services.view_service', id=id))
        file = request.files['document_file']
        if file.filename == '':
            flash('No se seleccionó ningún archivo.', 'danger')
            return redirect(url_for('external_services.view_service', id=id))
        try:
            save_document(service, file, form.document_type.data, form.description.data)
            flash('Documento subido correctamente.', 'success')
        except Exception as e:
            flash(f'Error al subir el documento: {str(e)}', 'danger')
    else:
        for field, errors in form.errors.items():
            for err in errors:
                flash(f'{getattr(form, field).label.text}: {err}', 'danger')
    return redirect(url_for('external_services.view_service', id=id))


@external_services_bp.route('/documents/<int:doc_id>/download')
@login_required
def download_document(doc_id):
    doc = ExternalServiceDocument.query.get_or_404(doc_id)
    directory = os.path.dirname(doc.file_path)
    filename = os.path.basename(doc.file_path)
    return send_from_directory(
        static_path(directory),
        filename,
        as_attachment=True,
        download_name=doc.original_filename
    )


@external_services_bp.route('/documents/<int:doc_id>/delete', methods=['POST'])
@login_required
def delete_document(doc_id):
    doc = ExternalServiceDocument.query.get_or_404(doc_id)
    if current_user.role != 'admin' and doc.uploaded_by_id != current_user.id:
        flash('No tienes permiso para eliminar este documento.', 'danger')
        return redirect(request.referrer or url_for('external_services.list_services'))
    full_path = static_path(doc.file_path)
    if os.path.exists(full_path):
        os.remove(full_path)
    db.session.delete(doc)
    db.session.commit()
    flash('Documento eliminado.', 'success')
    return redirect(request.referrer or url_for('external_services.list_services'))


@external_services_bp.route('/<int:id>/pdf')
@login_required
def download_pdf(id):
    service = ExternalService.query.get_or_404(id)
    if service.is_deleted:
        flash('No se puede generar PDF de un servicio eliminado.', 'danger')
        return redirect(url_for('external_services.list_services'))
    pdf_bytes = generate_service_pdf(id)
    if not pdf_bytes:
        flash('No se ha configurado la plantilla para el reporte de servicios externos.', 'danger')
        return redirect(url_for('external_services.view_service', id=id))
    return send_file(
        pdf_bytes,
        as_attachment=True,
        download_name=f'servicio_externo_{service.code}.pdf',
        mimetype='application/pdf'
    )


@external_services_bp.route('/<int:id>/hard-delete', methods=['GET', 'POST'])
@login_required
def hard_delete(id):
    service = ExternalService.query.get_or_404(id)

    if not service.is_deleted:
        flash('El servicio debe estar eliminado (soft delete) antes de poder borrarlo definitivamente.', 'danger')
        return redirect(url_for('external_services.view_service', id=id))

    if current_user.role != 'admin' and service.created_by_id != current_user.id:
        flash('No tienes permiso para borrar definitivamente este servicio.', 'danger')
        return redirect(url_for('external_services.view_service', id=id))

    if (service.cost and float(service.cost) > 0) or service.work_order_id:
        flash('Este servicio tiene costo u orden de trabajo ligada: es historia de costos y se conserva (queda eliminado, '
              'pero no se borra definitivamente).', 'warning')
        return redirect(url_for('external_services.view_service', id=id))

    if request.method == 'GET':
        work_order = None
        if service.work_order_id:
            work_order = WorkOrder.query.get(service.work_order_id)
        return render_template('external_services/hard_delete.html',
                               service=service,
                               work_order=work_order)

    confirm = request.form.get('confirm_delete')
    if confirm != 'yes':
        flash('Debes confirmar la eliminación marcando la casilla de verificación.', 'danger')
        return redirect(url_for('external_services.hard_delete', id=id))

    ot_action = request.form.get('ot_action', 'keep_ot')

    from .services import hard_delete_external_service
    success, message, impact = hard_delete_external_service(service, ot_action)

    if success:
        flash(f'✅ {message}', 'success')
        return redirect(url_for('external_services.list_services'))
    else:
        flash(f'❌ {message}', 'danger')
        return redirect(url_for('external_services.hard_delete', id=id))


# ============================================================
# VÍNCULO SERVICIO ↔ ORDEN DE TRABAJO
# ============================================================
from app.blueprints.external_services import work_order_link as wol  # noqa: E402


def _workflow_check(service):
    """Evalúa las estrategias de liberación del servicio (alta o cambio de costo)."""
    try:
        from app.blueprints.workflows.engine import start_if_required
        if start_if_required('external_service', service, current_user):
            flash('Este servicio requiere aprobación (estrategia de liberación por monto).', 'info')
    except Exception:
        db.session.rollback()


def _warn_missing_rate(service):
    if wol.missing_rate(service):
        when = wol.transaction_date(service)
        flash(f'Falta la tasa de cambio {service.currency_code}→{wol.money.base_code()} para '
              f'{format_date(when) if when else "la fecha del servicio"}: el costo no se convertirá a moneda base '
              f'hasta capturarla (en la ficha del servicio).', 'warning')


def _manager_only(service_id):
    if not wol.can_manage():
        flash('Sólo administradores y supervisores pueden modificar el vínculo con órdenes de trabajo.', 'danger')
        return redirect(url_for('external_services.view_service', id=service_id))
    return None


@external_services_bp.route('/<int:id>/work-order/link', methods=['POST'])
@login_required
def link_work_order(id):
    service = ExternalService.query.get_or_404(id)
    denied = _manager_only(id)
    if denied:
        return denied
    order_id = request.form.get('work_order_id', type=int)
    if not order_id and request.form.get('work_order_number'):
        found = WorkOrder.query.filter_by(number=request.form['work_order_number'].strip()).first()
        order_id = found.id if found else None
    try:
        order = wol.link_work_order(service, db.session.get(WorkOrder, order_id) if order_id else None,
                                    request.form.get('notes'))
        flash(f'Servicio {service.code} vinculado a la OT {order.number}.', 'success')
    except wol.LinkError as exc:
        db.session.rollback()
        flash(str(exc), 'danger')
    target = request.form.get('next') or ''
    if target.startswith('/') and not target.startswith('//'):
        return redirect(target)
    return redirect(url_for('external_services.view_service', id=id))


@external_services_bp.route('/<int:id>/work-order/unlink', methods=['POST'])
@login_required
def unlink_work_order(id):
    service = ExternalService.query.get_or_404(id)
    denied = _manager_only(id)
    if denied:
        return denied
    try:
        order = wol.unlink_work_order(service, request.form.get('reason'))
        flash(f'Servicio desvinculado de la OT {order.number} (la OT no se modificó).', 'success')
    except wol.LinkError as exc:
        db.session.rollback()
        flash(str(exc), 'danger')
    return redirect(url_for('external_services.view_service', id=id))


@external_services_bp.route('/<int:id>/work-order/convert', methods=['POST'])
@login_required
def convert_to_work_order(id):
    service = ExternalService.query.get_or_404(id)
    denied = _manager_only(id)
    if denied:
        return denied
    try:
        order = wol.convert_to_work_order(service)
        flash(f'Se creó la OT {order.number} a partir del servicio {service.code}.', 'success')
    except wol.LinkError as exc:
        db.session.rollback()
        flash(str(exc), 'danger')
    return redirect(url_for('external_services.view_service', id=id))


@external_services_bp.route('/<int:id>/work-order/revert', methods=['POST'])
@login_required
def revert_work_order_conversion(id):
    service = ExternalService.query.get_or_404(id)
    denied = _manager_only(id)
    if denied:
        return denied
    try:
        order = wol.revert_conversion(service, request.form.get('reason'))
        flash(f'Conversión revertida: la OT {order.number} quedó cancelada y desvinculada.', 'success')
    except wol.LinkError as exc:
        db.session.rollback()
        flash(str(exc), 'danger')
    return redirect(url_for('external_services.view_service', id=id))


@external_services_bp.route('/<int:id>/exchange-rate', methods=['POST'])
@login_required
def record_exchange_rate(id):
    service = ExternalService.query.get_or_404(id)
    denied = _manager_only(id)
    if denied:
        return denied
    try:
        wol.record_exchange_rate(service, request.form.get('rate'))
        flash('Tasa de cambio registrada y costo en moneda base recalculado.', 'success')
    except wol.LinkError as exc:
        db.session.rollback()
        flash(str(exc), 'danger')
    return redirect(url_for('external_services.view_service', id=id))


@external_services_bp.app_context_processor
def inject_external_service_helpers():
    """Helpers para el panel de servicios externos en la vista de la OT y la ficha del servicio."""
    return {
        'external_services_for_order': wol.services_for_order,
        'external_service_conversion': wol.service_conversion,
        'external_service_can_revert': wol.can_revert,
        'external_service_progress': wol.work_order_progress,
        'external_service_tx_date': wol.transaction_date,
        'external_service_can_manage': wol.can_manage,
        'money_fmt': wol.money.fmt,
        'money_fmt_conversion': wol.money.fmt_conversion,
        'money_base_code': wol.money.base_code,
    }

