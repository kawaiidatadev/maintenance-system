import io
import json
from datetime import datetime

from flask import abort, flash, jsonify, make_response, redirect, render_template, request, send_file, url_for
from flask_login import current_user, login_required, login_user

from app import db
from app.blueprints.movil import movil_bp, services
from app.blueprints.movil.models import MobileDevice, MobilePairing

DEVICE_HEADER = 'X-SAMI-Device'


def _can_manage():
    return current_user.is_authenticated and (current_user.role in ('admin', 'supervisor')
                                              or current_user.can('work_orders', 'aprobar'))


def _device():
    device = services.device_from_key(request.headers.get(DEVICE_HEADER))
    if device is None:
        abort(make_response(jsonify({'ok': False, 'paired': False,
                                     'message': 'Este celular no está vinculado o se desvinculó. Pide un QR nuevo.'}), 401))
    device.last_seen_at = datetime.utcnow()
    db.session.commit()
    return device


# --------------------------------------------------------------------------------------------- app (celular)
@movil_bp.route('/')
def app_shell():
    """La app. Funciona sin red: el service worker la guarda en el celular."""
    resp = make_response(render_template('movil/app.html'))
    resp.headers['Cache-Control'] = 'no-cache'
    return resp


@movil_bp.route('/manifest.webmanifest')
def manifest():
    data = {
        'name': 'SAMI · App del técnico', 'short_name': 'SAMI Técnico', 'lang': 'es-MX',
        'start_url': url_for('movil.app_shell'), 'scope': url_for('movil.app_shell'),
        'display': 'standalone', 'orientation': 'portrait', 'background_color': '#0f2a44', 'theme_color': '#1f4e78',
        'description': 'Órdenes, preventivos y avisos sin red; se sincroniza solo al volver a la red de la planta.',
        'icons': [{'src': url_for('movil.icon', size=s), 'sizes': f'{s}x{s}', 'type': 'image/png', 'purpose': 'any maskable'}
                  for s in (192, 512)],
    }
    resp = make_response(json.dumps(data, ensure_ascii=False))
    resp.headers['Content-Type'] = 'application/manifest+json; charset=utf-8'
    return resp


@movil_bp.route('/sw.js')
def service_worker():
    from app.core.backup import APP_VERSION
    resp = make_response(render_template('movil/sw.js', version=APP_VERSION))
    resp.headers['Content-Type'] = 'application/javascript; charset=utf-8'
    resp.headers['Cache-Control'] = 'no-cache'
    resp.headers['Service-Worker-Allowed'] = url_for('movil.app_shell')
    return resp


