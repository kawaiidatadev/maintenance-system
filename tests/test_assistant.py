"""Asistente de SAMI: modo local sin IA, proveedores opcionales (OpenAI compatible / Claude), burbuja y MCP."""
import io
import json


def _ask(client, q):
    return client.post('/asistente/preguntar', json={'q': q}).get_json()


def test_local_answers_with_real_data(app, admin_client, plant):
    from app import db
    from app.blueprints.spare_parts.models import InventoryStock
    stock = InventoryStock.query.filter_by(spare_part_id=plant['grease']).first()
    stock.minimum_stock, stock.current_stock = 20, 3
    db.session.commit()
    res = _ask(admin_client, '¿Qué refacciones están bajo mínimo?')
    assert res['ok'] and res['source'] == 'local' and 'CON-0001' in res['answer']
    assert 'Grasa EP2' in _ask(admin_client, '¿cuánta grasa queda?')['answer']
    eq = _ask(admin_client, '¿cómo está la PR-01?')
    assert 'PR-01' in eq['answer'] and eq['links']
    howto = _ask(admin_client, '¿Cómo doy de alta un equipo?')
    assert howto['ok'] and howto['answer']
    assert 'Puedo' in _ask(admin_client, 'hola')['answer']
    assert _ask(admin_client, 'xyzzy plugh')['ok']                      # siempre contesta algo


def test_answers_respect_permissions(app, client, plant):
    from conftest import login
    from app.services import assistant
    from app.models.user import User
    login(client, 'tecnico1', 'Tec123!')
    tech = User.query.filter_by(username='tecnico1').first()
    assert 'refacciones_bajo_minimo' in assistant.summary(tech)        # el técnico sí ve inventario
    viewer = type('V', (), {'can': lambda self, m, a='ver': m == 'equipment'})()
    assert assistant.open_orders(viewer) == [] and assistant.low_stock(viewer) == []


def test_bubble_everywhere_but_not_in_windows_and_can_be_disabled(app, admin_client):
    from app.models.setting import Setting
    page = admin_client.get('/').get_data(as_text=True)
    assert 'SAMI_ASSISTANT' in page and 'assistant.js' in page and 'samiAssistantToggle' in page
    inside = admin_client.get('/equipment/', headers={'Sec-Fetch-Dest': 'iframe'}).get_data(as_text=True)
    assert 'SAMI_ASSISTANT' not in inside
    Setting.set('ai.chat_enabled', 'false')
    assert 'SAMI_ASSISTANT' not in admin_client.get('/').get_data(as_text=True)
    assert admin_client.post('/asistente/preguntar', json={'q': 'hola'}).status_code == 403


def test_openai_provider(app, admin_client, monkeypatch):
    import requests
    from app.models.setting import Setting
    from app.services.mailer import encrypt_secret
    Setting.set('ai.provider', 'openai')
    Setting.set('ai.openai_model', 'modelo-x')
    Setting.set('ai.openai_api_key', encrypt_secret('clave-prueba'))
    Setting.set('ai.openai_organization', 'org-prueba')
    seen = {}

    class R:
        status_code = 200

        @staticmethod
        def json():
            return {'choices': [{'message': {'content': 'Hay 2 órdenes abiertas.'}}]}

    def fake_post(url, headers=None, json=None, timeout=None):
        seen.update(url=url, auth=headers.get('Authorization'), org=headers.get('OpenAI-Organization'), body=json)
        return R()
    monkeypatch.setattr(requests, 'post', fake_post)
    res = _ask(admin_client, '¿Cuántas órdenes hay?')
    assert res['answer'] == 'Hay 2 órdenes abiertas.' and res['source'] == 'openai'
    assert seen['url'] == 'https://api.openai.com/v1/chat/completions' and seen['auth'] == 'Bearer clave-prueba'
    assert seen['org'] == 'org-prueba' and 'max_completion_tokens' in seen['body']
    assert seen['body']['model'] == 'modelo-x' and seen['body']['messages'][0]['role'] == 'system'

    def boom(*a, **k):
        raise requests.ConnectionError('sin red')
    monkeypatch.setattr(requests, 'post', boom)
    res = _ask(admin_client, '¿Qué preventivos están vencidos?')
    assert res['ok'] and res['source'] == 'local' and 'note' in res       # si la IA falla, contesta SAMI


