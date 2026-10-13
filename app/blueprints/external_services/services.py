from datetime import datetime, timedelta
from decimal import Decimal
from flask import current_app, url_for
from flask_login import current_user
from werkzeug.utils import secure_filename
import os
import json
from app import db
from app.blueprints.external_services.models import ExternalService, ExternalServiceDocument, ExternalServiceHistory
from app.models.work_order import WorkOrder
from app.models.equipment import Equipment
from app.utils import format_datetime
from app.models.pdf_template import PDFTemplate
from app.models.pdf_template_config import PDFTemplateConfig
from app.models.setting import Setting
from app.models.currency import Currency, ExchangeRate
from app.utils.currency_utils import get_system_base_currency, fetch_and_save_rate


# ============================================
# FUNCIONES PARA HISTORIAL
# ============================================

def log_history(service, action, field_name=None, old_value=None, new_value=None):
    """Registra una entrada en el historial del servicio"""
    entry = ExternalServiceHistory(
        service_id=service.id,
        user_id=current_user.id,
        action=action,
        field_name=field_name,
        old_value=old_value,
        new_value=new_value
    )
    db.session.add(entry)
    return entry


def log_history_by_id(service_id, user_id, action, field_name=None, old_value=None, new_value=None):
    """Registra una entrada en el historial usando IDs directamente"""
    entry = ExternalServiceHistory(
        service_id=service_id,
        user_id=user_id,
        action=action,
        field_name=field_name,
        old_value=old_value,
        new_value=new_value
    )
    db.session.add(entry)
    db.session.commit()
    return entry


def get_changes(old_obj, new_data, fields):
    """
    Compara un objeto existente con nuevos datos y devuelve los cambios.
    Retorna lista de (field_name, old_value, new_value)
    """
    changes = []
    for field in fields:
        old_val = getattr(old_obj, field, None)
        new_val = new_data.get(field)
        # Convertir para comparación
        if isinstance(old_val, Decimal):
            old_val = str(old_val)
        if isinstance(new_val, Decimal):
            new_val = str(new_val)
        if old_val != new_val:
            changes.append(
                (field, str(old_val) if old_val is not None else None, str(new_val) if new_val is not None else None))
    return changes


# ============================================
# FUNCIONES DE TASAS DE CAMBIO
# ============================================

def get_exchange_rate_for_date(from_currency, to_currency, target_date):
    """
    Obtiene la tasa de cambio más cercana a la fecha (menor o igual)
    Retorna Decimal o None si no hay tasa disponible
    """
    if not from_currency or not to_currency:
        return Decimal(1)

    if isinstance(target_date, datetime):
        target_date = target_date.date()

    rate_entry = ExchangeRate.query.filter(
        ExchangeRate.from_currency_id == from_currency.id,
        ExchangeRate.to_currency_id == to_currency.id,
        ExchangeRate.date <= target_date
    ).order_by(ExchangeRate.date.desc()).first()

    if rate_entry:
        return rate_entry.rate

    rate = fetch_and_save_rate(from_currency, to_currency, target_date)
    return rate if rate else Decimal(1)


def set_exchange_rate(service, trans_date=None):
    """
    Calcula y guarda la tasa de cambio para el servicio.
    Guarda exchange_rate_to_base y base_amount.
    """
    if not service.currency_code:
        service.exchange_rate_to_base = Decimal(1)
        service.base_amount = service.cost if service.cost else None
        return

    from_curr = Currency.query.filter_by(code=service.currency_code).first()
    if not from_curr:
        service.exchange_rate_to_base = Decimal(1)
        service.base_amount = service.cost if service.cost else None
        return

    to_curr = get_system_base_currency()
    if not to_curr:
        service.exchange_rate_to_base = Decimal(1)
        service.base_amount = service.cost if service.cost else None
        return

    if trans_date is None:
        trans_date = service.start_date or datetime.utcnow().date()
    elif isinstance(trans_date, datetime):
        trans_date = trans_date.date()

    rate = get_exchange_rate_for_date(from_curr, to_curr, trans_date)
    service.exchange_rate_to_base = rate

    if service.cost:
        if not isinstance(service.cost, Decimal):
            service.cost = Decimal(str(service.cost))
        service.base_amount = service.cost * rate


# ============================================
# CRUD PRINCIPAL
# ============================================

