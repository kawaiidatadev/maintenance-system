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
from datetime import datetime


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
    if form.validate_on_submit():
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
            'affects_ram': form.affects_ram.data
        }
        service = create_external_service(data)
        flash(f'Servicio externo {service.code} creado exitosamente.', 'success')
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
    if form.validate_on_submit():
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
            'affects_ram': form.affects_ram.data
        }
        update_external_service(service, data)
        flash('Servicio actualizado correctamente.', 'success')
        return redirect(url_for('external_services.view_service', id=id))

    return render_template('external_services/edit.html', form=form, service=service)


@external_services_bp.route('/<int:id>/finalize', methods=['POST'])
@login_required
def finalize(id):
    service = ExternalService.query.get_or_404(id)
    if service.is_deleted:
        flash('No se puede finalizar un servicio eliminado.', 'danger')
        return redirect(url_for('external_services.list_services'))
    if service.status == 'finalizado':
        flash('El servicio ya estaba finalizado.', 'info')
        return redirect(url_for('external_services.view_service', id=id))

    service = finalize_service(service)
    flash(f'Servicio {service.code} finalizado.', 'success')
    if service.work_order_id:
        flash(f'Se ha generado una Orden de Trabajo correctiva (#{service.work_order.number}) vinculada.', 'success')
    return redirect(url_for('external_services.view_service', id=id))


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

    # Obtener la OT asociada (si existe)
    work_order = None
    if service.work_order_id:
        work_order = WorkOrder.query.get(service.work_order_id)

    if request.method == 'GET':
        return render_template('external_services/restore_options.html',
                               service=service,
                               work_order=work_order)

    # POST - procesar restauración
    # 🔥 CAMBIADO: obtener ot_action en lugar de restore_ot checkbox
    ot_action = request.form.get('ot_action', 'keep_cancelled')

    # Llamar a la función de servicios con la acción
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
        os.path.join(current_app.root_path, 'static', directory),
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
    full_path = os.path.join(current_app.root_path, 'static', doc.file_path)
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
    """
    Borrado definitivo (hard delete) de un servicio externo.
    Solo disponible para servicios que ya están eliminados (soft delete).
    """
    service = ExternalService.query.get_or_404(id)

    # Verificar que el servicio esté eliminado (soft delete)
    if not service.is_deleted:
        flash('El servicio debe estar eliminado (soft delete) antes de poder borrarlo definitivamente.', 'danger')
        return redirect(url_for('external_services.view_service', id=id))

    # Verificar permisos: solo admin o creador
    if current_user.role != 'admin' and service.created_by_id != current_user.id:
        flash('No tienes permiso para borrar definitivamente este servicio.', 'danger')
        return redirect(url_for('external_services.view_service', id=id))

    # GET: mostrar confirmación
    if request.method == 'GET':
        work_order = None
        if service.work_order_id:
            work_order = WorkOrder.query.get(service.work_order_id)
        return render_template('external_services/hard_delete.html',
                               service=service,
                               work_order=work_order)

    # POST: procesar el borrado definitivo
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