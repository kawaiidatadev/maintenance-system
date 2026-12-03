import io
from datetime import datetime, timedelta

from flask import current_app, redirect, request, session, url_for

from app import db
from app.blueprints.qr.models import EquipmentQRToken, QRScanLog

SESSION_KEY = 'qr_presence'


def qr_required():
    from app.models.setting import Setting
    return (Setting.get('qr_required_for_execution') or 'false').lower() == 'true'


def validity_minutes():
    from app.models.setting import Setting
    try:
        return int(Setting.get('qr_scan_valid_minutes') or current_app.config.get('QR_SCAN_VALID_MINUTES', 60))
    except (TypeError, ValueError):
        return 60


def get_token(equipment, user_id=None, create=True):
    token = EquipmentQRToken.query.filter_by(equipment_id=equipment.id, is_active=True).first()
    if token or not create:
        return token
    token = EquipmentQRToken(equipment_id=equipment.id, token=EquipmentQRToken.new_token(), created_by_id=user_id)
    db.session.add(token)
    db.session.commit()
    return token


def regenerate(equipment, user_id):
    """Invalida las etiquetas impresas anteriores y emite un token nuevo."""
    for old in EquipmentQRToken.query.filter_by(equipment_id=equipment.id, is_active=True).all():
        old.is_active = False
        old.revoked_at = datetime.utcnow()
    db.session.flush()
    token = EquipmentQRToken(equipment_id=equipment.id, token=EquipmentQRToken.new_token(), created_by_id=user_id)
    db.session.add(token)
    db.session.commit()
    return token


def base_url():
    from app.models.setting import Setting
    configured = (Setting.get('qr_base_url') or '').strip()
    if configured:
        return configured.rstrip('/')
    try:
        current = request.host_url.rstrip('/')
    except RuntimeError:
        current = (current_app.config.get('BASE_URL') or '').rstrip('/')
    # Abierto en la PC del servidor (localhost): el celular no llega a esa dirección. Se usa la misma que el QR de
    # «Otros equipos y celular» (IP de la red), que sí la reconocen los teléfonos.
    host = current.split('://', 1)[-1].split(':')[0].lower()
    if host in ('localhost', '127.0.0.1', '::1', '[::1]', '') or host.endswith('.localhost'):
        try:
            from app.services import netinfo
            urls = netinfo.share_urls()
            if urls:
                return urls[0][0].rstrip('/')
        except Exception:   # noqa: BLE001
            pass
    return current


def scan_url(token):
    return f'{base_url()}/q/{token.token}'


def register_scan(raw_token, user, source='camera_app'):
    """Valida el token y deja constancia de presencia en la sesión. Devuelve el equipo o None."""
    raw_token = (raw_token or '').strip()
    if '/q/' in raw_token:  # se escaneó la URL completa
        raw_token = raw_token.rsplit('/q/', 1)[-1].split('?')[0].strip('/')
    token = EquipmentQRToken.query.filter_by(token=raw_token).first() if raw_token else None
    valid = bool(token and token.is_active)
    db.session.add(QRScanLog(equipment_id=token.equipment_id if token else None, user_id=user.id,
                             token=raw_token[:64], valid=valid, source=source,
                             ip_address=(request.remote_addr or '')[:64],
                             user_agent=(request.user_agent.string or '')[:300]))
    db.session.commit()
    if not valid:
        return None
    presence = session.get(SESSION_KEY, {})
    presence[str(token.equipment_id)] = datetime.utcnow().isoformat()
    session[SESSION_KEY] = presence
    session.modified = True
    return token.equipment


def has_presence(equipment_id):
    stamp = session.get(SESSION_KEY, {}).get(str(equipment_id))
    if not stamp:
        return False
    try:
        when = datetime.fromisoformat(stamp)
    except ValueError:
        return False
    return datetime.utcnow() - when <= timedelta(minutes=validity_minutes())


def presence_redirect(equipment, next_url=None):
    """Si el QR es obligatorio y no hay escaneo vigente, devuelve la redirección al escáner."""
    if not qr_required() or has_presence(equipment.id):
        return None
    from flask import flash
    flash(f'Escanea el código QR del equipo {equipment.code} para comprobar que estás en sitio.', 'warning')
    return redirect(url_for('qr.scan', equipment_id=equipment.id, next=next_url or request.full_path))


def qr_png(data, box_size=8):
    import qrcode
    img = qrcode.make(data, box_size=box_size, border=2)
    buf = io.BytesIO()
    img.save(buf, format='PNG')
    buf.seek(0)
    return buf


def labels_pdf(equipments, user_id=None):
    """Hoja de etiquetas QR (columnas, filas, leyenda y papel configurables)."""
    from fpdf import FPDF
    from app.core.settings_schema import cfg

    def latin(text):
        return str(text or '').encode('latin-1', 'replace').decode('latin-1')

    pdf = FPDF(orientation='P', unit='mm', format=cfg('pdf.paper') or 'Letter')
    pdf.set_auto_page_break(False)
    cols, rows = cfg('pdf.labels_cols'), cfg('pdf.labels_rows')
    caption, show_name = cfg('pdf.labels_caption'), cfg('pdf.labels_show_name')
    margin_x, margin_y = 10, 10
    cell_w = (pdf.w - 2 * margin_x) / cols
    cell_h = (pdf.h - 2 * margin_y) / rows
    text_h = 6 + (4 if show_name else 0) + (4 if caption else 0)
    for index, equipment in enumerate(equipments):
        if index % (cols * rows) == 0:
            pdf.add_page()
        pos = index % (cols * rows)
        x = margin_x + (pos % cols) * cell_w
        y = margin_y + (pos // cols) * cell_h
        token = get_token(equipment, user_id)
        pdf.set_draw_color(150, 150, 150)
        pdf.rect(x + 2, y + 2, cell_w - 4, cell_h - 4)
        qr_size = max(15, min(cell_w - 10, cell_h - text_h - 10))
        pdf.image(qr_png(scan_url(token), box_size=10), x=x + (cell_w - qr_size) / 2, y=y + 5, w=qr_size, h=qr_size)
        pdf.set_xy(x + 3, y + qr_size + 6)
        pdf.set_font('Helvetica', 'B', 12 if cols <= 3 else 9)
        pdf.cell(cell_w - 6, 6, latin(equipment.code), align='C', new_x='LEFT', new_y='NEXT')
        if show_name:
            pdf.set_font('Helvetica', '', 8 if cols <= 3 else 6)
            pdf.cell(cell_w - 6, 4, latin(equipment.name[:42]), align='C', new_x='LEFT', new_y='NEXT')
        if caption:
            pdf.set_font('Helvetica', 'I', 7 if cols <= 3 else 5)
            pdf.cell(cell_w - 6, 4, latin(caption), align='C')
    out = io.BytesIO(bytes(pdf.output()))
    out.seek(0)
    return out
