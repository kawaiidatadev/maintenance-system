import os
from datetime import datetime

from app import db
from app.blueprints.documents.models import Document, DocumentLink, DocumentVersion
from app.services.common import DOC_EXT, save_upload
from app.storage import relative_upload_path, upload_dir


def add_version(document, file_storage, user_id, notes=None):
    info = save_upload(file_storage, 'documents', f'doc_{document.id}', allowed=DOC_EXT)
    current = document.current
    if current and current.sha256 == info['sha256']:
        os.remove(os.path.join(upload_dir('documents', f'doc_{document.id}'), info['stored_name']))
        raise ValueError('El archivo es idéntico a la versión vigente.')
    version = DocumentVersion(document_id=document.id, version=(current.version + 1) if current else 1,
                              file_path=info['relative_path'], original_name=info['original_name'],
                              mime_type=info['mime'], file_size=info['size'], sha256=info['sha256'],
                              notes=notes, uploaded_by_id=user_id)
    db.session.add(version)
    document.updated_at = datetime.utcnow()
    return version


def link(document, equipment_id=None, group_id=None, activity_id=None):
    filters = {'document_id': document.id, 'equipment_id': equipment_id, 'group_id': group_id,
               'activity_id': activity_id}
    if not (equipment_id or group_id or activity_id):
        return None
    existing = DocumentLink.query.filter_by(**filters).first()
    if existing:
        return existing
    item = DocumentLink(**filters)
    db.session.add(item)
    return item


def documents_for_equipment(equipment):
    group_ids = [g.id for g in getattr(equipment, 'frequency_groups', [])] or [0]
    return (Document.query.join(DocumentLink)
            .filter(Document.is_active.is_(True),
                    db.or_(DocumentLink.equipment_id == equipment.id, DocumentLink.group_id.in_(group_ids)))
            .distinct().order_by(Document.section, Document.title).all())


def _add_part_cost(acc, part, qty):
    """Suma el costo de refacciones por moneda (nunca se mezclan monedas sin tasa)."""
    from decimal import Decimal
    from app.services.money import D, base_code
    price = D(getattr(part, 'unit_price', None), Decimal(0))
    if price <= 0 or qty <= 0:
        return
    code = getattr(part, 'currency_code', None) or base_code()
    acc[code] = acc.get(code, Decimal(0)) + price * D(qty)


def _draw_part_cost(pdf, acc):
    """«Costo estimado de refacciones por ejecución»: importe con su moneda, en letra y en moneda base."""
    from datetime import date
    from app.services import pdf_sections as ps
    for code, amount in acc.items():
        ps.draw_amount(pdf, 'Costo estimado de refacciones por ejecución', amount, code, date.today())


