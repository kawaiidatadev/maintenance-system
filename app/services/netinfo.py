"""Desde dónde se puede abrir SAMI: direcciones de este equipo, modo de acceso y certificado.

Modos (en sami.env, que es local de cada PC):

* ``solo``   HOST=127.0.0.1                  sólo se abre en esta PC (http://localhost:PUERTO).
* ``red``    HOST=127.0.0.1, NET_SHARE=https  además se abre en otras PCs y celulares por
             https://EQUIPO:PUERTO_HTTPS. Las contraseñas viajan cifradas y la cámara del celular funciona.
* ``http``   HOST=0.0.0.0                    modo anterior, sin cifrar (se conserva por compatibilidad).
"""
import ipaddress
import os
import re
import socket
from datetime import datetime, timedelta, timezone

MODES = ('solo', 'red')


def hostname():
    return socket.gethostname()


def local_ips():
    """IPv4 de este equipo en la red (primero la que se usa para salir)."""
    found = []
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(('10.255.255.255', 1))  # no envía nada: sólo pregunta qué interfaz se usaría
            found.append(s.getsockname()[0])
    except OSError:
        pass
    try:
        found += [a[4][0] for a in socket.getaddrinfo(hostname(), None, socket.AF_INET)]
    except OSError:
        pass
    result = []
    for ip in found:
        if ip not in result and not ip.startswith(('127.', '169.254.', '0.')):
            result.append(ip)
    return result


def is_host_request(remote_addr):
    """¿Quien pide está sentado en la PC donde corre SAMI?"""
    if not remote_addr:
        return False
    addr = remote_addr.replace('::ffff:', '')
    return addr in ('127.0.0.1', '::1') or addr in local_ips()


def mode():
    if (os.environ.get('NET_SHARE') or '').strip().lower() == 'https':
        return 'red'
    if (os.environ.get('HOST') or '127.0.0.1').strip() == '0.0.0.0':
        return 'http'
    return 'solo'


def https_port():
    import config
    base = int(os.environ.get('HTTPS_PORT') or 5443)
    return base + (config.ENV_PORT - config.ENVIRONMENTS[0]['port'])


def port():
    import config
    return config.ENV_PORT


def share_urls(for_mode=None):
    """Direcciones para otros equipos: [(url, nota)]. Vacío si sólo se abre en esta PC."""
    current = for_mode or mode()
    if current == 'solo':
        return []
    scheme, p = ('https', https_port()) if current == 'red' else ('http', port())
    urls = [(f'{scheme}://{ip}:{p}', 'Celulares y tabletas') for ip in local_ips()[:1]]
    urls.append((f'{scheme}://{hostname()}:{p}', 'Computadoras de la red'))
    return urls


def base_url(for_mode):
    if for_mode == 'red':
        return f'https://{hostname()}:{int(os.environ.get("HTTPS_PORT") or 5443)}'
    import config
    return f'http://localhost:{config.ENVIRONMENTS[0]["port"]}'


def qr_data_uri(text):
    import base64
    import io
    import qrcode
    import qrcode.image.svg
    img = qrcode.make(text, image_factory=qrcode.image.svg.SvgPathImage, box_size=10, border=2)
    out = io.BytesIO()
    img.save(out)
    return 'data:image/svg+xml;base64,' + base64.b64encode(out.getvalue()).decode()


# ---------------------------------------------------------------------------
# sami.env
# ---------------------------------------------------------------------------
def env_path():
    import config
    return os.path.join(config.LOCAL_DIR, 'sami.env')


def save_mode(new_mode):
    """Escribe el modo en sami.env conservando lo demás. Surte efecto al reiniciar SAMI."""
    if new_mode not in MODES:
        raise ValueError('Modo desconocido')
    save_values({'HOST': '127.0.0.1', 'NET_SHARE': 'https' if new_mode == 'red' else 'no',
                 'BASE_URL': base_url(new_mode)})


def port_free(number):
    """¿Nadie usa el puerto en esta PC?"""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        if os.name == 'nt':
            s.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        try:
            s.bind(('0.0.0.0', number))
            return True
        except OSError:
            return False


