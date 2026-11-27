"""Unidades de medida estandarizadas: alta, corrección, alias, activar/ocultar y estandarizar lo ya capturado."""
from flask import flash, jsonify, redirect, render_template, request, url_for
from flask_login import current_user, login_required

from app import db
from app.core.access import audit
from app.core.catalogs import fold
from app.core.routes import config_bp, require


@config_bp.route('/unidades', methods=['GET', 'POST'])
@login_required
def units():
    from app.core.settings_schema import cfg
    from app.models.unit import MAGNITUDES, UnitOfMeasure
    from app.services import units as svc
    require('ver')
    if request.method == 'POST':
        require('configurar')
        action = request.form.get('action')
        try:
            if action in ('add', 'edit'):
                code = ' '.join((request.form.get('unit_code') or '').split())[:20]
                name = ' '.join((request.form.get('unit_name') or '').split())[:80]
                if not code or not name:
                    raise ValueError('Escribe la abreviatura y el nombre.')
                unit = db.session.get(UnitOfMeasure, int(request.form.get('unit_id') or 0)) if action == 'edit' else None
                clash = svc.find(code)
                if clash and (unit is None or clash.id != unit.id) and fold(clash.code) == fold(code):
                    raise ValueError(f'Ya existe como «{clash.label}».')
                if unit is None:
                    unit = UnitOfMeasure(is_system=False)
                    db.session.add(unit)
                unit.code, unit.name = code, name
                unit.magnitude = request.form.get('magnitude') if request.form.get('magnitude') in dict(MAGNITUDES) else 'otra'
                unit.is_measurement = bool(request.form.get('is_measurement'))
                unit.aliases = ','.join(a.strip() for a in (request.form.get('aliases') or '').split(',') if a.strip())[:2000]
                db.session.commit()
                audit('units', 'Unidad de medida guardada', unit.label)
                flash(f'Unidad «{unit.label}» guardada.', 'success')
            elif action in ('hide', 'show'):
                unit = db.session.get(UnitOfMeasure, int(request.form.get('unit_id') or 0))
                if unit:
                    unit.is_active = action == 'show'
                    db.session.commit()
                    audit('units', 'Unidad ' + ('visible' if unit.is_active else 'oculta'), unit.label)
            elif action == 'standardize':
                changed, backup_name = svc.standardize_records(current_user)
                flash(f'{changed} refacción(es) con su unidad oficial.' + (f' Respaldo: {backup_name}.' if backup_name else ''),
                      'success' if changed else 'info')
        except ValueError as exc:
            db.session.rollback()
            flash(str(exc), 'danger')
        return redirect(url_for('config.units'))
    rows = UnitOfMeasure.query.order_by(UnitOfMeasure.magnitude, UnitOfMeasure.name).all()
    return render_template('config/units.html', rows=rows, magnitudes=MAGNITUDES, pending=svc.records_to_standardize(),
                           photo_rule=cfg(svc.PHOTO_SETTING))


@config_bp.route('/unidades/nueva', methods=['POST'])
@login_required
def unit_quick_add():
    """Alta rápida desde el botón + de una lista desplegable (responde JSON)."""
    from app.models.unit import UnitOfMeasure
    from app.services import units as svc
    require('configurar')
    code = ' '.join((request.form.get('value') or '').split())[:20]
    if not code:
        return jsonify(ok=False, error='Escribe la unidad.'), 400
    found = svc.find(code)
    if found:
        return jsonify(ok=True, value=found.code, label=found.label, existed=True)
    unit = UnitOfMeasure(code=code, name=code, magnitude='otra', is_measurement=False, is_system=False)
    db.session.add(unit)
    db.session.commit()
    audit('units', 'Unidad de medida agregada', code)
    return jsonify(ok=True, value=unit.code, label=unit.label)