def create_external_service(form_data):
    """Crea un nuevo servicio externo con historial"""
    service = ExternalService()
    service.code = service.generate_code()
    service.title = form_data['title']
    service.description = form_data.get('description')
    service.provider_name = form_data.get('provider_name')
    service.provider_contact = form_data.get('provider_contact')

    # 🔥 CONVERTIR cost a Decimal correctamente
    cost_value = form_data.get('cost')
    if cost_value is not None and cost_value != '':
        try:
            service.cost = Decimal(str(cost_value))
        except (ValueError, TypeError):
            service.cost = None
    else:
        service.cost = None

    service.currency_code = form_data.get('currency_code') or None
    service.start_date = form_data.get('start_date')
    service.end_date = form_data.get('end_date')
    service.affects_ram = form_data.get('affects_ram', False)
    service.equipment_id = form_data.get('equipment_id') if form_data.get('equipment_id') != 0 else None
    service.created_by_id = current_user.id
    service.status = 'en_proceso'
    service.is_deleted = False

    # Nuevos campos para vinculación con OT
    if form_data.get('link_to_existing_order') and form_data.get('existing_order_id'):
        service.work_order_id = form_data.get('existing_order_id')
        service.work_order_generated = False

    trans_date = service.start_date or datetime.utcnow().date()
    set_exchange_rate(service, trans_date)

    db.session.add(service)
    db.session.flush()  # Para obtener el ID

    # Registrar creación en historial
    log_history(service, 'create', None, None, json.dumps({
        'title': service.title,
        'cost': str(service.cost) if service.cost else None,
        'currency_code': service.currency_code,
        'provider_name': service.provider_name
    }))

    db.session.commit()
    return service


def update_external_service(service, form_data):
    """Actualiza un servicio externo con historial de cambios"""
    # Guardar valores anteriores para comparar
    old_data = {
        'title': service.title,
        'description': service.description,
        'provider_name': service.provider_name,
        'provider_contact': service.provider_contact,
        'cost': str(service.cost) if service.cost else None,
        'currency_code': service.currency_code,
        'start_date': service.start_date.isoformat() if service.start_date else None,
        'end_date': service.end_date.isoformat() if service.end_date else None,
        'affects_ram': service.affects_ram,
        'equipment_id': service.equipment_id,
        'status': service.status
    }

    # Aplicar cambios
    service.title = form_data['title']
    service.description = form_data.get('description')
    service.provider_name = form_data.get('provider_name')
    service.provider_contact = form_data.get('provider_contact')

    # 🔥 CONVERTIR cost a Decimal correctamente
    cost_value = form_data.get('cost')
    if cost_value is not None and cost_value != '':
        try:
            service.cost = Decimal(str(cost_value))
        except (ValueError, TypeError):
            service.cost = None
    else:
        service.cost = None

    service.currency_code = form_data.get('currency_code') or None
    service.start_date = form_data.get('start_date')
    service.end_date = form_data.get('end_date')
    service.affects_ram = form_data.get('affects_ram', False)
    service.equipment_id = form_data.get('equipment_id') if form_data.get('equipment_id') != 0 else None

    # Recalcular tasas si cambió la fecha, moneda o costo
    trans_date = service.start_date or datetime.utcnow().date()
    set_exchange_rate(service, trans_date)

    # Registrar cambios
    fields = ['title', 'description', 'provider_name', 'provider_contact', 'cost', 'currency_code',
              'start_date', 'end_date', 'affects_ram', 'equipment_id', 'status']

    new_data = {
        'title': service.title,
        'description': service.description,
        'provider_name': service.provider_name,
        'provider_contact': service.provider_contact,
        'cost': str(service.cost) if service.cost else None,
        'currency_code': service.currency_code,
        'start_date': service.start_date.isoformat() if service.start_date else None,
        'end_date': service.end_date.isoformat() if service.end_date else None,
        'affects_ram': service.affects_ram,
        'equipment_id': service.equipment_id,
        'status': service.status
    }

    for field in fields:
        old_val = old_data.get(field)
        new_val = new_data.get(field)
        if old_val != new_val:
            log_history(service, 'update', field, old_val, new_val)

    db.session.commit()
    return service