def choose_ports():
    """Instalación nueva: si otro programa ya usa el puerto, toma el siguiente libre y lo deja en sami.env."""
    current = int(os.environ.get('PORT') or 5000)
    web = next((p for p in (current, 5050, 5070, 5090, 5110, 5130) if all(port_free(p + i) for i in range(3))), current)
    secure = int(os.environ.get('HTTPS_PORT') or 5443)
    tls = next((p for p in (secure, 5453, 5463, 5473, 8443) if all(port_free(p + i) for i in range(3))), secure)
    share = mode() == 'red'
    save_values({'PORT': web, 'HTTPS_PORT': tls,
                 'BASE_URL': f'https://{hostname()}:{tls}' if share else f'http://localhost:{web}'})
    return web, tls


def save_values(values):
    """Cambia o agrega valores en sami.env conservando lo demás."""
    path = env_path()
    lines = []
    if os.path.exists(path):
        with open(path, encoding='utf-8-sig') as fh:
            lines = fh.read().splitlines()
    for key, value in values.items():
        pattern = re.compile(rf'^\s*{key}\s*=')
        hits = [i for i, line in enumerate(lines) if pattern.match(line)]
        if hits:
            lines[hits[0]] = f'{key}={value}'
            for i in reversed(hits[1:]):
                del lines[i]
        else:
            lines.append(f'{key}={value}')
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as fh:
        fh.write('\n'.join(lines) + '\n')
    os.replace(tmp, path)


# ---------------------------------------------------------------------------
# Certificado
# ---------------------------------------------------------------------------
CA_NAME = 'SAMI autoridad local'


def tls_folder():
    import config
    return os.path.join(config.LOCAL_DIR, 'tls')


def certificate():
    """(certificado, llave). Usa SSL_CERT/SSL_KEY si la empresa dio uno; si no, genera uno propio.

    v2.23: el certificado propio lo firma una autoridad local de SAMI (``sami-ca.crt``). Basta instalar esa
    autoridad UNA vez en cada celular para que confíe en SAMI aunque cambie la IP o se renueve el certificado,
    y así la app del técnico puede guardarse para trabajar sin red."""
    cert, key = os.environ.get('SSL_CERT'), os.environ.get('SSL_KEY')
    if cert and key:
        return cert, key
    folder = tls_folder()
    cert, key = os.path.join(folder, 'sami.crt'), os.path.join(folder, 'sami.key')
    if not _usable(cert, key):
        _generate(folder, cert, key)
    return cert, key


def ca_certificate():
    """Ruta del certificado de la autoridad local (para instalarlo en los celulares) o None si la empresa usa
    su propio certificado."""
    if os.environ.get('SSL_CERT') and os.environ.get('SSL_KEY'):
        return None
    folder = tls_folder()
    path = os.path.join(folder, 'sami-ca.crt')
    if not os.path.exists(path) or not os.path.exists(os.path.join(folder, 'sami-ca.key')):
        certificate()
    return path if os.path.exists(path) else None


def _usable(cert, key):
    if not (os.path.exists(cert) and os.path.exists(key)):
        return False
    try:
        from cryptography import x509
        with open(cert, 'rb') as fh:
            data = x509.load_pem_x509_certificate(fh.read())
        names = data.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
        dns = names.get_values_for_type(x509.DNSName)
        ips = {str(i) for i in names.get_values_for_type(x509.IPAddress)}
        signed_by_ca = data.issuer != data.subject and os.path.exists(os.path.join(os.path.dirname(cert), 'sami-ca.crt'))
        return (data.not_valid_after_utc > datetime.now(timezone.utc) + timedelta(days=15)
                and hostname().lower() in [d.lower() for d in dns]
                and signed_by_ca and all(ip in ips for ip in local_ips()[:1]))   # la IP actual (celulares)
    except Exception:
        return False


