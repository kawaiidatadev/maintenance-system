"""Servidor MCP de SAMI (Model Context Protocol) para Claude Desktop y otros clientes compatibles.

Se arranca con ``SAMI.exe --mcp``: el cliente lo lanza y le habla por la entrada/salida estándar con JSON-RPC 2.0
(un mensaje por renglón). Sólo consulta (no modifica nada) y sólo funciona si el administrador lo permitió en
Configuración › Asistente de IA. Cada herramienta reutiliza las consultas del asistente (app/services/assistant.py).
"""
import contextlib
import json
import sys

PROTOCOL_VERSION = '2025-06-18'


def _schema(props=None, required=()):
    return {'type': 'object', 'properties': props or {}, 'required': list(required), 'additionalProperties': False}


TOOLS = [
    {'name': 'resumen_planta', 'description': 'Cifras del día: OT abiertas y por validar, correctivos y preventivos del mes, avisos sin atender, preventivos vencidos y refacciones bajo mínimo.',
     'inputSchema': _schema()},
    {'name': 'ordenes_abiertas', 'description': 'Órdenes de trabajo abiertas, ordenadas por urgencia (folio, estado, prioridad, equipo, a quién están asignadas).',
     'inputSchema': _schema({'limite': {'type': 'integer', 'minimum': 1, 'maximum': 50}})},
    {'name': 'preventivos_vencidos', 'description': 'Preventivos cuya fecha ya pasó (equipo, plan y fecha de vencimiento).',
     'inputSchema': _schema({'limite': {'type': 'integer', 'minimum': 1, 'maximum': 50}})},
    {'name': 'refacciones_bajo_minimo', 'description': 'Refacciones con existencia menor a su mínimo.',
     'inputSchema': _schema({'limite': {'type': 'integer', 'minimum': 1, 'maximum': 50}})},
    {'name': 'avisos_pendientes', 'description': 'Avisos (incidencias) que producción reportó y nadie ha atendido.',
     'inputSchema': _schema({'limite': {'type': 'integer', 'minimum': 1, 'maximum': 50}})},
    {'name': 'buscar_equipo', 'description': 'Busca equipos por código o nombre y devuelve estado, criticidad, OT abiertas y correctivos de 90 días.',
     'inputSchema': _schema({'texto': {'type': 'string', 'description': 'Código o parte del nombre, p. ej. CMP-01 o compresor'}}, ['texto'])},
    {'name': 'equipos_con_mas_fallas', 'description': 'Equipos con más correctivos y horas de paro en un periodo.',
     'inputSchema': _schema({'dias': {'type': 'integer', 'minimum': 7, 'maximum': 730}})},
    {'name': 'preguntar_sami', 'description': 'Pregunta libre en español al asistente de SAMI (incluye «cómo hago…» con la ayuda de las pantallas).',
     'inputSchema': _schema({'pregunta': {'type': 'string'}}, ['pregunta'])},
]


def call_tool(name, args):
    from app.services import assistant as a
    limit = int(args.get('limite') or 15)
    if name == 'resumen_planta':
        return a.summary()
    if name == 'ordenes_abiertas':
        return a.open_orders(limit=limit)
    if name == 'preventivos_vencidos':
        return a.overdue_preventives(limit=limit)
    if name == 'refacciones_bajo_minimo':
        return a.low_stock(limit=limit)
    if name == 'avisos_pendientes':
        return a.pending_incidents(limit=limit)
    if name == 'buscar_equipo':
        return a.find_equipment(str(args.get('texto') or ''), limit=5)
    if name == 'equipos_con_mas_fallas':
        return a.worst_equipment(days=int(args.get('dias') or 90))
    if name == 'preguntar_sami':
        text, links = a.local_answer(str(args.get('pregunta') or ''))
        return {'respuesta': text}
    raise KeyError(name)


def handle(message, app):
    """Procesa un mensaje JSON-RPC y devuelve la respuesta (o None para notificaciones)."""
    method, msg_id = message.get('method'), message.get('id')

    def ok(result):
        return {'jsonrpc': '2.0', 'id': msg_id, 'result': result}

    def err(code, text):
        return {'jsonrpc': '2.0', 'id': msg_id, 'error': {'code': code, 'message': text}}

    if msg_id is None:                       # notificación (p. ej. notifications/initialized): sin respuesta
        return None
    if method == 'initialize':
        return ok({'protocolVersion': PROTOCOL_VERSION, 'capabilities': {'tools': {}},
                   'serverInfo': {'name': 'sami', 'version': _version()},
                   'instructions': 'Datos de mantenimiento de la planta (SAMI), sólo lectura. Contesta en español.'})
    if method == 'ping':
        return ok({})
    if method == 'tools/list':
        return ok({'tools': TOOLS})
    if method == 'tools/call':
        params = message.get('params') or {}
        name, args = params.get('name'), params.get('arguments') or {}
        if name not in {t['name'] for t in TOOLS}:
            return err(-32602, f'Herramienta desconocida: {name}')
        try:
            with app.app_context(), contextlib.redirect_stdout(sys.stderr):
                data = call_tool(name, args)
            return ok({'content': [{'type': 'text', 'text': json.dumps(data, ensure_ascii=False, default=str, indent=1)}],
                       'isError': False})
        except Exception as exc:             # noqa: BLE001 - el error va al cliente, no tumba el servidor
            return ok({'content': [{'type': 'text', 'text': f'No se pudo consultar: {exc}'}], 'isError': True})
    return err(-32601, f'Método no soportado: {method}')


def _version():
    try:
        from app.core.backup import APP_VERSION
        return APP_VERSION
    except Exception:   # noqa: BLE001
        return '0'


def _std_streams():
    """Entrada y salida binarias reales. SAMI.exe es una aplicación de ventanas (sin consola): sys.stdin/stdout
    pueden no existir aunque el cliente MCP haya conectado tuberías, así que se toman directo de Windows."""
    if sys.platform == 'win32':
        try:
            import ctypes
            import msvcrt
            import os
            k32 = ctypes.windll.kernel32
            k32.GetStdHandle.restype = ctypes.c_void_p
            handles = [k32.GetStdHandle(-10), k32.GetStdHandle(-11)]
            if all(h not in (None, 0, ctypes.c_void_p(-1).value) for h in handles):
                fin = os.fdopen(msvcrt.open_osfhandle(handles[0], os.O_RDONLY | os.O_BINARY), 'rb', buffering=0)
                fout = os.fdopen(msvcrt.open_osfhandle(handles[1], os.O_WRONLY | os.O_BINARY), 'wb', buffering=0)
                return fin, fout
        except Exception:   # noqa: BLE001
            pass
    return sys.__stdin__.buffer, sys.__stdout__.buffer


def serve(app, fin=None, fout=None):
    """Bucle principal (bloquea hasta que el cliente cierra la conexión)."""
    if fin is None or fout is None:
        fin, fout = _std_streams()
    for raw in iter(fin.readline, b''):
        line = raw.strip()
        if not line:
            continue
        try:
            message = json.loads(line.decode('utf-8'))
        except ValueError:
            reply = {'jsonrpc': '2.0', 'id': None, 'error': {'code': -32700, 'message': 'JSON inválido'}}
        else:
            reply = handle(message, app) if isinstance(message, dict) else None
        if reply is not None:
            fout.write((json.dumps(reply, ensure_ascii=False) + '\n').encode('utf-8'))
            fout.flush()
    return 0
