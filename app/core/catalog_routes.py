"""Administración de las listas de valores."""
from flask import abort, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required

from app import db
from app.core import catalogs
from app.core.routes import config_bp, require


@config_bp.route('/lists', methods=['GET', 'POST'])
@login_required
def catalog_lists():
    require('ver')
    key = request.args.get('lista') or request.form.get('lista') or catalogs.LISTS[0].key
    if key not in catalogs.BY_KEY:
        abort(404)
    if request.method == 'POST':
        require('configurar')
        action, value = request.form.get('action'), request.form.get('value') or ''
        try:
            if action == 'add':
                catalogs.add(key, request.form.get('new_value'), current_user)
                flash('Valor agregado.', 'success')
            elif action == 'rename':
                n = catalogs.rename(key, value, request.form.get('new_value'), bool(request.form.get('apply_records')),
                                    current_user)
                flash(f'Corregido. {n} registro(s) actualizados.' if n else 'Corregido en la lista.', 'success')
            elif action == 'merge':
                target = request.form.get('target')
                total = 0
                for old in request.form.getlist('values'):
                    if old != target:
                        total += catalogs.rename(key, old, target, True, current_user)
                flash(f'Unificados en «{target}». {total} registro(s) actualizados; antes se guardó un respaldo.', 'success')
            elif action in ('hide', 'show'):
                catalogs.set_active(key, value, action == 'show', current_user)
            elif action == 'delete':
                catalogs.remove(key, value, current_user)
                flash('Valor borrado.', 'success')
        except ValueError as exc:
            db.session.rollback()
            flash(str(exc), 'danger')
        return redirect(url_for('config.catalog_lists', lista=key))
    lista = catalogs.BY_KEY[key]
    return render_template('config/catalogs.html', lists=catalogs.LISTS, lista=lista, rows=catalogs.rows(key),
                           duplicates=catalogs.duplicates(key))