def _ca(folder):
    """Autoridad local de SAMI: se crea una vez (10 años) y firma los certificados del servidor."""
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import NameOID
    cert_path, key_path = os.path.join(folder, 'sami-ca.crt'), os.path.join(folder, 'sami-ca.key')
    if os.path.exists(cert_path) and os.path.exists(key_path):
        try:
            with open(cert_path, 'rb') as fh:
                ca = x509.load_pem_x509_certificate(fh.read())
            with open(key_path, 'rb') as fh:
                key = serialization.load_pem_private_key(fh.read(), password=None)
            if ca.not_valid_after_utc > datetime.now(timezone.utc) + timedelta(days=30):
                return ca, key
        except Exception:
            pass
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, f'{CA_NAME} ({hostname()[:30]})'),
                      x509.NameAttribute(NameOID.ORGANIZATION_NAME, 'SAMI')])
    now = datetime.now(timezone.utc)
    ca = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
          .serial_number(x509.random_serial_number()).not_valid_before(now - timedelta(days=1))
          .not_valid_after(now + timedelta(days=3650))
          .add_extension(x509.BasicConstraints(ca=True, path_length=0), True)
          .add_extension(x509.KeyUsage(digital_signature=True, content_commitment=False, key_encipherment=False,
                                       data_encipherment=False, key_agreement=False, key_cert_sign=True,
                                       crl_sign=True, encipher_only=False, decipher_only=False), True)
          .add_extension(x509.SubjectKeyIdentifier.from_public_key(key.public_key()), False)
          .sign(key, hashes.SHA256()))
    with open(key_path, 'wb') as fh:
        fh.write(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                   serialization.NoEncryption()))
    with open(cert_path, 'wb') as fh:
        fh.write(ca.public_bytes(serialization.Encoding.PEM))
    return ca, key


def _restrict(folder):
    """La llave privada sólo la lee quien corre SAMI (y administradores de Windows)."""
    if os.name != 'nt':
        os.chmod(folder, 0o700)
        return
    import getpass
    import subprocess
    try:
        subprocess.run(['icacls', folder, '/inheritance:r', '/grant:r', '*S-1-5-18:(OI)(CI)F',
                        '*S-1-5-32-544:(OI)(CI)F', f'{getpass.getuser()}:(OI)(CI)F'], capture_output=True, timeout=20,
                       creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    except Exception:
        pass


def _generate(folder, cert_path, key_path):
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID
    os.makedirs(folder, exist_ok=True)
    _restrict(folder)
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, hostname()[:64]),
                      x509.NameAttribute(NameOID.ORGANIZATION_NAME, 'SAMI')])
    alt = [x509.DNSName(hostname()), x509.DNSName('localhost'), x509.IPAddress(ipaddress.ip_address('127.0.0.1'))]
    try:
        fqdn = socket.getfqdn()
        if fqdn and fqdn.lower() not in (hostname().lower(), 'localhost'):
            alt.append(x509.DNSName(fqdn))
    except OSError:
        pass
    alt += [x509.IPAddress(ipaddress.ip_address(ip)) for ip in local_ips()]
    now = datetime.now(timezone.utc)
    ca, ca_key = _ca(folder)
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(ca.subject).public_key(key.public_key())
            .serial_number(x509.random_serial_number()).not_valid_before(now - timedelta(days=1))
            .not_valid_after(now + timedelta(days=397))       # límite que aceptan los navegadores
            .add_extension(x509.SubjectAlternativeName(alt), False)
            .add_extension(x509.BasicConstraints(ca=False, path_length=None), True)
            .add_extension(x509.KeyUsage(digital_signature=True, content_commitment=False, key_encipherment=False,
                                         data_encipherment=False, key_agreement=True, key_cert_sign=False,
                                         crl_sign=False, encipher_only=False, decipher_only=False), True)
            .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), False)
            .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(ca_key.public_key()), False)
            .sign(ca_key, hashes.SHA256()))
    with open(key_path, 'wb') as fh:
        fh.write(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                   serialization.NoEncryption()))
    with open(cert_path, 'wb') as fh:
        fh.write(cert.public_bytes(serialization.Encoding.PEM))


# ---------------------------------------------------------------------------
# Comprobaciones
# ---------------------------------------------------------------------------
def firewall_command():
    ports = https_port() if mode() != 'http' else port()
    return ('netsh advfirewall firewall add rule name="SAMI Mantenimiento" dir=in action=allow '
            f'protocol=TCP localport={ports}')


def firewall_rule_exists():
    """True/False, o None si no se pudo comprobar."""
    if os.name != 'nt':
        return None
    import subprocess
    try:
        out = subprocess.run(['netsh', 'advfirewall', 'firewall', 'show', 'rule', 'name=SAMI Mantenimiento'],
                             capture_output=True, timeout=10, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        if out.returncode != 0:
            return False
        text = out.stdout.decode('utf-8', 'ignore')
        return str(https_port()) in text or str(port()) in text
    except Exception:
        return None
