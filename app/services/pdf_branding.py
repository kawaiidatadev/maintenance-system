"""Encabezado y pie personalizables por tipo de documento (Configuración PDF), reutilizables por
cualquier generador FPDF. Mismo comportamiento que las plantillas originales: tres zonas (izquierda,
centro, derecha), cada una con texto o imagen y ancho de imagen configurable."""
import os

ZONES = ('left', 'center', 'right')


def _latin(text):
    from app.services.pdf_sections import pdf_safe     # v2.23: windows-1252 (acentos, ñ, €)
    return pdf_safe(str(text if text is not None else ''))


def load_config(template_key):
    """PDFTemplateConfig de un tipo de documento (o None si no existe todavía)."""
    if not template_key:
        return None
    try:
        from app.models.pdf_template import PDFTemplate
        from app.models.pdf_template_config import PDFTemplateConfig
        template = PDFTemplate.query.filter_by(key=template_key).first()
        if template is None:
            return None
        return PDFTemplateConfig.query.filter_by(template_id=template.id).first()
    except Exception:
        return None


def has_section(config, section):
    if config is None:
        return False
    return any((getattr(config, f'{section}_{z}', None) or '').strip() or getattr(config, f'{section}_{z}_img', None)
               for z in ZONES)


def _image_path(rel):
    try:
        from app.storage import static_path
        path = static_path(rel)
        return path if path and os.path.exists(path) else None
    except Exception:
        return None


def _image_height(path, width):
    try:
        from PIL import Image
        with Image.open(path) as img:
            w, h = img.size
        return width * h / float(w) if w else width
    except Exception:
        return width * 0.5


def draw_zones(pdf, config, section, top, text_style='', text_size=8, defaults=(30, 30, 30)):
    """Dibuja las tres zonas de ``section`` ('header' | 'footer') desde ``top``. Devuelve el y inferior."""
    left_x, right_x = pdf.l_margin, pdf.w - pdf.r_margin
    center_x = pdf.w / 2
    usable = right_x - left_x
    bottom = top
    for i, zone in enumerate(ZONES):
        img_rel = getattr(config, f'{section}_{zone}_img', None)
        text = (getattr(config, f'{section}_{zone}', None) or '').strip()
        path = _image_path(img_rel) if img_rel else None
        if path:
            width = float(getattr(config, f'{section}_{zone}_img_width', None) or defaults[i])
            width = min(width, usable / 2.2)
            x = left_x if zone == 'left' else (center_x - width / 2 if zone == 'center' else right_x - width)
            try:
                pdf.image(path, x=x, y=top, w=width)
                bottom = max(bottom, top + _image_height(path, width))
            except Exception:
                pass
        elif text:
            width = usable / 3.0 - 2
            x = left_x if zone == 'left' else (center_x - width / 2 if zone == 'center' else right_x - width)
            pdf.set_font('Helvetica', text_style, text_size)
            pdf.set_text_color(60, 60, 60)
            pdf.set_xy(x, top)
            pdf.multi_cell(width, 4, _latin(text), border=0, align={'left': 'L', 'center': 'C', 'right': 'R'}[zone])
            bottom = max(bottom, pdf.get_y())
    pdf.set_text_color(0, 0, 0)
    return bottom
