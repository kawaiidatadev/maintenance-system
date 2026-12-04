"""PDF de la orden de compra (v2.23): partidas con precio unitario e importe en la moneda de la OC, subtotal, IVA
configurable (Configuración › Monedas), total con su cantidad en letra, equivalente en la moneda base con la tasa
del día de la orden y posible conversión a otras monedas, flujo de documentos, historial y firmas."""
from decimal import Decimal


def _tax_rate():
    from app.core.settings_schema import cfg
    try:
        value = cfg('money.tax_rate')
        return Decimal(str(value if value is not None else 16))
    except Exception:   # noqa: BLE001
        return Decimal(16)


def purchase_totals(po):
    """(subtotal, tasa de IVA %, IVA, total) en la moneda de la OC, con Decimal y centavos exactos."""
    from app.services.money import D
    subtotal = sum((D(l.quantity, Decimal(0)) * D(l.unit_price, Decimal(0)) for l in po.lines), Decimal(0))
    subtotal = subtotal.quantize(Decimal('0.01'))
    rate = _tax_rate()
    tax = (subtotal * rate / 100).quantize(Decimal('0.01')) if rate > 0 else Decimal(0)
    return subtotal, rate, tax, subtotal + tax


def purchase_order_pdf(po):
    from app.services import pdf_sections as ps
    from app.services.money import base_code
    from app.services.sami_pdf import SamiPDF
    from app.utils import format_date, format_datetime

    code = (po.currency_code or base_code()).upper()
    when = (po.ordered_at or po.created_at)
    when = when.date() if hasattr(when, 'date') else when
    pdf = SamiPDF(f'Orden de compra {po.number}', code=po.number, template_key='purchase_order')
    pdf.add_page()
    pdf.heading(f'Orden de compra {po.number}', 12)
    sup = po.supplier
    rows = [
        ('Estado', po.status_info[0]),
        ('Proveedor', f'{sup.code} · {sup.name}' if sup else 'Sin proveedor'),
        ('RFC / identificación fiscal', sup.tax_id if sup else ''),
        ('Contacto', ' · '.join(x for x in ((sup.contact_name, sup.email, sup.phone) if sup else ()) if x)),
        ('Moneda de la orden', code),
        ('Centro de costo', po.cost_center or ''),
        ('Para la OT', po.work_order.number if po.work_order is not None else ''),
        ('Entrega esperada', format_date(po.expected_date) if po.expected_date else ''),
        ('Folio en el ERP', po.external_doc or ''),
        ('Solicitó', (po.requested_by.username if po.requested_by else '') +
         (f' · {format_datetime(po.created_at)}' if po.created_at else '')),
        ('Ordenó al proveedor', (po.ordered_by.username if po.ordered_by else '') +
         (f' · {format_datetime(po.ordered_at)}' if po.ordered_at else '')),
        ('Recibido', f'{po.received_pct}%' if po.status in ('ordenada', 'parcial', 'recibida') else ''),
    ]
    ps.key_values(pdf, [(k, v) for k, v in rows if v])

    ps.section(pdf, 'Partidas')
    table_rows = []
    for i, l in enumerate(po.lines, 1):
        part = l.spare_part
        desc = l.description or (part.name if part else '')
        qty = float(l.quantity or 0)
        unit = getattr(part, 'unit', '') or ''
        price = l.unit_price or 0
        table_rows.append([str(i), part.code if part else '', desc[:70], f'{qty:g} {unit}'.strip(),
                           ps.money(price, code), ps.money(Decimal(str(qty)) * Decimal(str(price)), code),
                           f'{float(l.received_qty or 0):g}'])
    if table_rows:
        ps.table(pdf, ['#', 'Código', 'Descripción', 'Cantidad', 'Precio unitario', 'Importe', 'Recibido'], table_rows,
                 widths=[6, 22, 58, 20, 28, 30, 16], aligns=['C', 'L', 'L', 'R', 'R', 'R', 'R'], size=8)
    else:
        ps.note(pdf, 'La orden no tiene partidas.')

    subtotal, rate, tax, total = purchase_totals(po)
    ps.section(pdf, 'Importe de la orden')
    ps.draw_amount(pdf, 'Subtotal', subtotal, code, when)
    if rate > 0:
        ps.draw_amount(pdf, f'IVA ({rate:g}%)', tax, code, when)
    ps.draw_amount(pdf, 'Total', total, code, when)
    if po.notes:
        ps.section(pdf, 'Notas')
        pdf.paragraph(po.notes)

    ps.draw_flow(pdf, 'purchase', po)
    entries = []
    for at, label, user, note in po.history():
        entries.append((at, user.username if user else '', label, note or ''))
    ps.draw_decisions(pdf, ps.approval_entries('purchase_order', po.id) + entries)
    ps.draw_signatures(pdf, ['Solicitó', 'Autorizó', 'Proveedor (recibido)'])
    return pdf.to_bytes()
