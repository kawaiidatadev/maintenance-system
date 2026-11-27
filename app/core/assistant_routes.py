"""Rutas del asistente: la pregunta de la burbuja (cualquier usuario) y la pantalla de configuración/prueba."""
import json
import os
import sys

from flask import flash, jsonify, redirect, render_template, request, url_for
from flask_login import current_user, login_required

from app.core.routes import config_bp, require


SUGGESTIONS = ('¿Cómo vamos hoy?', '¿Qué preventivos están vencidos?', '¿Qué refacciones están bajo mínimo?',
               '¿Qué equipos fallan más?', '¿Cómo doy de alta un equipo?')


def install(app):
    @app.context_processor
    def _assistant_context():
        if not getattr(current_user, 'is_authenticated', False):
            return {'sami_assistant': None}
        try:
            from app.services import assistant
            conf = assistant.settings()
            if not conf['enabled']:
                return {'sami_assistant': None}
            return {'sami_assistant': {'url': url_for('assistant_ask'), 'label': assistant.provider_label(conf),
                                       'suggestions': list(SUGGESTIONS)}}
        except Exception:      # noqa: BLE001
            return {'sami_assistant': None}

    @app.route('/asistente/preguntar', methods=['POST'], endpoint='assistant_ask')
    @login_required
    def assistant_ask():
        from app.services import assistant
        conf = assistant.settings()
        if not conf['enabled']:
            return jsonify(ok=False, error='El asistente está desactivado por el administrador.'), 403
        if not assistant.allowed_rate(current_user.id):
            return jsonify(ok=False, error='Muchas preguntas seguidas; espera un minuto.'), 429
        data = request.get_json(silent=True) or {}
        question = (data.get('q') or '').strip()
        if not question:
            return jsonify(ok=False, error='Escribe tu pregunta.'), 400
        history = [h for h in (data.get('history') or []) if isinstance(h, dict)][-10:]
        try:
            result = assistant.ask(question, current_user, history, page=(data.get('page') or '')[:200])
        except Exception:      # noqa: BLE001 - la burbuja nunca debe romper la pantalla
            app.logger.exception('Asistente')
            return jsonify(ok=False, error='No pude contestar en este momento.'), 500
        return jsonify(ok=True, **result)


def mcp_command():
    """Cómo arranca el servidor MCP en esta PC (para copiarlo a la configuración de Claude Desktop)."""
    if getattr(sys, 'frozen', False):
        return sys.executable, ['--mcp']
    root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    return sys.executable, [os.path.join(root, 'sami_server.py'), '--mcp']


@config_bp.route('/asistente', methods=['GET', 'POST'])
@login_required
def assistant():
    from app.services import assistant as svc
    require('ver')
    test = None
    if request.method == 'POST':
        require('configurar')
        try:
            answer = svc.complete('Contesta sólo con la palabra: listo', system='Eres una prueba de conexión.', max_tokens=20)
            test = ('success', f'Conexión correcta con {svc.provider_label()}. Respuesta: «{answer[:80]}».')
        except svc.AIError as exc:
            test = ('danger', str(exc))
    command, args = mcp_command()
    snippet = json.dumps({'mcpServers': {'sami': {'command': command, 'args': args}}}, indent=2, ensure_ascii=False)
    return render_template('config/assistant.html', conf=svc.settings(), label=svc.provider_label(), test=test,
                           snippet=snippet, mcp_tools=_mcp_tools(), mcp_enabled=_mcp_enabled())


def _mcp_tools():
    try:
        from app.mcp_server import TOOLS
        return [(t['name'], t['description']) for t in TOOLS]
    except Exception:          # noqa: BLE001
        return []


def _mcp_enabled():
    from app.core.settings_schema import cfg
    return bool(cfg('ai.mcp_enabled'))
