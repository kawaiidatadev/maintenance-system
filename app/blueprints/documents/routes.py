from flask import abort, flash, redirect, render_template, request, send_file, url_for
from flask_login import current_user, login_required
from sqlalchemy import or_

from app import db
from app.blueprints.documents import documents_bp, services
from app.blueprints.documents.models import SECTIONS, Document, DocumentLink, DocumentVersion
from app.models.areas import Area
from app.models.equipment import Equipment
from app.models.frequency_group import FrequencyGroup
from app.models.preventive_activity import PreventiveActivity
from app.services.common import UploadError, is_manager, roles_required
from app.storage import static_path


def _lists():
    return dict(sections=SECTIONS,
                equipments=Equipment.query.order_by(Equipment.code).all(),
                groups=FrequencyGroup.query.filter_by(is_active=True).order_by(FrequencyGroup.name).all(),
                activities=PreventiveActivity.query.filter_by(is_active=True).order_by(PreventiveActivity.name).all(),
                areas=Area.query.order_by(Area.name).all())


@documents_bp.route('/')
@login_required
def index():
    query = Document.query.filter(Document.is_active.is_(True))
    section = request.args.get('section')
    if section in SECTIONS:
        query = query.filter(Document.section == section)
    q = (request.args.get('q') or '').strip()
    if q:
        like = f'%{q}%'
        query = query.filter(or_(Document.title.ilike(like), Document.code.ilike(like), Document.tags.ilike(like),
                                 Document.description.ilike(like)))
    equipment_id = request.args.get('equipment_id', type=int)
    if equipment_id:
        query = query.join(DocumentLink).filter(DocumentLink.equipment_id == equipment_id)
    area_id = request.args.get('area_id', type=int)
    if area_id:
        query = query.filter(Document.area_id == area_id)
    docs = query.distinct().order_by(Document.updated_at.desc()).limit(500).all()
    counts = {key: Document.query.filter_by(section=key, is_active=True).count() for key in SECTIONS}
    return render_template('documents/index.html', documents=docs, counts=counts, current_section=section,
                           can_manage=is_manager(), **_lists())


def _apply_links(document, form):
    for eq_id in form.getlist('equipment_ids'):
        if eq_id.isdigit():
            services.link(document, equipment_id=int(eq_id))
    if form.get('group_id', type=int):
        services.link(document, group_id=form.get('group_id', type=int))
    if form.get('activity_id', type=int):
        services.link(document, activity_id=form.get('activity_id', type=int))


@documents_bp.route('/new', methods=['GET', 'POST'])
@login_required
@roles_required('supervisor', 'tecnico')
def create():
    if request.method == 'POST':
        title = (request.form.get('title') or '').strip()
        code = (request.form.get('code') or '').strip() or None
        upload = request.files.get('file')
        if not title or not upload or not upload.filename:
            flash('Título y archivo son obligatorios.', 'danger')
        elif code and Document.query.filter_by(code=code).first():
            flash('Ya existe un documento con ese código. Sube una nueva versión desde su ficha.', 'danger')
        else:
            doc = Document(title=title[:250], code=code, section=request.form.get('section') or 'other',
                           description=request.form.get('description') or None,
                           tags=(request.form.get('tags') or '')[:300] or None,
                           area_id=request.form.get('area_id', type=int) or None, created_by_id=current_user.id)
            db.session.add(doc)
            db.session.flush()
            try:
                services.add_version(doc, upload, current_user.id, request.form.get('notes') or 'Versión inicial')
            except (UploadError, ValueError) as exc:
                db.session.rollback()
                flash(str(exc), 'danger')
                return render_template('documents/form.html', preset={}, **_lists())
            _apply_links(doc, request.form)
            db.session.commit()
            flash('Documento archivado.', 'success')
            return redirect(url_for('documents.view', id=doc.id))
    preset = {'equipment_id': request.args.get('equipment_id', type=int), 'section': request.args.get('section')}
    return render_template('documents/form.html', preset=preset, **_lists())


@documents_bp.route('/bulk', methods=['GET', 'POST'])
@login_required
@roles_required('supervisor')
def bulk_upload():
    """Migración de documentación existente: varios archivos a la vez."""
    if request.method == 'POST':
        files = [f for f in request.files.getlist('files') if f and f.filename]
        section = request.form.get('section') or 'other'
        created, errors = 0, []
        for f in files:
            title = f.filename.rsplit('.', 1)[0].replace('_', ' ').strip()[:250] or f.filename
            doc = Document(title=title, section=section, tags=(request.form.get('tags') or '')[:300] or None,
                           area_id=request.form.get('area_id', type=int) or None, created_by_id=current_user.id)
            db.session.add(doc)
            db.session.flush()
            try:
                services.add_version(doc, f, current_user.id, 'Carga masiva')
                _apply_links(doc, request.form)
                db.session.commit()
                created += 1
            except (UploadError, ValueError) as exc:
                db.session.rollback()
                errors.append(f'{f.filename}: {exc}')
        if created:
            flash(f'{created} documento(s) archivados.', 'success')
        for err in errors[:10]:
            flash(err, 'warning')
        return redirect(url_for('documents.index', section=section))
    return render_template('documents/bulk.html', **_lists())


