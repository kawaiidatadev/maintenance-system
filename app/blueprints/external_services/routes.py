from flask import render_template, redirect, url_for, flash, request, send_file, abort
from flask_login import login_required, current_user
from app import db
from . import external_services_bp
from .forms import ExternalServiceForm, DocumentUploadForm
from .models import ExternalService, ExternalServiceDocument
from .services import create_external_service, update_external_service, finalize_service, save_document, generate_service_pdf
from app.utils import format_datetime, format_date
import os
from flask import current_app, send_from_directory


@external_services_bp.route('/')
@login_required
def list_services():
    page = request.args.get('page', 1, type=int)
    per_page = 20
    query = ExternalService.query
    # Filtrar por estado si viene
    status_filter = request.args.get('status')
    if status_filter in ['en_proceso', 'finalizado']:
        query = query.filter_by(status=status_filter)
    pagination = query.order_by(ExternalService.created_at.desc()).paginate(page=page, per_page=per_page)
    services = pagination.items
    return render_template('external_services/list.html', services=services, pagination=pagination, status_filter=status_filter)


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
    doc_form = DocumentUploadForm()
    return render_template('external_services/view.html', service=service, doc_form=doc_form)


@external_services_bp.route('/<int:id>/edit', methods=['GET', 'POST'])
@login_required
def edit_service(id):
    service = ExternalService.query.get_or_404(id)
    if service.status == 'finalizado':
        flash('No se puede editar un servicio finalizado.', 'warning')
        return redirect(url_for('external_services.view_service', id=id))

    form = ExternalServiceForm(obj=service)
    # Si es POST y válido
    if form.validate_on_submit():
        data = {
            'title': form.title.data,
            'description': form.description.data,
            'provider_name': form.provider_name.data,
            'provider_contact': form.provider_contact.data,
            'cost': form.cost.data,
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
    if service.status == 'finalizado':
        flash('El servicio ya estaba finalizado.', 'info')
        return redirect(url_for('external_services.view_service', id=id))

    service = finalize_service(service)
    flash(f'Servicio {service.code} finalizado.', 'success')
    if service.work_order_id:
        work_order = service.work_order
        flash(f'Se ha generado una Orden de Trabajo correctiva (#{work_order.number}) vinculada.', 'success')
    return redirect(url_for('external_services.view_service', id=id))


@external_services_bp.route('/<int:id>/upload', methods=['POST'])
@login_required
def upload_document(id):
    service = ExternalService.query.get_or_404(id)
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
    # Permisos: cualquier usuario autenticado puede descargar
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
    # Solo admin o quien subió
    if not current_user.role == 'admin' and doc.uploaded_by_id != current_user.id:
        flash('No tienes permiso para eliminar este documento.', 'danger')
        return redirect(request.referrer or url_for('external_services.list_services'))
    # Eliminar archivo físico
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
    pdf_bytes = generate_service_pdf(id)
    if not pdf_bytes:
        flash('No se ha configurado la plantilla para el reporte de servicios externos. Contacte al administrador.', 'danger')
        return redirect(url_for('external_services.view_service', id=id))
    return send_file(
        pdf_bytes,
        as_attachment=True,
        download_name=f'servicio_externo_{service.code}.pdf',
        mimetype='application/pdf'
    )