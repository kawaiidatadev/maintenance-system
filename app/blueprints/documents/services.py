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


# ---------------------------------------------------------------------------
# Generación automática del plan de mantenimiento de un equipo (PDF)
# ---------------------------------------------------------------------------
def _latin(text):
    return str(text if text is not None else '').encode('latin-1', 'replace').decode('latin-1')


def build_plan_pdf(equipment):
    from fpdf import FPDF
    from app.blueprints.safety.services import procedures_for_group
    from app.blueprints.tools.services import tools_for_activities
    from app.models.setting import Setting
    from app.services import schedule_service
    from app.utils import format_date

    company = Setting.get('company_name', 'Sistema de Mantenimiento')
    pdf = FPDF(orientation='P', unit='mm', format='Letter')
    pdf.set_auto_page_break(True, margin=15)
    pdf.set_title(_latin(f'Plan de mantenimiento {equipment.code}'))
    pdf.add_page()

    def heading(text, size=13):
        pdf.set_font('Helvetica', 'B', size)
        pdf.set_fill_color(230, 236, 245)
        pdf.cell(0, 8, _latin(text), new_x='LMARGIN', new_y='NEXT', fill=True)
        pdf.ln(1)

    def kv(key, value):
        pdf.set_font('Helvetica', 'B', 9)
        pdf.cell(45, 6, _latin(key))
        pdf.set_font('Helvetica', '', 9)
        pdf.multi_cell(0, 6, _latin(value or '-'), new_x='LMARGIN', new_y='NEXT')

    pdf.set_font('Helvetica', 'B', 16)
    pdf.cell(0, 9, _latin('PLAN DE MANTENIMIENTO'), new_x='LMARGIN', new_y='NEXT', align='C')
    pdf.set_font('Helvetica', '', 10)
    pdf.cell(0, 6, _latin(f'{company} · Generado el {datetime.now():%d/%m/%Y %H:%M} por SAMI'),
             new_x='LMARGIN', new_y='NEXT', align='C')
    pdf.ln(3)

    heading(f'Equipo {equipment.code} - {equipment.name}')
    kv('Ubicación', equipment.location)
    kv('Fabricante / modelo', f'{equipment.manufacturer or "-"} / {equipment.model or "-"}')
    kv('No. de serie', equipment.serial_number)
    kv('Criticidad', equipment.criticality)
    kv('Modelo de mantenimiento', equipment.maintenance_model)
    if equipment.has_legal_maintenance:
        kv('Requisitos legales', equipment.legal_requirements)
    pdf.ln(2)

    groups = [g for g in getattr(equipment, 'frequency_groups', []) if g.is_active]
    if not groups:
        pdf.set_font('Helvetica', 'I', 10)
        pdf.multi_cell(0, 6, _latin('El equipo no tiene grupos de mantenimiento preventivo asignados.'))
    for group in groups:
        activities = [a for a in group.activities if a.is_active]
        schedule = schedule_service.get_schedule(group, equipment.id, create=False)
        heading(f'{group.name} · {group.frequency_suggested}', 12)
        kv('Tolerancia', f'{group.tolerance_days} días')
        kv('Responsable', group.assigned_to.username if group.assigned_to else group.responsible_role_es)
        kv('Requiere paro', 'Sí' if group.requires_shutdown else 'No')
        if schedule:
            kv('Última ejecución', format_date(schedule.last_execution_date) if schedule.last_execution_date else '-')
            kv('Próxima fecha', format_date(schedule.next_due_date))
        if group.is_legal_requirement:
            kv('Referencia legal', group.legal_reference)

        pdf.set_font('Helvetica', 'B', 9)
        pdf.cell(0, 6, _latin('Actividades'), new_x='LMARGIN', new_y='NEXT')
        pdf.set_font('Helvetica', '', 9)
        for idx, act in enumerate(activities, 1):
            text = f'{idx}. {act.name}'
            if act.instructions or act.description:
                text += f' — {act.instructions or act.description}'
            if act.requires_shutdown:
                text += ' [requiere paro]'
            pdf.multi_cell(0, 5, _latin(text), new_x='LMARGIN', new_y='NEXT')
            parts = [f'{l.spare_part.code} {l.spare_part.name} x{float(l.quantity_required or 0):g}'
                     for l in act.spare_parts_links if l.spare_part]
            if parts:
                pdf.set_x(pdf.l_margin + 5)
                pdf.multi_cell(0, 5, _latin('Refacciones/consumibles: ' + '; '.join(parts)),
                               new_x='LMARGIN', new_y='NEXT')
        if not activities:
            pdf.multi_cell(0, 5, _latin('Sin actividades registradas.'), new_x='LMARGIN', new_y='NEXT')

        tools = tools_for_activities(activities)
        tool_names = [f"{t['tool'].code} {t['tool'].name} x{t['quantity']}" for t in tools['tools']] + tools['legacy']
        if tool_names:
            pdf.set_font('Helvetica', 'B', 9)
            pdf.cell(0, 6, _latin('Herramientas'), new_x='LMARGIN', new_y='NEXT')
            pdf.set_font('Helvetica', '', 9)
            pdf.multi_cell(0, 5, _latin('; '.join(tool_names)), new_x='LMARGIN', new_y='NEXT')

        procs = procedures_for_group(group, activities, equipment)
        if procs:
            pdf.set_font('Helvetica', 'B', 9)
            pdf.set_text_color(170, 0, 0)
            pdf.cell(0, 6, _latin('Seguridad obligatoria (bloqueo / etiquetado)'), new_x='LMARGIN', new_y='NEXT')
            pdf.set_text_color(0, 0, 0)
            pdf.set_font('Helvetica', '', 9)
            for proc in procs:
                pdf.multi_cell(0, 5, _latin(f'{proc.code} {proc.name}: ' + ' > '.join(proc.step_list)),
                               new_x='LMARGIN', new_y='NEXT')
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