def delete_external_service(service, cancel_ot=False, disconnect_ot=False):
    """
    Elimina un servicio externo (soft delete).
    - cancel_ot: si True, cambia la OT a estado 'cancelled'
    - disconnect_ot: si True, desvincula la OT (work_order_id = None)
    """
    if service.is_deleted:
        return False, "El servicio ya está eliminado.", None

    impact_summary = {
        'has_work_order': False,
        'work_order_number': None,
        'downtime_hours': 0,
        'affects_ram': service.affects_ram,
        'action_taken': None,
        'ram_impact': 'Sin afectación'
    }

    if service.work_order_id:
        work_order = service.work_order
        impact_summary['has_work_order'] = True
        impact_summary['work_order_number'] = work_order.number
        impact_summary['downtime_hours'] = work_order.downtime_hours or 0

        if cancel_ot:
            work_order.status = 'cancelled'
            work_order.resolution_summary = f"{work_order.resolution_summary or ''}\n[{datetime.utcnow().strftime('%Y-%m-%d %H:%M')}] OT cancelada por eliminación del servicio externo {service.code} (Usuario: {current_user.username})"
            impact_summary['action_taken'] = 'cancel_ot'
            impact_summary[
                'ram_impact'] = f"OT {work_order.number} cancelada. Se restarán {work_order.downtime_hours or 0}h de los cálculos RAM."

        elif disconnect_ot:
            service.work_order_id = None
            impact_summary['action_taken'] = 'disconnect_ot'
            impact_summary[
                'ram_impact'] = f"OT {work_order.number} desvinculada del servicio. No se modifican cálculos RAM."

    service.is_deleted = True
    log_history(service, 'delete')

    if not impact_summary['has_work_order']:
        impact_summary['ram_impact'] = "El servicio no tenía OT asociada. No afecta cálculos RAM."

    db.session.commit()
    return True, f"Servicio {service.code} eliminado correctamente.", impact_summary


def restore_external_service(service, ot_action='keep_cancelled'):
    """
    Restaura un servicio eliminado (soft delete).
    """
    if not service.is_deleted:
        return False, "El servicio no está eliminado.", None

    impact_summary = {
        'has_work_order': False,
        'work_order_number': None,
        'downtime_hours': 0,
        'affects_ram': service.affects_ram,
        'action_taken': None,
        'ram_impact': 'Sin afectación'
    }

    work_order = None
    if service.work_order_id:
        work_order = service.work_order
        if work_order:
            impact_summary['has_work_order'] = True
            impact_summary['work_order_number'] = work_order.number
            impact_summary['downtime_hours'] = work_order.downtime_hours or 0

            if ot_action == 'restore_closed' and work_order.status == 'cancelled':
                work_order.status = 'closed'
                work_order.resolution_summary = f"{work_order.resolution_summary or ''}\n[{datetime.utcnow().strftime('%Y-%m-%d %H:%M')}] OT restaurada a 'closed' por restauración del servicio {service.code} (Usuario: {current_user.username})"
                impact_summary['action_taken'] = 'restore_ot'
                impact_summary[
                    'ram_impact'] = f"OT {work_order.number} restaurada a 'closed'. Se sumarán {work_order.downtime_hours or 0}h a los cálculos RAM."

            elif ot_action == 'keep_cancelled' and work_order.status == 'cancelled':
                impact_summary['action_taken'] = 'keep_ot_cancelled'
                impact_summary[
                    'ram_impact'] = f"OT {work_order.number} permanece cancelada. No se modifican cálculos RAM."

            else:
                impact_summary['action_taken'] = 'keep_ot_unchanged'
                impact_summary['ram_impact'] = f"OT {work_order.number} no se modifica (estado: {work_order.status})."

    service.is_deleted = False
    log_history(service, 'restore')

    if not impact_summary['has_work_order']:
        impact_summary['ram_impact'] = "El servicio no tenía OT asociada. No afecta cálculos RAM."

    db.session.commit()
    return True, f"Servicio {service.code} restaurado correctamente.", impact_summary


# ============================================================
# 🔥 FINALIZE SERVICE CON VALIDACIÓN DE FECHAS
# ============================================================

