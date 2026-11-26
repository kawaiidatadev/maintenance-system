"""Configuración de etiquetas automáticas y consulta de estados."""
from flask import flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required

from app import db
from app.core import states
from app.core.access import audit
from app.core.routes import config_bp, require

COLORS = ('danger', 'warning', 'info', 'primary', 'success', 'secondary', 'dark')


@config_bp.route('/etiquetas', methods=['GET', 'POST'])
@login_required
def tags():
    require('ver')
    if request.method == 'POST':
        require('configurar')
        key = request.form.get('key')
        if key not in states.TAG_BY_KEY:
            flash('Etiqueta desconocida.', 'danger')
            return redirect(url_for('config.tags'))
        rule = db.session.get(states.TagRule, key) or states.TagRule(key=key)
        rule.label = (request.form.get('label') or '').strip()[:60] or None
        rule.color = request.form.get('color') if request.form.get('color') in COLORS else None
        icon = (request.form.get('icon') or '').strip()
        rule.icon = icon if icon.startswith('fa-') and len(icon) < 40 else None
        try:
            rule.priority = int(request.form.get('priority') or states.TAG_BY_KEY[key].priority)
            rule.param = int(request.form['param']) if request.form.get('param') else None
        except ValueError:
            flash('Prioridad y parámetro deben ser números enteros.', 'danger')
            return redirect(url_for('config.tags'))
        if rule.param is not None and not 0 <= rule.param <= 3650:
            flash('El parámetro debe estar entre 0 y 3650.', 'danger')
            return redirect(url_for('config.tags'))
        rule.visible = bool(request.form.get('visible'))
        rule.active = bool(request.form.get('active'))
        db.session.add(rule)
        db.session.commit()
        audit('settings', 'Etiqueta modificada', f'{key}: {rule.label or "(original)"} · activa={rule.active} · parámetro={rule.param}')
        flash('Etiqueta guardada.', 'success')
        return redirect(url_for('config.tags'))
    return render_template('config/tags.html', items=states.effective_tags(), labels=states.ENTITY_LABELS, colors=COLORS,
                           states=states.STATES, transitions=states.TRANSITIONS, can_edit=current_user.can('settings', 'configurar'))
