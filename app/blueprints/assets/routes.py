"""Jerarquía navegable de la planta, ubicaciones técnicas, componentes e historial."""
import re

from flask import abort, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required
from sqlalchemy import func

from app import db
from app.blueprints.assets import assets_bp
from app.blueprints.assets.models import ASSET_LEVEL_LABELS, LEVELS, AssetChange, AssetLocation
from app.models.equipment import Equipment


def _can_edit():
    return current_user.can('equipment', 'editar')


def _tree():
    nodes = AssetLocation.query.order_by(AssetLocation.code).all()
    equipment = Equipment.query.order_by(Equipment.code).all()
    by_location, children = {}, {}
    for e in equipment:
        if e.parent_id:
            children.setdefault(e.parent_id, []).append(e)
        else:
            by_location.setdefault(e.location_id, []).append(e)
    return nodes, by_location, children


@assets_bp.route('/')
@login_required
def hierarchy():
    nodes, by_location, children = _tree()
    roots = [n for n in nodes if n.parent_id is None]
    unlinked = len(by_location.get(None, []))
    edit = db.session.get(AssetLocation, request.args.get('editar', type=int) or 0)
    return render_template('assets/hierarchy.html', roots=roots, by_location=by_location, children=children,
                           levels=LEVELS, nodes=nodes, edit=edit, unlinked=unlinked, can_edit=_can_edit(),
                           asset_levels=ASSET_LEVEL_LABELS, parent=db.session.get(AssetLocation, request.args.get('padre', type=int) or 0))


@assets_bp.route('/ubicaciones/guardar', methods=['POST'])
@login_required
def location_save():
    if not _can_edit():
        abort(403)
    from app.core.access import audit
    node = db.session.get(AssetLocation, request.form.get('location_id', type=int) or 0) or AssetLocation()
    parent_id = request.form.get('parent_id', type=int)
    if node.id and parent_id and parent_id in node.descendants_ids():
        flash('Una ubicación no puede quedar dentro de sí misma.', 'danger')
        return redirect(url_for('assets.hierarchy'))
    node.parent_id = parent_id or None
    node.level = request.form.get('level') if request.form.get('level') in dict(LEVELS) else 'area'
    from app.core.record_codes import take
    code, code_error = take('location', request.form, node, ctx={'level': node.level})
    if code_error:
        db.session.rollback()
        flash(code_error, 'danger')
        return redirect(url_for('assets.hierarchy', editar=node.id) if node.id else url_for('assets.hierarchy'))
    node.code = code
    node.name = request.form.get('name')
    node.description = request.form.get('description') or None
    is_new = not node.id
    if is_new:
        db.session.add(node)
    db.session.commit()
    audit('assets', 'Ubicación técnica ' + ('creada' if is_new else 'modificada'), f'{node.code} · {node.name}')
    flash(f'Ubicación {node.code} guardada.', 'success')
    return redirect(url_for('assets.hierarchy'))


@assets_bp.route('/ubicaciones/<int:location_id>/borrar', methods=['POST'])
@login_required
def location_delete(location_id):
    if not _can_edit():
        abort(403)
    from app.core.access import audit
    node = AssetLocation.query.get_or_404(location_id)
    if node.children or Equipment.query.filter_by(location_id=node.id).first():
        flash('Tiene ubicaciones o equipos dentro: muévelos antes, o desactívala.', 'danger')
    else:
        db.session.delete(node)
        db.session.commit()
        audit('assets', 'Ubicación técnica borrada', f'{node.code} · {node.name}')
        flash(f'Ubicación {node.code} borrada.', 'success')
    return redirect(url_for('assets.hierarchy'))


def _slug(text, size=4):
    text = re.sub(r'[^A-Z0-9]', '', (text or '').upper().translate(str.maketrans('ÁÉÍÓÚÜÑ', 'AEIOUUN')))
    return text[:size] or 'X'


@assets_bp.route('/ubicaciones/desde-textos', methods=['POST'])
@login_required
def locations_from_texts():
    """Crea ubicaciones a partir de los textos «Ubicación» y «Sección» ya capturados y liga los equipos.

    No borra ni cambia esos textos: sólo agrega la ubicación técnica a los equipos que aún no la tienen.
    Antes se guarda un respaldo."""
    if current_user.role != 'admin':
        abort(403)
    from app.core import backup
    from app.core.access import audit
    pending = Equipment.query.filter(Equipment.location_id.is_(None), Equipment.parent_id.is_(None)).all()
    if not pending:
        flash('Todos los equipos ya tienen ubicación técnica.', 'info')
        return redirect(url_for('assets.hierarchy'))
    name = backup.create_backup('pre-jerarquia', current_user, include_files=False,
                                notes='Antes de crear ubicaciones técnicas a partir de los textos')
    created, linked = 0, 0

    def get_node(code, label, level, parent):
        nonlocal created
        node = AssetLocation.query.filter(func.lower(AssetLocation.code) == code.lower()).first()
        if not node:
            node = AssetLocation(code=code, name=label, level=level, parent_id=parent.id if parent else None)
            db.session.add(node)
            db.session.flush()
            created += 1
        return node

    for e in pending:
        loc = (e.location or '').strip()
        sec = (e.plant_section or '').strip()
        if not loc and not sec:
            continue
        top = get_node(_slug(loc, 6), loc, 'planta', None) if loc else None
        node = get_node(f'{top.code if top else "SIN"}-{_slug(sec, 6)}', sec, 'area', top) if sec else top
        e.location_id = node.id
        linked += 1
    db.session.commit()
    audit('assets', 'Ubicaciones creadas desde textos', f'{created} ubicaciones, {linked} equipos ligados; respaldo {name}')
    flash(f'Se crearon {created} ubicaciones y se ligaron {linked} equipos. Los textos originales no se modificaron. '
          'Respaldo previo guardado.', 'success')
    return redirect(url_for('assets.hierarchy'))