@documents_bp.route('/<int:id>')
@login_required
def view(id):
    doc = Document.query.get_or_404(id)
    return render_template('documents/view.html', doc=doc, can_manage=is_manager(), **_lists())


@documents_bp.route('/<int:id>/edit', methods=['POST'])
@login_required
@roles_required('supervisor')
def edit(id):
    doc = Document.query.get_or_404(id)
    code = (request.form.get('code') or '').strip() or None
    if code and Document.query.filter(Document.code == code, Document.id != doc.id).first():
        flash('Código duplicado.', 'danger')
        return redirect(url_for('documents.view', id=id))
    doc.title = (request.form.get('title') or doc.title)[:250]
    doc.code = code
    doc.section = request.form.get('section') if request.form.get('section') in SECTIONS else doc.section
    doc.description = request.form.get('description') or None
    doc.tags = (request.form.get('tags') or '')[:300] or None
    doc.area_id = request.form.get('area_id', type=int) or None
    db.session.commit()
    flash('Datos actualizados.', 'success')
    return redirect(url_for('documents.view', id=id))


@documents_bp.route('/<int:id>/version', methods=['POST'])
@login_required
@roles_required('supervisor', 'tecnico')
def new_version(id):
    doc = Document.query.get_or_404(id)
    try:
        version = services.add_version(doc, request.files.get('file'), current_user.id, request.form.get('notes'))
        db.session.commit()
        flash(f'Versión {version.version} registrada.', 'success')
    except (UploadError, ValueError) as exc:
        db.session.rollback()
        flash(str(exc), 'danger')
    return redirect(url_for('documents.view', id=id))


@documents_bp.route('/version/<int:version_id>/download')
@login_required
def download(version_id):
    version = DocumentVersion.query.get_or_404(version_id)
    path = static_path(version.file_path)
    try:
        return send_file(path, download_name=version.original_name,
                         as_attachment=request.args.get('inline') != '1')
    except FileNotFoundError:
        abort(404)


@documents_bp.route('/<int:id>/link', methods=['POST'])
@login_required
@roles_required('supervisor')
def add_link(id):
    doc = Document.query.get_or_404(id)
    _apply_links(doc, request.form)
    db.session.commit()
    flash('Vínculo agregado.', 'success')
    return redirect(url_for('documents.view', id=id))


@documents_bp.route('/link/<int:link_id>/delete', methods=['POST'])
@login_required
@roles_required('supervisor')
def delete_link(link_id):
    item = DocumentLink.query.get_or_404(link_id)
    doc_id = item.document_id
    db.session.delete(item)
    db.session.commit()
    return redirect(url_for('documents.view', id=doc_id))


@documents_bp.route('/<int:id>/archive', methods=['POST'])
@login_required
@roles_required('supervisor')
def archive(id):
    doc = Document.query.get_or_404(id)
    doc.is_active = False
    db.session.commit()
    flash('Documento retirado del archivo (se conserva su historial).', 'info')
    return redirect(url_for('documents.index'))


@documents_bp.route('/equipment/<int:equipment_id>')
@login_required
def equipment_documents(equipment_id):
    equipment = Equipment.query.get_or_404(equipment_id)
    from datetime import datetime, timedelta
    from app.blueprints.documents.models import SECTIONS
    docs = services.documents_for_equipment(equipment)
    grouped = {}
    for d in docs:
        grouped.setdefault(d.section, []).append(d)
    # Lo que normalmente debe tener el expediente de un equipo
    expected = [('manuals', 'Manual o diagramas del fabricante')]
    if any(g.is_active for g in getattr(equipment, 'frequency_groups', [])):
        expected.append(('plans', 'Plan de mantenimiento (se genera con el botón «Generar plan»)'))
    if getattr(equipment, 'requires_loto', False) or getattr(equipment, 'lockout_procedures', None):
        expected.append(('safety', 'Procedimiento de seguridad / bloqueo'))
    missing = [(k, label) for k, label in expected if k not in grouped]
    stale_before = datetime.utcnow() - timedelta(days=365)
    stale = [d for d in docs if d.current and d.current.uploaded_at and d.current.uploaded_at < stale_before]
    order = [k for k in SECTIONS if k in grouped]
    return render_template('documents/equipment.html', equipment=equipment, documents=docs, grouped=grouped, order=order,
                           sections=SECTIONS, missing=missing, stale=stale, stale_before=stale_before,
                           can_manage=is_manager())


@documents_bp.route('/plans/generate/<int:equipment_id>', methods=['POST'])
@login_required
@roles_required('supervisor')
def generate_plan(equipment_id):
    equipment = Equipment.query.get_or_404(equipment_id)
    doc = services.generate_plan_document(equipment, current_user.id)
    flash(f'Plan de mantenimiento generado (versión {doc.current.version}).', 'success')
    return redirect(url_for('documents.view', id=doc.id))


@documents_bp.route('/plans/generate-all', methods=['POST'])
@login_required
@roles_required('supervisor')
def generate_all_plans():
    count = 0
    for equipment in Equipment.query.order_by(Equipment.code).all():
        if any(g.is_active for g in getattr(equipment, 'frequency_groups', [])):
            services.generate_plan_document(equipment, current_user.id)
            count += 1
    flash(f'Se generaron {count} planes de mantenimiento.', 'success')
    return redirect(url_for('documents.index', section='plans'))
