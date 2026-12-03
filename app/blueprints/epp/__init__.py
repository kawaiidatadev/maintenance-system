"""Equipo de protección personal (EPP): catálogo, exigencias por trabajo y entregas al personal."""
import os
from datetime import date, datetime

from flask import Blueprint, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required
from werkzeug.utils import secure_filename

from app import db

epp_bp = Blueprint('epp', __name__, url_prefix='/epp')

PHOTO_EXT = {'jpg', 'jpeg', 'png', 'webp', 'gif'}
DOC_EXT = {'pdf', 'jpg', 'jpeg', 'png', 'doc', 'docx', 'xls', 'xlsx'}


def _date(name):
    try:
        return datetime.strptime(request.form.get(name) or '', '%Y-%m-%d').date()
    except ValueError:
        return None


def _int(name):
    raw = (request.form.get(name) or '').strip()
    return int(raw) if raw.isdigit() else None


def _save_file(field, allowed, item_code):
    f = request.files.get(field)
    if not f or not f.filename:
        return None
    ext = f.filename.rsplit('.', 1)[-1].lower() if '.' in f.filename else ''
    if ext not in allowed:
        flash(f'Formato no permitido para {field}: {ext or "sin extensión"}.', 'warning')
        return None
    from app.storage import upload_dir
    name = secure_filename(f'{item_code}_{field}_{datetime.now():%Y%m%d%H%M%S}.{ext}')
    f.save(os.path.join(upload_dir('epp'), name))
    return f'uploads/epp/{name}'


@epp_bp.route('/')
@login_required
def index():
    from app.models.ppe import CATEGORIES, PPEItem
    cat = request.args.get('categoria') or ''
    q = PPEItem.query
    if cat:
        q = q.filter_by(category=cat)
    if request.args.get('ver') != 'todos':
        q = q.filter_by(is_active=True)
    items = q.order_by(PPEItem.category, PPEItem.name).all()
    return render_template('epp/index.html', items=items, categories=CATEGORIES, cat=cat, ver=request.args.get('ver') or '')


def _fill(item):
    from app.models.ppe import CATEGORIES
    item.name = ' '.join((request.form.get('name') or '').split())[:150]
    code = (request.form.get('code') or '').strip().upper()[:40]
    if code:
        item.code = code
    item.category = request.form.get('category') if request.form.get('category') in dict(CATEGORIES) else 'otro'
    item.description = (request.form.get('description') or '').strip() or None
    item.standard = (request.form.get('standard') or '').strip()[:100] or None
    item.supplier_id = _int('supplier_id')
    raw = (request.form.get('unit_cost') or '').replace(',', '').strip()
    try:
        item.unit_cost = float(raw) if raw else None
    except ValueError:
        item.unit_cost = None
    item.currency_code = request.form.get('currency_code') or None
    item.acquired_on, item.valid_until = _date('acquired_on'), _date('valid_until')
    item.life_months = _int('life_months')
    item.sizes = (request.form.get('sizes') or '').strip()[:200] or None
    item.components = (request.form.get('components') or '').strip() or None
    item.stock_qty = _int('stock_qty') or 0
    if not item.name:
        return 'Escribe el nombre del EPP.'
    if not item.code:
        return 'Escribe el código del EPP.'
    from app.models.ppe import PPEItem
    if PPEItem.query.filter(PPEItem.code == item.code, PPEItem.id != (item.id or 0)).first():
        return f'El código {item.code} ya existe.'
    return None


def _form(item):
    from app.models.currency import Currency
    from app.models.ppe import CATEGORIES
    from app.models.supplier import Supplier
    return render_template('epp/form.html', item=item, categories=CATEGORIES,
                           suppliers=Supplier.query.filter_by(is_active=True).order_by(Supplier.name).all(),
                           currencies=Currency.query.filter_by(is_active=True).all())


def _next_code():
    from app.models.ppe import PPEItem
    n = PPEItem.query.count() + 1
    while PPEItem.query.filter_by(code=f'EPP-{n:03d}').first():
        n += 1
    return f'EPP-{n:03d}'


@epp_bp.route('/nuevo', methods=['GET', 'POST'])
@login_required
def create():
    from app.models.ppe import PPEItem
    item = PPEItem(code=_next_code(), category='otro', currency_code='MXN')
    if request.method == 'POST':
        error = _fill(item)
        if error:
            flash(error, 'danger')
        else:
            item.photo_path = _save_file('photo', PHOTO_EXT, item.code) or item.photo_path
            item.document_path = _save_file('document', DOC_EXT, item.code) or item.document_path
            db.session.add(item)
            db.session.commit()
            flash(f'EPP {item.code} · {item.name} registrado.', 'success')
            return redirect(url_for('epp.view', item_id=item.id))
    return _form(item)


@epp_bp.route('/<int:item_id>/editar', methods=['GET', 'POST'])
@login_required
def edit(item_id):
    from app.models.ppe import PPEItem
    item = PPEItem.query.get_or_404(item_id)
    if request.method == 'POST':
        error = _fill(item)
        if error:
            db.session.rollback()
            flash(error, 'danger')
        else:
            item.photo_path = _save_file('photo', PHOTO_EXT, item.code) or item.photo_path
            item.document_path = _save_file('document', DOC_EXT, item.code) or item.document_path
            db.session.commit()
            flash('EPP actualizado.', 'success')
            return redirect(url_for('epp.view', item_id=item.id))
    return _form(item)


