# app/blueprints/spare_parts/barcode_utils.py
import os
import json
import logging
import qrcode
import barcode
from barcode.writer import ImageWriter
from flask import current_app

logger = logging.getLogger(__name__)

def generate_barcode_and_qr(part, force=False):
    """
    Genera código de barras (Code128) y código QR para una refacción.
    Retorna (barcode_path, qr_path) rutas relativas a static/.
    Si force=True, regenera aunque ya existan.
    """
    try:
        if not force and part.barcode_image and part.qr_image:
            logger.info(f"♻️ Códigos ya existen para {part.code}, saltando generación.")
            return part.barcode_image, part.qr_image

        upload_folder = os.path.join(current_app.root_path, 'static', 'uploads', 'barcodes')
        os.makedirs(upload_folder, exist_ok=True)
        logger.info(f"📁 Directorio de códigos: {upload_folder}")

        base_filename = f"part_{part.id}"

        # --- Código de barras (Code128) ---
        barcode_rel = None
        try:
            code_str = part.code or str(part.id)
            barcode_class = barcode.get_barcode_class('code128')
            barcode_obj = barcode_class(code_str, writer=ImageWriter())
            barcode_filename = f"{base_filename}_barcode"
            barcode_path = os.path.join(upload_folder, barcode_filename)
            barcode_obj.save(barcode_path)  # genera .png
            barcode_rel = f"uploads/barcodes/{barcode_filename}.png"
            logger.info(f"✅ Código de barras generado: {barcode_rel}")
        except Exception as e:
            logger.error(f"❌ Error generando código de barras: {e}")

        # --- Código QR ---
        qr_rel = None
        try:
            # Obtener ubicación del primer stock (si existe)
            location = ''
            if part.stocks and part.stocks.count() > 0:
                first_stock = part.stocks.first()
                if first_stock and first_stock.location_shelf:
                    location = first_stock.location_shelf

            qr_data = {
                'code': part.code,
                'name': part.name,
                'brand': part.brand or '',
                'model': part.model or '',
                'supplier': part.supplier or '',
                'location': location,
                'url': current_app.config.get('BASE_URL', 'http://localhost:5000') + f"/spare-parts/{part.id}"
            }
            qr_text = json.dumps(qr_data, ensure_ascii=False)
            qr = qrcode.make(qr_text)
            qr_filename = f"{base_filename}_qr.png"
            qr_fullpath = os.path.join(upload_folder, qr_filename)
            qr.save(qr_fullpath)
            qr_rel = f"uploads/barcodes/{qr_filename}"
            logger.info(f"✅ QR generado: {qr_rel}")
        except Exception as e:
            logger.error(f"❌ Error generando QR: {e}")

        return barcode_rel, qr_rel

    except Exception as e:
        logger.error(f"❌ Error general en generate_barcode_and_qr: {e}")
        return None, None