def finalize_service(service):
    """Finaliza el servicio: cambia estado y, si afecta RAM, crea OT correctiva con validación de fechas"""
    if service.status == 'finalizado':
        return service

    old_status = service.status
    service.status = 'finalizado'

    log_history(service, 'update', 'status', old_status, 'finalizado')

    # Si afecta RAM y tiene equipo asociado, crear OT correctiva
    if service.affects_ram and service.equipment_id:
        downtime = 0
        if service.start_date and service.end_date:
            delta = service.end_date - service.start_date
            downtime = delta.days * 24

        costo_texto = f" {service.cost} {service.currency_code or 'MXN'}" if service.cost else ''

        from app.utils.work_order_utils import generate_work_order_number
        new_number = generate_work_order_number()

        # ============================================================
        # CREAR OT
        # ============================================================
        created_at = datetime.utcnow()
        start_date = service.start_date
        completion_date = service.end_date
        closed_at = datetime.utcnow()

        # ============================================================
        # 🔥 VALIDACIÓN DE FECHAS
        # ============================================================
        # 1. start_date no puede ser anterior a created_at
        if start_date and start_date < created_at:
            start_date = created_at

        # 2. completion_date no puede ser anterior a start_date
        if completion_date and start_date and completion_date < start_date:
            completion_date = start_date

        # 3. closed_at no puede ser anterior a completion_date
        if closed_at and completion_date and closed_at < completion_date:
            closed_at = completion_date

        # ============================================================
        # CREAR LA OT CON FECHAS VALIDADAS
        # ============================================================
        work_order = WorkOrder(
            number=new_number,
            equipment_id=service.equipment_id,
            problem_description=f"SERVICIO EXTERNO: {service.title}\n\n{service.description or ''}",
            work_type='corrective',
            status='closed',
            created_by_id=service.created_by_id,
            created_at=created_at,
            assigned_to_id=service.created_by_id,
            assigned_at=datetime.utcnow(),
            start_date=start_date,
            completion_date=completion_date,
            closed_at=closed_at,
            downtime_hours=downtime,
            root_cause=f"Servicio externo contratado (Proveedor: {service.provider_name})",
            work_performed=f"Según factura/evidencia del servicio externo. Costo:{costo_texto}"
        )
        db.session.add(work_order)
        db.session.flush()
        service.work_order_id = work_order.id
        service.work_order_generated = True

        log_history(service, 'update', 'work_order_id', None, str(work_order.id))

    db.session.commit()
    return service


# ============================================
# DOCUMENTOS Y PDF
# ============================================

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
    """
    Genera el PDF del servicio externo usando el sistema de plantillas.
    """
    from app.services.pdf_registry import PDFRegistry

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


def hard_delete_external_service(service, ot_action='keep_ot'):
    """
    Borrado definitivo (hard delete) de un servicio externo.
    """
    import os
    import shutil
    from flask import current_app

    if not service.is_deleted:
        return False, "El servicio debe estar eliminado (soft delete) antes de poder borrarlo definitivamente.", None

    impact_summary = {
        'has_work_order': False,
        'work_order_number': None,
        'documents_deleted': 0,
        'ot_action': ot_action,
        'ram_impact': ''
    }

    work_order = None
    if service.work_order_id:
        work_order = service.work_order
        impact_summary['has_work_order'] = True
        impact_summary['work_order_number'] = work_order.number

        if ot_action == 'delete_ot':
            from app.models.work_order_report import WorkOrderReport
            reports = WorkOrderReport.query.filter_by(work_order_id=work_order.id).all()
            for report in reports:
                full_path = os.path.join(current_app.root_path, 'static', report.file_path)
                if os.path.exists(full_path):
                    try:
                        os.remove(full_path)
                    except:
                        pass
                db.session.delete(report)
            db.session.delete(work_order)
            impact_summary['ot_deleted'] = True
            impact_summary['ram_impact'] = f"OT {work_order.number} eliminada junto con sus reportes."

        elif ot_action == 'cancel_ot':
            work_order.status = 'cancelled'
            work_order.resolution_summary = f"{work_order.resolution_summary or ''}\n[{datetime.utcnow().strftime('%Y-%m-%d %H:%M')}] OT cancelada por borrado definitivo del servicio {service.code} (Usuario: {current_user.username})"
            impact_summary['ot_cancelled'] = True
            impact_summary['ram_impact'] = f"OT {work_order.number} cancelada (permanece asociada)."

        else:  # keep_ot
            impact_summary['ot_kept'] = True
            impact_summary['ram_impact'] = f"OT {work_order.number} mantenida (asociada al servicio eliminado)."

    # Eliminar documentos
    documents = service.documents
    upload_folder = os.path.join(current_app.root_path, 'static', f'uploads/external_{service.id}')

    for doc in documents:
        full_path = os.path.join(current_app.root_path, 'static', doc.file_path)
        if os.path.exists(full_path):
            try:
                os.remove(full_path)
                impact_summary['documents_deleted'] += 1
            except Exception as e:
                pass
        db.session.delete(doc)

    if os.path.exists(upload_folder):
        try:
            shutil.rmtree(upload_folder)
        except Exception as e:
            pass

    # Eliminar historial
    history_entries = service.history_entries
    for entry in history_entries:
        db.session.delete(entry)

    # Eliminar el servicio
    db.session.delete(service)
    db.session.commit()

    message = f"Servicio {service.code} eliminado definitivamente. "
    if impact_summary['documents_deleted'] > 0:
        message += f"{impact_summary['documents_deleted']} documentos eliminados. "
    if work_order:
        message += impact_summary.get('ram_impact', '')

    return True, message, impact_summary