@epp_bp.route('/<int:item_id>')
@login_required
def view(item_id):
    from app.core.models import Profile
    from app.models.equipment import Equipment
    from app.models.frequency_group import FrequencyGroup
    from app.models.ppe import TARGETS, PPEItem
    from app.models.user import User
    item = PPEItem.query.get_or_404(item_id)
    groups = FrequencyGroup.query.filter_by(is_active=True).order_by(FrequencyGroup.name).all()
    activities = [(g, a) for g in groups for a in g.activities if a.is_active]
    return render_template('epp/view.html', item=item, targets=TARGETS, today=date.today(),
                           equipments=Equipment.query.filter(Equipment.status != 'Retirado').order_by(Equipment.code).all(),
                           groups=groups, activities=activities, profiles=Profile.query.order_by(Profile.name).all(),
                           users=User.query.filter(User.is_active.is_(True)).order_by(User.full_name, User.username).all())


@epp_bp.route('/<int:item_id>/activo', methods=['POST'])
@login_required
def toggle(item_id):
    from app.models.ppe import PPEItem
    item = PPEItem.query.get_or_404(item_id)
    item.is_active = not item.is_active
    db.session.commit()
    flash('EPP reactivado.' if item.is_active else 'EPP dado de baja; su historial de entregas se conserva.', 'info')
    return redirect(url_for('epp.view', item_id=item.id))


@epp_bp.route('/<int:item_id>/exigir', methods=['POST'])
@login_required
def requirement_add(item_id):
    """Exige el EPP en un equipo, una gama, una actividad o a un perfil."""
    from app.models.ppe import PPEItem, PPERequirement
    item = PPEItem.query.get_or_404(item_id)
    target = request.form.get('target')
    req = PPERequirement(ppe_id=item.id, notes=(request.form.get('req_notes') or '').strip()[:200] or None)
    if target == 'equipment':
        req.equipment_id = _int('req_equipment')
    elif target == 'group':
        req.group_id = _int('req_group')
    elif target == 'activity':
        req.activity_id = _int('req_activity')
    elif target == 'profile':
        req.profile_key = (request.form.get('req_profile') or '').strip()[:40] or None
    if not (req.equipment_id or req.group_id or req.activity_id or req.profile_key):
        flash('Elige dónde se exige el EPP.', 'warning')
        return redirect(url_for('epp.view', item_id=item.id))
    db.session.add(req)
    db.session.commit()
    flash(f'Ahora se exige en: {req.target_label}.', 'success')
    return redirect(url_for('epp.view', item_id=item.id) + '#exigencias')


@epp_bp.route('/exigencia/<int:req_id>/quitar', methods=['POST'])
@login_required
def requirement_remove(req_id):
    from app.core.access import audit
    from app.models.ppe import PPERequirement
    req = PPERequirement.query.get_or_404(req_id)
    item_id = req.ppe_id
    audit('ppe', 'Exigencia de EPP quitada', f'{req.item.code}: {req.target_label}')
    db.session.delete(req)
    db.session.commit()
    flash('Exigencia quitada.', 'info')
    return redirect(url_for('epp.view', item_id=item_id) + '#exigencias')


@epp_bp.route('/<int:item_id>/entregar', methods=['POST'])
@login_required
def assignment_add(item_id):
    from dateutil.relativedelta import relativedelta
    from app.models.ppe import PPEAssignment, PPEItem
    item = PPEItem.query.get_or_404(item_id)
    user_id = _int('assign_user')
    qty = _int('assign_qty') or 1
    if not user_id:
        flash('Elige a quién se entrega.', 'warning')
        return redirect(url_for('epp.view', item_id=item.id))
    delivered = _date('assign_date') or date.today()
    until = _date('assign_until') or (delivered + relativedelta(months=item.life_months) if item.life_months else None)
    db.session.add(PPEAssignment(ppe_id=item.id, user_id=user_id, size=(request.form.get('assign_size') or '').strip()[:20] or None,
                                 quantity=qty, delivered_on=delivered, valid_until=until,
                                 notes=(request.form.get('assign_notes') or '').strip()[:200] or None, delivered_by_id=current_user.id))
    if item.stock_qty:
        item.stock_qty = max(0, item.stock_qty - qty)
    db.session.commit()
    flash('Entrega registrada.', 'success')
    return redirect(url_for('epp.view', item_id=item.id) + '#entregas')


@epp_bp.route('/entrega/<int:assignment_id>/devolver', methods=['POST'])
@login_required
def assignment_return(assignment_id):
    from app.models.ppe import PPEAssignment
    a = PPEAssignment.query.get_or_404(assignment_id)
    a.returned_on = date.today()
    db.session.commit()
    flash('Devolución registrada.', 'info')
    return redirect(url_for('epp.view', item_id=a.ppe_id) + '#entregas')


@epp_bp.app_context_processor
def _ppe_helpers():
    def ppe_required(equipment=None, group=None, activity=None, user=None):
        try:
            from app.models.ppe import required_for
            return required_for(equipment, group, activity, user)
        except Exception:   # noqa: BLE001 - base sin tablas de EPP
            return []
    return {'ppe_required': ppe_required}