@movil_bp.route('/icono-<int:size>.png')
def icon(size):
    size = 512 if size > 256 else 192
    from PIL import Image, ImageDraw, ImageFont
    img = Image.new('RGB', (size, size), (31, 78, 120))
    draw = ImageDraw.Draw(img)
    pad = size // 8
    draw.rounded_rectangle([pad, pad, size - pad, size - pad], radius=size // 7, outline=(255, 255, 255), width=max(3, size // 40))
    try:
        font = ImageFont.truetype('arialbd.ttf', size // 4)
    except OSError:
        font = ImageFont.load_default()
    text = 'SAMI'
    box = draw.textbbox((0, 0), text, font=font)
    draw.text(((size - (box[2] - box[0])) / 2, (size - (box[3] - box[1])) / 2 - box[1]), text, fill=(255, 255, 255), font=font)
    out = io.BytesIO()
    img.save(out, format='PNG')
    out.seek(0)
    resp = send_file(out, mimetype='image/png')
    resp.headers['Cache-Control'] = 'public, max-age=86400'
    return resp


@movil_bp.route('/vincular/<token>')
def link(token):
    """Lo abre el celular al leer el QR. El QR sirve una sola vez."""
    try:
        device, key = services.consume_pairing(token, request.user_agent.string or '')
    except services.PairingError as exc:
        return render_template('movil/link_error.html', message=str(exc)), 410
    login_user(device.user, remember=True)
    resp = make_response(render_template('movil/linked.html', device=device, key=key))
    resp.headers['Cache-Control'] = 'no-store'
    resp.headers['Referrer-Policy'] = 'no-referrer'
    return resp


@movil_bp.route('/api/ping')
def ping():
    """¿Hay red con SAMI? Lo consulta la app cada pocos segundos mientras tiene pendientes."""
    device = services.device_from_key(request.headers.get(DEVICE_HEADER))
    return jsonify({'ok': True, 'paired': device is not None, 'time': datetime.utcnow().isoformat()})


@movil_bp.route('/api/datos')
def data():
    device = _device()
    return jsonify(dict(services.my_work(device.user), ok=True))


@movil_bp.route('/api/sync', methods=['POST'])
def sync():
    """Una operación por envío (con sus fotos). Repetirla nunca duplica: se reconoce por su identificador."""
    device = _device()
    try:
        op = json.loads(request.form.get('op') or '{}')
    except ValueError:
        return jsonify({'ok': False, 'status': 'error', 'message': 'Operación ilegible.'}), 400
    files = []
    for field, storage in request.files.items(multi=True):
        if len(files) >= services.MAX_FILES:
            break
        content = storage.read(services.MAX_FILE_MB * 1024 * 1024 + 1)
        if not content or len(content) > services.MAX_FILE_MB * 1024 * 1024:
            continue
        files.append((field, (storage.filename or 'foto.jpg', content, storage.mimetype or 'image/jpeg')))
    result = services.apply_op(op, files, device.user, device)
    return jsonify(dict(result, ok=result['status'] in ('ok', 'duplicate')))


# --------------------------------------------------------------------------------------------- certificado
@movil_bp.route('/certificado')
def certificate_help():
    from app.services import netinfo
    return render_template('movil/certificate.html', has_ca=bool(_ca_path()), mode=netinfo.mode())


@movil_bp.route('/certificado.crt')
def certificate():
    path = _ca_path()
    if not path:
        abort(404)
    from cryptography import x509
    from cryptography.hazmat.primitives import serialization
    with open(path, 'rb') as fh:
        der = x509.load_pem_x509_certificate(fh.read()).public_bytes(serialization.Encoding.DER)
    return send_file(io.BytesIO(der), mimetype='application/x-x509-ca-cert', as_attachment=True,
                     download_name='SAMI-autoridad-local.crt')


def _ca_path():
    try:
        from app.services import netinfo
        return netinfo.ca_certificate()
    except Exception:   # noqa: BLE001
        return None


# --------------------------------------------------------------------------------------------- vinculación (PC)
@movil_bp.route('/vincular', methods=['GET', 'POST'])
@login_required
def pair():
    if not _can_manage():
        flash('Sólo supervisores y administradores generan QR para vincular celulares.', 'warning')
        return redirect(url_for('dashboard.index'))
    from app.models.user import User
    from app.services import netinfo
    qr = None
    if request.method == 'POST':
        user = db.session.get(User, request.form.get('user_id', type=int) or 0)
        if user is None or not user.is_active:
            flash('Elige un técnico activo.', 'danger')
        else:
            pairing, raw = services.create_pairing(user, current_user)
            url = services.pair_url(raw)
            qr = {'pairing': pairing, 'url': url, 'image': netinfo.qr_data_uri(url), 'minutes': services.pair_minutes()}
    users = User.query.filter_by(is_active=True).order_by(User.full_name, User.username).all()
    devices = MobileDevice.query.order_by(MobileDevice.revoked_at.isnot(None), MobileDevice.created_at.desc()).limit(200).all()
    pairings = MobilePairing.query.order_by(MobilePairing.created_at.desc()).limit(30).all()
    base = services.server_base()
    cert_url = f'{base}{url_for("movil.certificate_help")}'
    return render_template('movil/pair.html', users=users, devices=devices, pairings=pairings, qr=qr,
                           mode=netinfo.mode(), app_url=f'{base}{url_for("movil.app_shell")}',
                           cert_url=cert_url, cert_qr=netinfo.qr_data_uri(cert_url), has_ca=bool(_ca_path()),
                           kinds=services.KINDS)


@movil_bp.route('/dispositivos/<int:device_id>/desvincular', methods=['POST'])
@login_required
def revoke(device_id):
    if not _can_manage():
        abort(403)
    device = db.session.get(MobileDevice, device_id) or abort(404)
    if device.active:
        services.revoke(device, current_user)
        flash(f'Celular «{device.name}» de {device.user.username if device.user else ""} desvinculado.', 'success')
    return redirect(url_for('movil.pair'))
