"""Correo: proveedor SMTP de la empresa (Outlook/Exchange), Brevo opcional y desactivado."""
import email
import os
import socket
import socketserver
import threading

import pytest

CAPTURED = []


class _FakeSMTP(socketserver.StreamRequestHandler):
    """Servidor SMTP mínimo (sin autenticación, sin TLS) que guarda los mensajes recibidos."""

    def handle(self):
        self.wfile.write(b'220 fake ESMTP\r\n')
        data_mode, buf, rcpts = False, [], []
        while True:
            line = self.rfile.readline()
            if not line:
                return
            if data_mode:
                if line in (b'.\r\n', b'.\n'):
                    CAPTURED.append({'rcpt': rcpts[:], 'raw': b''.join(buf)})
                    buf, data_mode = [], False
                    self.wfile.write(b'250 OK\r\n')
                else:
                    buf.append(line[1:] if line.startswith(b'..') else line)
                continue
            cmd = line.strip().upper()
            if cmd.startswith((b'EHLO', b'HELO')):
                self.wfile.write(b'250-fake\r\n250 8BITMIME\r\n')
            elif cmd.startswith(b'MAIL FROM'):
                rcpts = []
                self.wfile.write(b'250 OK\r\n')
            elif cmd.startswith(b'RCPT TO'):
                rcpts.append(line.split(b':', 1)[1].strip().strip(b'<>').decode())
                self.wfile.write(b'250 OK\r\n')
            elif cmd == b'DATA':
                data_mode = True
                self.wfile.write(b'354 go\r\n')
            elif cmd == b'QUIT':
                self.wfile.write(b'221 bye\r\n')
                return
            else:
                self.wfile.write(b'250 OK\r\n')


@pytest.fixture()
def smtp_server():
    CAPTURED.clear()
    server = socketserver.ThreadingTCPServer(('127.0.0.1', 0), _FakeSMTP)
    server.daemon_threads = True
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield server.server_address[1]
    server.shutdown()
    server.server_close()


def _configure_smtp(port):
    from app.models.setting import Setting
    for key, value in {'email.provider': 'smtp', 'smtp.host': '127.0.0.1', 'smtp.port': str(port),
                       'smtp.security': 'none', 'smtp.username': '', 'smtp.from_email': 'mantenimiento@empresa.com',
                       'smtp.from_name': 'SAMI Mtto', 'smtp.reply_to': 'jefe@empresa.com'}.items():
        Setting.set(key, value)


def test_provider_selection_and_legacy_brevo(app):
    from app.models.setting import Setting
    from app.services import mailer
    assert mailer.provider() == 'disabled'
    Setting.set('brevo_enabled', 'true')
    assert mailer.provider() == 'brevo'          # compatibilidad con instalaciones que ya usaban Brevo
    Setting.set('email.provider', 'smtp')
    assert mailer.provider() == 'smtp'


def test_password_saved_encrypted(app, admin_client):
    from app.models.setting import Setting
    from app.services.mailer import decrypt_secret
    data = {'email.provider': 'smtp', 'smtp.host': 'smtp.office365.com', 'smtp.port': '587',
            'smtp.security': 'starttls', 'smtp.username': 'mtto@empresa.com', 'smtp.password': 'Secreta#2026',
            'smtp.from_email': 'mtto@empresa.com', 'smtp.from_name': 'SAMI', 'smtp.timeout': '30', 'smtp.verify_cert': '1'}
    assert admin_client.post('/config/section/correo', data=data).status_code == 302
    stored = Setting.get('smtp.password')
    assert stored.startswith('enc:') and 'Secreta' not in stored
    assert decrypt_secret(stored) == 'Secreta#2026'
    data['smtp.password'] = ''                    # vacío = conservar
    admin_client.post('/config/section/correo', data=data)
    assert Setting.get('smtp.password') == stored
    page = admin_client.get('/config/email-test').get_data(as_text=True)
    assert 'smtp.office365.com' in page and 'Secreta' not in page


def test_dispatcher_sends_through_company_smtp_with_attachment(app, smtp_server, tmp_path):
    _configure_smtp(smtp_server)
    pdf = tmp_path / 'OT_1.pdf'
    pdf.write_bytes(b'%PDF-1.4 prueba')
    from app.email_dispatcher import send_email_with_attachment
    with app.test_request_context('/'):
        ok = send_email_with_attachment('tecnico@empresa.com', 'OT cerrada', 'email/base_email.html', {},
                                        str(pdf), 'OT_1.pdf')
    assert ok
    assert CAPTURED and CAPTURED[0]['rcpt'] == ['tecnico@empresa.com']
    msg = email.message_from_bytes(CAPTURED[0]['raw'])
    assert msg['Subject'] == 'OT cerrada' and 'mantenimiento@empresa.com' in msg['From']
    assert msg['Reply-To'] == 'jefe@empresa.com'
    names = [part.get_filename() for part in msg.walk() if part.get_filename()]
    assert names == ['OT_1.pdf']


def test_test_email_screen_and_disabled(app, admin_client, smtp_server):
    _configure_smtp(smtp_server)
    resp = admin_client.post('/config/email-test', data={'to': 'yo@empresa.com'}, follow_redirects=True)
    assert 'enviado' in resp.get_data(as_text=True) and CAPTURED[-1]['rcpt'] == ['yo@empresa.com']
    from app.models.setting import Setting
    Setting.set('email.provider', 'disabled')
    from app.email_dispatcher import send_email_with_attachment
    with app.test_request_context('/'):
        assert send_email_with_attachment('x@empresa.com', 's', 'email/base_email.html', {}, __file__, 'a.py') is False
    assert len(CAPTURED) == 1


def test_bad_server_gives_clear_error(app):
    from app.models.setting import Setting
    from app.services import mailer
    with socket.socket() as s:
        s.bind(('127.0.0.1', 0))
        free_port = s.getsockname()[1]
    _configure_smtp(free_port)
    Setting.set('smtp.timeout', '5')
    ok, message = mailer.send_test('yo@empresa.com')
    assert not ok and 'No se pudo enviar por SMTP' in message
