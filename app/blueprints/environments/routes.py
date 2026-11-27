"""Entornos y bases de datos: Producción, Pruebas y Capacitación."""
import os

from flask import abort, current_app, flash, jsonify, redirect, render_template, request, url_for
from flask_login import current_user, login_required

from app.blueprints.environments import environments_bp
from app.core import environments as envs

COPY_PHRASE = 'COPIAR PRODUCCION'


def _require_admin():
    from app.core.access import can
    if current_user.role != 'admin' or not can(current_user, 'settings', 'configurar'):
        abort(403)


def _audit(action, details):
    try:
        from app.core.access import audit
        audit('environments', action, details)
    except Exception:
        pass


@environments_bp.app_context_processor
def _environment_context():
    try:
        cur = envs.current()
        return {
            'sami_env': cur,
            'sami_envs': envs.all(),
            'env_title_suffix': '' if cur['is_production'] else f" · {cur['label'].upper()}",
        }
    except Exception:
        return {'sami_env': None, 'sami_envs': [], 'env_title_suffix': ''}


@environments_bp.route('/')
@login_required
def index():
    from app.core.access import can
    if not can(current_user, 'settings', 'ver'):
        abort(403)
    cards = [envs.stats(e['key']) for e in envs.all()]
    return render_template('environments/index.html', cards=cards, copy_phrase=COPY_PHRASE,
                           is_admin=current_user.role == 'admin', sqlite=envs.uses_sqlite())


def go(key):
    """Cambiar de entorno: lo arranca en esta PC si no corre y redirige a su dirección.

    Se registra como endpoint de aplicación ('env_go', fuera del módulo de configuración) para
    que cualquier usuario autenticado pueda cambiar de entorno."""
    try:
        env = envs.get(key)
    except StopIteration:
        abort(404)
    if env['key'] == envs.current()['key']:
        return redirect(url_for('dashboard.index'))
    if envs.is_running(env['key'], timeout=1.5):
        return redirect(envs.url_for_env(env['key']))
    try:
        envs.spawn(env['key'])
    except Exception as exc:
        current_app.logger.exception('No se pudo lanzar el entorno %s', env['key'])
        flash(f"No se pudo encender {env['label']}: {exc}", 'danger')
        return redirect(request.referrer or url_for('dashboard.index'))
    # No se bloquea la petición: la página consulta el estado y entra sola cuando responde.
    log_dir = os.path.join(os.environ.get('SAMI_LOCAL_DIR', ''), 'logs')
    return render_template('environments/starting.html', env=env, target=envs.url_for_env(env['key']),
                           log_dir=log_dir)


def status(key):
    try:
        env = envs.get(key)
    except StopIteration:
        abort(404)
    return jsonify(running=envs.is_running(env['key'], timeout=1.5), url=envs.url_for_env(env['key']))


@environments_bp.record_once
def _register_app_routes(state):
    state.app.add_url_rule('/env/<key>', 'env_go', login_required(go))
    state.app.add_url_rule('/env/<key>/estado', 'env_status', login_required(status))


@environments_bp.route('/<key>/copy', methods=['POST'])
@login_required
def copy_from_production(key):
    _require_admin()
    env = envs.get(key)
    if env['is_production']:
        flash('Nunca se copian datos hacia Producción.', 'danger')
        return redirect(url_for('environments.index'))
    if (request.form.get('phrase') or '').strip().upper() != COPY_PHRASE:
        flash(f'Escribe exactamente: {COPY_PHRASE}', 'danger')
        return redirect(url_for('environments.index'))
    try:
        backup = envs.copy_production_to(env['key'])
    except envs.EnvironmentError_ as exc:
        flash(str(exc), 'danger')
        return redirect(url_for('environments.index'))
    except Exception as exc:
        current_app.logger.exception('Error copiando producción')
        flash(f'No se pudo copiar: {exc}', 'danger')
        return redirect(url_for('environments.index'))
    _audit(f"Copia Producción → {env['label']}",
           f"Respaldo previo del destino: {os.path.basename(backup) if backup else 'no había datos'}")
    flash(f"Datos de Producción copiados a {env['label']}. "
          + (f'Respaldo previo: {os.path.basename(backup)}. ' if backup else '')
          + ('Si ese entorno estaba abierto, ciérralo y vuelve a abrirlo.' if envs.is_running(env['key'], 1) else ''),
          'success')
    return redirect(url_for('environments.index'))


