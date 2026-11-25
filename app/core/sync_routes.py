"""Estado de la conexión con los datos y operaciones pendientes de esta computadora."""
import os

from flask import abort, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required

from app.core import offline
from app.core.routes import config_bp
from app.services import netinfo


@config_bp.route('/sync', methods=['GET', 'POST'])
@login_required
def sync():
    import config
    import data_paths
    is_admin = current_user.role == 'admin'
    on_host = netinfo.is_host_request(request.remote_addr)
    if request.method == 'POST':
        action = request.form.get('action')
        if action == 'send':
            if offline.is_offline():
                flash('Sigue sin conexión; se enviarán solos cuando vuelva.', 'warning')
            else:
                result = offline.sync_all()
                flash('Resultado: ' + (', '.join(f'{offline.STATES[k][0].lower()}: {n}' for k, n in result.items())
                                       or 'no había pendientes') + '.', 'info')
        elif action in ('retry', 'discard'):
            if offline.is_offline():
                flash('Disponible cuando vuelva la conexión.', 'warning')
                return redirect(url_for('config.sync'))
            op_id = request.form.get('op_id') or ''
            try:
                item = offline.load_item(op_id)
            except (OSError, ValueError):
                abort(404)
            if not (is_admin or item['username'].lower() == current_user.username.lower()):
                abort(403)
            if action == 'discard':
                offline.discard(op_id, current_user)
                flash('Descartado. La captura se conserva 30 días en esta computadora.', 'success')
            elif item['state'] in ('conflicto', 'error', 'pendiente'):
                offline._set(op_id, state='pendiente')
                result = offline.sync_all(only=op_id)
                flash('Reintento: ' + (', '.join(offline.STATES[k][0].lower() for k in result) or 'sin cambios') + '.', 'info')
        elif action == 'paths':
            if not (is_admin and on_host):
                abort(403)
            alternates = [p.strip() for p in (request.form.get('data_alternates') or '').splitlines() if p.strip()]
            pairs = [p.strip() for p in (request.form.get('server_aliases') or '').splitlines() if p.strip()]
            bad = [p for p in alternates if not data_paths.is_unc(p)] + [p for p in pairs if '=' not in p]
            if bad:
                flash('Revisa el formato de: ' + ', '.join(bad), 'danger')
                return redirect(url_for('config.sync'))
            # Sólo se aceptan rutas que hoy lleven a la MISMA carpeta de datos
            known = data_paths.load_cache(config.LOCAL_DIR).get('identity')
            other = []
            for p in alternates:
                info = data_paths.probe(p)
                if info['ok'] and info['exists'] and known and info['identity'] != known:
                    other.append(p)
            if other:
                flash('No se guardó: ' + ', '.join(other) + ' es otra carpeta, no la misma por otra dirección.', 'danger')
                return redirect(url_for('config.sync'))
            netinfo.save_values({'SAMI_DATA_ALTERNATES': ';'.join(alternates), 'SAMI_SERVER_ALIASES': ';'.join(pairs)})
            from app.core.access import audit
            audit('settings', 'Rutas de datos alternas', '; '.join(alternates + pairs))
            flash('Guardado. Se usará la próxima vez que SAMI busque la carpeta.', 'success')
        return redirect(url_for('config.sync'))
    rows = offline.items()
    if not is_admin:
        rows = [r for r in rows if r['username'].lower() == current_user.username.lower()]
    if request.args.get('probar'):
        paths = [data_paths.probe(p, timeout=4) for p in data_paths.candidates(config.DATA_PRIMARY)]
    else:
        paths = config.DATA_STATE['tried']
    return render_template('config/sync.html', rows=list(reversed(rows)), states=offline.STATES, kinds=offline.KINDS,
                           mirror=offline.mirror_info(), paths=paths, current=config.DATA_DIR, primary=config.DATA_PRIMARY,
                           network=config.DATA_IS_NETWORK or config.DATA_OFFLINE, can_paths=is_admin and on_host,
                           known=data_paths.load_cache(config.LOCAL_DIR).get('identity'),
                           alternates=(os.environ.get('SAMI_DATA_ALTERNATES') or '').replace(';', '\n'),
                           alias_text=os.environ.get('SAMI_SERVER_ALIASES', data_paths.DEFAULT_ALIASES).replace(';', '\n'),
                           offline_now=offline.is_offline())