def test_claude_provider_uses_official_sdk(app, admin_client, monkeypatch):
    import anthropic
    from app.models.setting import Setting
    from app.services.mailer import encrypt_secret
    Setting.set('ai.provider', 'anthropic')
    Setting.set('ai.anthropic_api_key', encrypt_secret('sk-ant-prueba'))
    calls = {}

    class Block:
        type = 'text'
        text = 'Respuesta de Claude.'

    class Resp:
        stop_reason = 'end_turn'
        content = [Block()]

    class Messages:
        def create(self, **kw):
            calls['plain'] = kw
            return Resp()

    class BetaMessages:
        def create(self, **kw):
            calls['beta'] = kw
            return Resp()

    class FakeClient:
        def __init__(self, api_key=None, timeout=None, max_retries=None):
            calls['key'] = api_key
            self.messages = Messages()
            self.beta = type('B', (), {'messages': BetaMessages()})()
    monkeypatch.setattr(anthropic, 'Anthropic', FakeClient)
    res = _ask(admin_client, 'Resume la situación')
    assert res['answer'] == 'Respuesta de Claude.' and res['source'] == 'anthropic'
    assert calls['key'] == 'sk-ant-prueba'
    assert calls['beta']['model'] == 'claude-opus-5-5' and calls['beta']['fallbacks'] == 'default'
    Resp.stop_reason = 'refusal'
    assert _ask(admin_client, 'otra')['source'] == 'local'


def test_config_page_and_mcp_snippet(app, admin_client):
    page = admin_client.get('/config/asistente').get_data(as_text=True)
    assert 'Asistente de IA' in page and '--mcp' in page and 'buscar_equipo' in page
    section = admin_client.get('/config/section/asistente').get_data(as_text=True)
    assert 'ai.provider' in section and 'ai.openai_api_key' in section and 'ai.anthropic_api_key' in section
    assert 'data-show-if="ai.provider=openai"' in section and 'Ollama' not in section and 'platform.openai.com' in section


def test_mcp_protocol(app, plant):
    from app.mcp_server import handle, serve
    init = handle({'jsonrpc': '2.0', 'id': 1, 'method': 'initialize', 'params': {}}, app)
    assert init['result']['serverInfo']['name'] == 'sami' and 'tools' in init['result']['capabilities']
    assert handle({'jsonrpc': '2.0', 'method': 'notifications/initialized'}, app) is None
    tools = handle({'jsonrpc': '2.0', 'id': 2, 'method': 'tools/list'}, app)['result']['tools']
    assert {'buscar_equipo', 'ordenes_abiertas', 'preventivos_vencidos'} <= {t['name'] for t in tools}
    found = handle({'jsonrpc': '2.0', 'id': 3, 'method': 'tools/call', 'params': {'name': 'buscar_equipo', 'arguments': {'texto': 'PR-01'}}}, app)
    assert not found['result']['isError'] and 'PR-01' in found['result']['content'][0]['text']
    assert handle({'jsonrpc': '2.0', 'id': 4, 'method': 'tools/call', 'params': {'name': 'borrar_todo'}}, app)['error']
    fin = io.BytesIO(b'{"jsonrpc":"2.0","id":9,"method":"ping"}\nbasura\n')
    fout = io.BytesIO()
    serve(app, fin, fout)
    lines = [json.loads(x) for x in fout.getvalue().decode().splitlines()]
    assert lines[0]['id'] == 9 and lines[1]['error']['code'] == -32700


def test_ram_analysis_no_longer_needs_ollama(app):
    """El análisis de confiabilidad usa el proveedor configurado; sin proveedor explica qué falta (antes: Ollama)."""
    import pytest
    from app.services import assistant
    with pytest.raises(assistant.AIError, match='proveedor'):
        assistant.complete('hola')
    import os
    source = open(os.path.join(os.path.dirname(__file__), '..', 'app', 'blueprints', 'ram_dashboard', 'routes.py'), encoding='utf-8').read()
    assert 'OLLAMA_URL' not in source and 'assistant.complete' in source