@environments_bp.route('/<key>/reset', methods=['POST'])
@login_required
def reset(key):
    _require_admin()
    env = envs.get(key)
    expected = f"RESTABLECER {env['label'].upper()}"
    if env['is_production']:
        flash('Producción no se restablece desde aquí.', 'danger')
        return redirect(url_for('environments.index'))
    if (request.form.get('phrase') or '').strip().upper() != expected:
        flash(f'Escribe exactamente: {expected}', 'danger')
        return redirect(url_for('environments.index'))
    try:
        backup = envs.reset_environment(env['key'])
    except envs.EnvironmentError_ as exc:
        flash(str(exc), 'danger')
        return redirect(url_for('environments.index'))
    except Exception as exc:
        current_app.logger.exception('Error restableciendo entorno')
        flash(f'No se pudo restablecer: {exc}', 'danger')
        return redirect(url_for('environments.index'))
    _audit(f"Entorno {env['label']} restablecido",
           f"Respaldo previo: {os.path.basename(backup) if backup else 'no había datos'}")
    flash(f"Entorno {env['label']} restablecido: al abrirlo se creará una base limpia.", 'success')
    return redirect(url_for('environments.index'))


@environments_bp.route('/<key>/stop', methods=['POST'])
@login_required
def stop(key):
    _require_admin()
    env = envs.get(key)
    try:
        count = envs.stop(env['key'])
    except ValueError as exc:
        flash(str(exc), 'danger')
        return redirect(url_for('environments.index'))
    _audit(f"Entorno {env['label']} detenido", f'{count} proceso(s) en esta PC')
    flash(f"Entorno {env['label']} detenido en esta PC.", 'info')
    return redirect(url_for('environments.index'))


@environments_bp.route('/datos-ejemplo', methods=['GET', 'POST'])
@login_required
def sample_data():
    """Pruebas y Capacitación: generar una planta de ejemplo según la situación que se quiera simular."""
    from app.services import sample_data as sd
    if current_user.role != 'admin':
        abort(403)
    if not sd.allowed():
        flash('Los datos de ejemplo sólo se cargan en Pruebas o Capacitación. Cambia de entorno con el selector de arriba.', 'warning')
        return redirect(url_for('environments.index'))
    if request.method == 'POST':
        opts = sd.Options.from_form(request.form)
        try:
            from app.core.backup import create_backup
            backup = create_backup(kind='pre-ejemplo', user=current_user, include_files=False,
                                   notes=f'Antes de cargar datos de ejemplo ({sd.SCENARIOS[opts.scenario][0]})')
        except Exception as exc:
            current_app.logger.exception('Respaldo previo a datos de ejemplo')
            flash(f'No se cargó nada: no se pudo hacer el respaldo previo ({exc}).', 'danger')
            return redirect(url_for('environments.sample_data'))
        try:
            summary = sd.generate(opts, current_user)
        except Exception as exc:
            from app import db
            db.session.rollback()
            current_app.logger.exception('Datos de ejemplo')
            reason = str(getattr(exc, 'orig', None) or exc).splitlines()[0][:160]
            flash(f'No se pudieron generar los datos de ejemplo y no se guardó nada ({reason}). '
                  'El detalle quedó en la bitácora del servidor; el respaldo previo está en Respaldos.', 'danger')
            return redirect(url_for('environments.sample_data'))
        main = [k for k in ('equipos', 'avisos', 'órdenes cerradas', 'órdenes abiertas', 'preventivos ejecutados',
                            'servicios externos', 'consumos de material', 'registros de autónomo') if summary.get(k)]
        detail = f"{summary.get('total', 0)} registros: " + ', '.join(f'{summary[k]} {k}' for k in main)
        _audit('Datos de ejemplo cargados', f"{sd.SCENARIOS[opts.scenario][0]}: {detail}; respaldo {os.path.basename(backup)}")
        flash(f"Planta de ejemplo «{sd.SCENARIOS[opts.scenario][0]}» lista (códigos {summary['prefijo']}…): {detail}.", 'success')
        return redirect(url_for('dashboard.index'))
    return render_template('environments/sample_data.html', sd=sd, empty=sd.is_empty())
