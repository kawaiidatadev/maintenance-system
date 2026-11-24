"""Configuración PDF: encabezado y pie personalizables por tipo, en TODOS los documentos."""
import io
from datetime import datetime

import pytest

from conftest import png

KEYS = ['work_order', 'preventive_work_order', 'minute_report', 'line_stop_report', 'external_service_report',
        'incident_report', 'lockout_report', 'maintenance_plan', 'failure_analysis']


def _text(pdf_bytes):
    from pypdf import PdfReader
    data = pdf_bytes.getvalue() if hasattr(pdf_bytes, 'getvalue') else bytes(pdf_bytes)
    return '\n'.join(page.extract_text() or '' for page in PdfReader(io.BytesIO(data)).pages)


def _raw(pdf_bytes):
    return pdf_bytes.getvalue() if hasattr(pdf_bytes, 'getvalue') else bytes(pdf_bytes)


def test_all_documents_registered_and_listed(app, admin_client):
    from app.models.pdf_template import PDFTemplate
    keys = {t.key for t in PDFTemplate.query.all()}
    assert set(KEYS) <= keys
    page = admin_client.get('/reports/pdf').get_data(as_text=True)
    for name in ('Orden de Trabajo (Correctivo)', 'Reporte de Incidencia', 'Plan de Mantenimiento', 'Análisis de Fallo'):
        assert name in page
    menu = admin_client.get('/reports/pdf').get_data(as_text=True)
    assert 'Configuración PDF' in menu and '/reports/config/incident_report' in menu


@pytest.mark.parametrize('key', KEYS)
def test_config_page_and_preview(app, admin_client, key):
    assert admin_client.get(f'/reports/config/{key}').status_code == 200
    resp = admin_client.get(f'/reports/preview/{key}')
    assert resp.status_code == 200 and resp.get_data()[:4] == b'%PDF'


def test_preview_by_id_fixed(app, admin_client):
    from app.models.pdf_template import PDFTemplate
    template = PDFTemplate.query.filter_by(key='incident_report').one()
    resp = admin_client.get(f'/reports/preview/{template.id}')
    assert resp.status_code == 200 and resp.get_data()[:4] == b'%PDF'


def test_custom_header_footer_reach_new_documents(app, admin_client):
    from app import db
    from app.blueprints.incidents.models import Incident
    from app.models.user import User
    data = {'header_left': 'IDEAR Electronica', 'header_center': '', 'header_right': 'FOR-MTTO-07 Rev. 3',
            'footer_left': 'Documento controlado', 'footer_center': '', 'footer_right': '',
            'use_company_logo': '1', 'use_company_name': '1'}
    assert admin_client.post('/reports/config/incident_report', data=data).status_code == 302
    admin = User.query.filter_by(username='admin').first()
    inc = Incident(number='INC-2026-0900', title='Ruido en motor', reported_by_id=admin.id, priority='medium')
    db.session.add(inc)
    db.session.commit()
    from app.services.sami_pdf import incident_pdf
    text = _text(incident_pdf(inc))
    assert 'IDEAR Electronica' in text and 'FOR-MTTO-07 Rev. 3' in text and 'Documento controlado' in text
    assert 'Reporte de incidencia INC-2026-0900' in text
    # Otro tipo sin personalizar conserva el formato general
    from app.services.sami_pdf import SamiPDF
    pdf = SamiPDF('Plan X', code='P1', template_key='maintenance_plan')
    pdf.add_page()
    assert 'IDEAR Electronica' not in _text(pdf.to_bytes())


def test_header_image_upload_used_in_pdf(app, admin_client):
    data = {f'{s}_{z}': '' for s in ('header', 'footer') for z in ('left', 'center', 'right')}
    from PIL import Image
    buf = io.BytesIO()
    Image.new('RGB', (120, 40), (31, 78, 120)).save(buf, format='PNG')
    buf.seek(0)
    data.update({'header_left_img_width': '30', 'header_left_img': (buf, 'logo.png')})
    resp = admin_client.post('/reports/config/maintenance_plan', data=data, content_type='multipart/form-data')
    assert resp.status_code == 302
    from app.services.pdf_branding import load_config
    config = load_config('maintenance_plan')
    assert config.header_left_img and config.header_left_img.startswith('uploads/pdf_config/')
    from app.services.sami_pdf import SamiPDF
    pdf = SamiPDF('Plan con logo', code='P2', template_key='maintenance_plan')
    pdf.add_page()
    pdf.paragraph('cuerpo')
    assert b'/Subtype /Image' in _raw(pdf.to_bytes())


def test_failure_analysis_pdf(app, admin_client, plant):
    from app import db
    from app.models.user import User
    from app.models.work_order import WorkOrder
    from app.blueprints.metodo.services import ensure_analysis
    admin = User.query.filter_by(username='admin').first()
    order = WorkOrder(number='OT-2026-0950', equipment_id=plant['a'], problem_description='Vibración alta',
                      status='closed', work_type='corrective', created_by_id=admin.id, created_at=datetime.utcnow())
    db.session.add(order)
    db.session.commit()
    item = ensure_analysis(order, admin, 'Prueba')
    item.causes = ['material']
    item.measures = [{'text': 'Cambiar lubricante', 'owner': 'Juan', 'due': '', 'done': False}]
    db.session.commit()
    resp = admin_client.get(f'/metodo/analisis/ot/{order.id}/pdf')
    assert resp.status_code == 200
    text = _text(io.BytesIO(resp.get_data()))
    assert 'OT-2026-0950' in text and 'Cambiar lubricante' in text


def test_new_documents_inherit_work_order_branding_once(app, admin_client):
    from app import db
    from app.models.pdf_template import PDFTemplate
    from app.models.pdf_template_config import PDFTemplateConfig
    from app.services.pdf_registry import inherit_branding
    wo = PDFTemplate.query.filter_by(key='work_order').one()
    source = PDFTemplateConfig.get_or_create(wo.id)
    source.header_left, source.footer_right = 'Mi encabezado de siempre', 'Rev. 5'
    source.header_center_img = 'uploads/pdf_config/compartida.png'
    for key in ('lockout_report', 'failure_analysis'):
        tpl = PDFTemplate.query.filter_by(key=key).one()
        PDFTemplateConfig.query.filter_by(template_id=tpl.id).delete()
    db.session.commit()
    assert inherit_branding(['lockout_report', 'failure_analysis']) == 2
    lock_tpl = PDFTemplate.query.filter_by(key='lockout_report').one()
    lock = PDFTemplateConfig.query.filter_by(template_id=lock_tpl.id).one()
    assert lock.header_left == 'Mi encabezado de siempre' and lock.footer_right == 'Rev. 5'
    assert inherit_branding(['lockout_report']) == 0          # sólo la primera vez
    # Quitar la imagen compartida en un documento no borra el archivo que usa otro
    import os
    from app.storage import static_path, upload_dir
    upload_dir('pdf_config')
    path = static_path('uploads/pdf_config/compartida.png')
    open(path, 'wb').write(b'x')
    data = {f'{s}_{z}': '' for s in ('header', 'footer') for z in ('left', 'center', 'right')}
    data['remove_header_center_img'] = '1'
    admin_client.post('/reports/config/lockout_report', data=data)
    assert os.path.exists(path)