@assets_bp.route('/equipo/<int:equipment_id>/historial')
@login_required
def history(equipment_id):
    equipment = Equipment.query.get_or_404(equipment_id)
    changes = AssetChange.query.filter_by(equipment_id=equipment.id).order_by(AssetChange.id.desc()).limit(500).all()
    return render_template('assets/history.html', equipment=equipment, changes=changes)


@assets_bp.route('/zonas', methods=['GET', 'POST'])
@login_required
def area_map():
    """Liga cada zona de paros y responsables (Áreas) con su ubicación técnica: un solo árbol de planta.

    No mueve ni borra nada: sólo guarda la equivalencia. Con ella los paros y los avisos por zona se pueden cruzar con los
    equipos de esa ubicación."""
    from app.models.areas import Area
    from app.services.masters import fold
    areas = Area.query.order_by(Area.name).all()
    locations = AssetLocation.query.filter_by(is_active=True).order_by(AssetLocation.code).all()
    if request.method == 'POST':
        if not _can_edit():
            abort(403)
        valid = {loc.id for loc in locations}
        changed = 0
        for aid, lid in zip(request.form.getlist('area_id'), request.form.getlist('location_id')):
            area = db.session.get(Area, int(aid)) if aid.isdigit() else None
            new = int(lid) if lid.isdigit() and int(lid) in valid else None
            if area is not None and area.location_id != new:
                area.location_id = new
                changed += 1
        db.session.commit()
        flash(f'Equivalencias guardadas ({changed} cambio(s)).', 'success')
        return redirect(url_for('assets.area_map'))
    by_name = {fold(loc.name): loc.id for loc in locations}
    suggested = {a.id: by_name.get(fold(a.name)) for a in areas if not a.location_id}
    return render_template('assets/area_map.html', areas=areas, locations=locations, suggested=suggested, can_edit=_can_edit())


# ---------------------------------------------------------------------------------------------------------
# Catálogo de datos técnicos (lo que se captura en «Datos técnicos» del equipo)
# ---------------------------------------------------------------------------------------------------------
@assets_bp.route('/datos-tecnicos', methods=['GET', 'POST'])
@login_required
def tech_specs():
    from app.models.tech_spec import KINDS, TechSpec
    if request.method == 'POST':
        if not _can_edit():
            abort(403)
        spec = db.session.get(TechSpec, request.form.get('spec_id', type=int) or 0) or TechSpec()
        name = ' '.join((request.form.get('spec_name') or '').split())[:60]
        kind = request.form.get('spec_kind') if request.form.get('spec_kind') in dict(KINDS) else 'texto'
        if not name:
            flash('Escribe el nombre del dato.', 'danger')
            return redirect(url_for('assets.tech_specs'))
        dup = TechSpec.query.filter(func.lower(TechSpec.name) == name.lower(), TechSpec.id != (spec.id or 0)).first()
        if dup:
            flash(f'«{dup.name}» ya existe en el catálogo.', 'warning')
            return redirect(url_for('assets.tech_specs'))
        spec.name, spec.kind = name, kind
        spec.unit = (request.form.get('spec_unit') or '').strip()[:20] or None
        spec.category = (request.form.get('spec_category') or '').strip()[:60] or None
        spec.description = (request.form.get('spec_description') or '').strip()[:200] or None
        if request.form.get('toggle'):
            spec.is_active = not spec.is_active
        db.session.add(spec)
        db.session.commit()
        flash('Catálogo de datos técnicos actualizado.', 'success')
        return redirect(url_for('assets.tech_specs', tipo=request.args.get('tipo') or ''))
    kind = request.args.get('tipo') or ''
    q = TechSpec.query
    if kind:
        q = q.filter_by(kind=kind)
    rows = q.order_by(TechSpec.is_active.desc(), TechSpec.name).all()
    used = {}
    for (specs,) in db.session.query(Equipment.specs).filter(Equipment.specs.isnot(None)):
        for k in (specs or {}):
            used[k.lower()] = used.get(k.lower(), 0) + 1
    categories = sorted({c for (c,) in db.session.query(Equipment.category).filter(Equipment.category.isnot(None)) if c})
    edit = db.session.get(TechSpec, request.args.get('editar', type=int) or 0)
    return render_template('assets/tech_specs.html', rows=rows, kinds=KINDS, kind=kind, used=used, categories=categories, edit=edit,
                           can_edit=_can_edit())
