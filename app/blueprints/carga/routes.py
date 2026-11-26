"""Pantallas de carga masiva: catálogos, plantilla, vista previa y confirmación."""
import io
import os
import re
import time
import uuid

from flask import abort, current_app, flash, redirect, render_template, request, send_file, url_for
from flask_login import current_user, login_required

from app.blueprints.carga import carga_bp
from app.blueprints.carga.framework import REGISTRY, apply, build_template, validate
from app.core.access import can

XLSX = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'


def _importer(key):
    importer = REGISTRY.get(key)
    if importer is None:
        abort(404)
    if not can(current_user, importer.module, 'ver'):
        abort(403)
    return importer


def _can_load(importer):
    return can(current_user, importer.module, 'crear') and can(current_user, importer.module, 'editar')


def _audit(action, details):
    try:
        from app.core.access import audit
        audit('carga', action, details)
    except Exception:
        pass


def _tmp_dir():
    folder = os.path.join(current_app.config.get('UPLOAD_FOLDER') or os.environ.get('SAMI_LOCAL_DIR', '.'), '_carga')
    os.makedirs(folder, exist_ok=True)
    limit = time.time() - 86400          # archivos de vistas previas de más de un día
    for name in os.listdir(folder):
        try:
            if os.path.getmtime(os.path.join(folder, name)) < limit:
                os.remove(os.path.join(folder, name))
        except OSError:
            pass
    return folder


def _tmp_path(token):
    if not re.fullmatch(r'[0-9a-f]{32}', token or ''):
        abort(400)
    return os.path.join(_tmp_dir(), f'{current_user.id}_{token}.xlsx')


@carga_bp.route('/')
@login_required
def index():
    items = [(imp, _can_load(imp)) for imp in REGISTRY.values() if can(current_user, imp.module, 'ver')]
    if not items:
        abort(403)
    return render_template('carga/index.html', items=items)


@carga_bp.route('/<key>/plantilla.xlsx')
@login_required
def template(key):
    importer = _importer(key)
    with_data = request.args.get('datos') == '1'
    buf = io.BytesIO()
    build_template(importer, with_data=with_data).save(buf)
    buf.seek(0)
    name = f"{'datos' if with_data else 'plantilla'}_{importer.key}.xlsx"
    return send_file(buf, download_name=name, as_attachment=True, mimetype=XLSX)


@carga_bp.route('/<key>', methods=['GET', 'POST'])
@login_required
def upload(key):
    importer = _importer(key)
    if not _can_load(importer):
        abort(403)
    if request.method == 'GET':
        return render_template('carga/upload.html', importer=importer)
    upload_file = request.files.get('archivo')
    if not upload_file or not upload_file.filename.lower().endswith(('.xlsx', '.xlsm')):
        flash('Sube un archivo de Excel (.xlsx). Si lo tienes en .xls o .csv, ábrelo en Excel y guárdalo como .xlsx.', 'danger')
        return redirect(url_for('carga.upload', key=key))
    token = uuid.uuid4().hex
    path = _tmp_path(token)
    upload_file.save(path)
    try:
        with open(path, 'rb') as fh:
            preview = validate(importer, fh)
    except Exception as exc:
        current_app.logger.exception('Carga %s: archivo ilegible', key)
        os.remove(path)
        flash(f'No se pudo leer el archivo: {exc.__class__.__name__}. Verifica que sea la plantilla de SAMI en .xlsx.', 'danger')
        return redirect(url_for('carga.upload', key=key))
    if not preview['rows']:
        os.remove(path)
        flash('El archivo no tiene filas con datos debajo de los encabezados.', 'warning')
        return redirect(url_for('carga.upload', key=key))
    return render_template('carga/preview.html', importer=importer, preview=preview, token=token,
                           filename=upload_file.filename)


@carga_bp.route('/<key>/confirmar', methods=['POST'])
@login_required
def confirm(key):
    importer = _importer(key)
    if not _can_load(importer):
        abort(403)
    path = _tmp_path(request.form.get('token'))
    if not os.path.exists(path):
        flash('La vista previa expiró. Vuelve a subir el archivo.', 'warning')
        return redirect(url_for('carga.upload', key=key))
    with open(path, 'rb') as fh:
        preview = validate(importer, fh)      # se valida de nuevo: los datos pudieron cambiar mientras tanto
    valid = preview['counts']['nuevo'] + preview['counts']['actualizar']
    if not valid:
        flash('No hay filas válidas para guardar.', 'warning')
        return redirect(url_for('carga.upload', key=key))
    try:
        from app.core.backup import create_backup
        backup = create_backup(kind='pre-carga', user=current_user, include_files=False,
                               notes=f'Antes de la carga masiva de {importer.title}')
    except Exception as exc:
        current_app.logger.exception('Respaldo previo a la carga')
        flash(f'No se guardó nada: no se pudo hacer el respaldo previo ({exc}).', 'danger')
        return redirect(url_for('carga.upload', key=key))
    try:
        created, updated = apply(importer, preview, {'user_id': current_user.id})
    except Exception as exc:
        current_app.logger.exception('Carga %s', key)
        flash(f'No se guardó nada (se deshizo toda la carga): {exc}', 'danger')
        return redirect(url_for('carga.upload', key=key))
    finally:
        try:
            os.remove(path)
        except OSError:
            pass
    skipped = preview['counts']['error']
    _audit(f'Carga masiva: {importer.title}',
           f'{created} nuevos, {updated} actualizados, {skipped} con error; respaldo {os.path.basename(backup)}')
    flash(f'{importer.title}: {created} nuevos y {updated} actualizados.'
          + (f' {skipped} fila(s) con error no se cargaron.' if skipped else '')
          + f' Respaldo previo: {os.path.basename(backup)}.', 'success')
    target = importer.list_endpoint
    try:
        return redirect(url_for(target)) if target else redirect(url_for('carga.index'))
    except Exception:
        return redirect(url_for('carga.index'))


@carga_bp.app_context_processor
def _carga_context():
    return {'carga_catalogs': REGISTRY}
