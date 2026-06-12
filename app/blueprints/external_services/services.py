from datetime import datetime, timedelta
from flask import current_app, url_for
from flask_login import current_user
from werkzeug.utils import secure_filename
import os
from app import db
from app.blueprints.external_services.models import ExternalService, ExternalServiceDocument
from app.models.work_order import WorkOrder
from app.models.equipment import Equipment
from app.utils import format_datetime
from app.services.pdf_registry import PDFRegistry
from app.models.pdf_template import PDFTemplate
from app.models.pdf_template_config import PDFTemplateConfig
from app.models.setting import Setting


def create_external_service(form_data):
    """Crea un nuevo servicio externo sin notificaciones"""
    service = ExternalService()
    service.code = service.generate_code()
    service.title = form_data['title']
    service.description = form_data.get('description')
    service.provider_name = form_data.get('provider_name')
    service.provider_contact = form_data.get('provider_contact')
    service.cost = form_data.get('cost')
    service.start_date = form_data.get('start_date')
    service.end_date = form_data.get('end_date')
    service.affects_ram = form_data.get('affects_ram', False)
    service.equipment_id = form_data.get('equipment_id') if form_data.get('equipment_id') != 0 else None
    service.created_by_id = current_user.id
    service.status = 'en_proceso'

    db.session.add(service)
    db.session.commit()
    return service


def update_external_service(service, form_data):
    """Actualiza un servicio externo existente"""
    service.title = form_data['title']
    service.description = form_data.get('description')
    service.provider_name = form_data.get('provider_name')
    service.provider_contact = form_data.get('provider_contact')
    service.cost = form_data.get('cost')
    service.start_date = form_data.get('start_date')
    service.end_date = form_data.get('end_date')
    service.affects_ram = form_data.get('affects_ram', False)
    service.equipment_id = form_data.get('equipment_id') if form_data.get('equipment_id') != 0 else None
    db.session.commit()
    return service


def finalize_service(service):
    """Finaliza el servicio: cambia estado y, si afecta RAM, crea OT correctiva"""
    if service.status == 'finalizado':
        return service

    service.status = 'finalizado'

    # Si afecta RAM y tiene equipo asociado, crear OT correctiva
    if service.affects_ram and service.equipment_id:
        # Calcular downtime si existen fechas
        downtime = None
        if service.start_date and service.end_date:
            delta = service.end_date - service.start_date
            downtime = delta.days * 24  # horas (aproximación, se puede afinar)
        else:
            downtime = 0

        # Crear la OT correctiva
        work_order = WorkOrder(
            number=None,  # Se generará automáticamente en el modelo WorkOrder
            equipment_id=service.equipment_id,
            problem_description=f"SERVICIO EXTERNO: {service.title}\n\n{service.description or ''}",
            work_type='corrective',
            status='closed',  # El servicio ya cerró, la OT se crea ya cerrada
            created_by_id=service.created_by_id,
            created_at=datetime.utcnow(),
            assigned_to_id=service.created_by_id,
            assigned_at=datetime.utcnow(),
            start_date=service.start_date,
            completion_date=service.end_date,
            closed_at=datetime.utcnow(),
            downtime_hours=downtime,
            root_cause=f"Servicio externo contratado (Proveedor: {service.provider_name})",
            work_performed=f"Según factura/evidencia del servicio externo. Costo: {service.cost}"
        )
        db.session.add(work_order)
        db.session.flush()  # Para obtener el ID
        service.work_order_id = work_order.id

    db.session.commit()
    return service


def save_document(service, file, doc_type, description):
    """Guarda un documento asociado al servicio externo"""
    ALLOWED_EXTENSIONS = {'pdf', 'jpg', 'jpeg', 'png', 'gif', 'doc', 'docx', 'xls', 'xlsx'}
    if not ('.' in file.filename and file.filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS):
        raise ValueError('Formato de archivo no permitido')

    original_filename = file.filename
    ext = original_filename.rsplit('.', 1)[1].lower()
    safe_filename = secure_filename(f"{datetime.now().strftime('%Y%m%d_%H%M%S')}_{original_filename}")
    upload_folder = os.path.join(current_app.config['UPLOAD_FOLDER'], f'external_{service.id}')
    os.makedirs(upload_folder, exist_ok=True)
    file_path = os.path.join(upload_folder, safe_filename)
    file.save(file_path)

    doc = ExternalServiceDocument(
        service_id=service.id,
        document_type=doc_type,
        filename=safe_filename,
        original_filename=original_filename,
        file_path=f'uploads/external_{service.id}/{safe_filename}',
        file_size=os.path.getsize(file_path),
        file_type=file.content_type,
        description=description,
        uploaded_by_id=current_user.id
    )
    db.session.add(doc)
    db.session.commit()
    return doc


def generate_service_pdf(service_id):
    """Genera el PDF del servicio externo usando el sistema de plantillas"""
    service = ExternalService.query.get_or_404(service_id)
    template = PDFTemplate.get_by_key('external_service_report')
    if not template:
        return None
    config = PDFTemplateConfig.get_or_create(template.id)
    company_name = Setting.get('company_name', 'Mi Empresa')
    company_logo = Setting.get('company_logo', '')
    pdf = PDFRegistry.get_generator('external_service_report', config, company_name, company_logo)
    pdf.draw_report(objeto=service, preview_mode=False)
    return pdf.output_to_bytes()