def build_plan_pdf(equipment):
    """Plan de mantenimiento del equipo con el formato de Configuración › Documentos PDF."""
    from app.blueprints.safety.services import procedures_for_group
    from app.blueprints.tools.services import tools_for_activities
    from app.core.settings_schema import cfg
    from app.services import schedule_service
    from app.services.sami_pdf import SamiPDF
    from app.utils import format_date

    pdf = SamiPDF(f'Plan de mantenimiento {equipment.code}', code=f'PLAN-{equipment.code}',
                  template_key='maintenance_plan')
    pdf.add_page()
    pdf.heading(f'Equipo {equipment.code} - {equipment.name}', 12)
    pdf.kv('Ubicación', equipment.location)
    pdf.kv('Fabricante / modelo', f'{equipment.manufacturer or "-"} / {equipment.model or "-"}')
    pdf.kv('No. de serie', equipment.serial_number)
    pdf.kv('Criticidad', equipment.criticality)
    pdf.kv('Modelo de mantenimiento', equipment.maintenance_model)
    if equipment.has_legal_maintenance:
        pdf.kv('Requisitos legales', equipment.legal_requirements)
    pdf.ln(2)

    groups = [g for g in getattr(equipment, 'frequency_groups', []) if g.is_active]
    if not groups:
        pdf.paragraph('El equipo no tiene grupos de mantenimiento preventivo asignados.')
    for group in groups:
        activities = [a for a in group.activities if a.is_active]
        group_cost = {}
        pdf.heading(f'{group.name} · {group.frequency_suggested}')
        pdf.kv('Tolerancia', f'{group.tolerance_days} días')
        pdf.kv('Responsable', group.assigned_to.username if group.assigned_to else group.responsible_role_es)
        pdf.kv('Requiere paro', 'Sí' if group.requires_shutdown else 'No')
        if cfg('pdf.plan_include_schedule'):
            schedule = schedule_service.get_schedule(group, equipment.id, create=False)
            if schedule:
                pdf.kv('Última ejecución', format_date(schedule.last_execution_date) if schedule.last_execution_date else '-')
                pdf.kv('Próxima fecha', format_date(schedule.next_due_date))
        if group.is_legal_requirement:
            pdf.kv('Referencia legal', group.legal_reference)
        pdf.set_font('Helvetica', 'B', 9)
        pdf.cell(0, 6, 'Actividades', new_x='LMARGIN', new_y='NEXT')
        for idx, act in enumerate(activities, 1):
            text = f'{idx}. {act.name}'
            if act.instructions or act.description:
                text += f' - {act.instructions or act.description}'
            if act.requires_shutdown:
                text += ' [requiere paro]'
            pdf.paragraph(text)
            if cfg('pdf.plan_include_parts'):
                parts = []
                for l in act.spare_parts_links:
                    if not l.spare_part:
                        continue
                    qty = float(l.quantity_required or 0)
                    parts.append(f'{l.spare_part.code} {l.spare_part.name} x{qty:g}')
                    _add_part_cost(group_cost, l.spare_part, qty)
                if parts:
                    pdf.set_x(pdf.l_margin + 5)
                    pdf.paragraph('Refacciones/consumibles: ' + '; '.join(parts), 8)
        if not activities:
            pdf.paragraph('Sin actividades registradas.')
        _draw_part_cost(pdf, group_cost)
        if cfg('pdf.plan_include_tools'):
            tools = tools_for_activities(activities)
            names = [f"{t['tool'].code} {t['tool'].name} x{t['quantity']}" for t in tools['tools']] + tools['legacy']
            if names:
                pdf.set_font('Helvetica', 'B', 9)
                pdf.cell(0, 6, 'Herramientas', new_x='LMARGIN', new_y='NEXT')
                pdf.paragraph('; '.join(names))
        if cfg('pdf.plan_include_safety'):
            procs = procedures_for_group(group, activities, equipment)
            if procs:
                pdf.set_font('Helvetica', 'B', 9)
                pdf.set_text_color(170, 0, 0)
                pdf.cell(0, 6, 'Seguridad obligatoria (bloqueo / etiquetado)', new_x='LMARGIN', new_y='NEXT')
                pdf.set_text_color(0, 0, 0)
                for proc in procs:
                    pdf.paragraph(f'{proc.code} {proc.name}: ' + ' > '.join(proc.step_list), 8)
        pdf.ln(3)

    folder = upload_dir('documents', 'generated')
    filename = f'plan_{equipment.code}_{datetime.now():%Y%m%d_%H%M%S}.pdf'.replace('/', '-').replace(' ', '_')
    abs_path = os.path.join(folder, filename)
    pdf.output(abs_path)
    return abs_path, filename


def generate_plan_document(equipment, user_id):
    """Genera el plan PDF del equipo y lo guarda como nueva versión del documento PLAN-<código>."""
    import hashlib
    abs_path, filename = build_plan_pdf(equipment)
    code = f'PLAN-{equipment.code}'[:60]
    document = Document.query.filter_by(code=code).first()
    if not document:
        document = Document(code=code, title=f'Plan de mantenimiento {equipment.code} - {equipment.name}'[:250],
                            section='plans', is_generated=True, created_by_id=user_id,
                            description='Generado automáticamente desde la configuración de preventivos.',
                            tags='plan, preventivo, generado')
        db.session.add(document)
        db.session.flush()
        link(document, equipment_id=equipment.id)
    with open(abs_path, 'rb') as fh:
        digest = hashlib.sha256(fh.read()).hexdigest()
    current = document.current
    db.session.add(DocumentVersion(document_id=document.id, version=(current.version + 1) if current else 1,
                                   file_path=relative_upload_path(abs_path), original_name=filename,
                                   mime_type='application/pdf', file_size=os.path.getsize(abs_path),
                                   sha256=digest, notes='Generado automáticamente', uploaded_by_id=user_id))
    document.is_active = True
    document.updated_at = datetime.utcnow()
    db.session.commit()
    return document
