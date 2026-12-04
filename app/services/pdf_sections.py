"""Secciones comunes de los PDF de SAMI (v2.23).

Todos los documentos (OT correctiva y preventiva, servicio externo, paro de línea, aviso, bloqueo, análisis de falla,
plan, orden de compra…) usan las mismas piezas para que se vean y se lean igual:

* ``pdf_safe``: texto para las fuentes del PDF (Windows-1252) conservando acentos, ñ, ¿¡, $, €, £ y ¥. Antes se
  quitaban los acentos y **cada «$» se cambiaba por «USD»**, así un importe en pesos se leía como dólares.
* ``money``/``money_words``: importe con su moneda (código ISO siempre visible) y en letra.
* ``draw_amount``: un importe con su letra, su equivalente en la moneda base (tasa, fecha y método) y la posible
  conversión a las demás monedas activas.
* ``draw_costs``: desglose de costos de una OT (refacciones, mano de obra, servicios, paro) con el total en letra.
* ``draw_flow``: de dónde viene el documento, con qué se relaciona, en qué etapa va, qué falta y cómo termina.
* ``draw_decisions``: quién decidió qué y cuándo (aceptar, descartar, aprobar, escalar, cerrar…).
* ``draw_signatures``: espacios de firma.

Funcionan con cualquier documento FPDF (las dos bases: ``WorkOrderPDF`` y ``SamiPDF``).
"""
from datetime import date, datetime
from decimal import Decimal

ENCODING = 'windows-1252'

# Lo que la fuente del PDF no puede dibujar, con un equivalente legible
_SYMBOLS = {
    '≈': 'aprox. ', '→': '->', '←': '<-', '↑': '^', '↓': 'v', '⬆': '^', '⬇': 'v', '⏱': '', '⏳': '', '⚠': '(!)',
    '✓': '[v]', '✔': '[v]', '✅': '[OK]', '✗': '[x]', '✘': '[x]', '❌': '[NO]', '★': '*', '☆': '*', '♥': '<3',
    '▶': '>', '◀': '<', '▲': '^', '▼': 'v', '•': '·', '≤': '<=', '≥': '>=', '×': 'x', '÷': '/', ' ': ' ',
    ' ': ' ', ' ': ' ', '️': '', '​': '',
}


def pdf_safe(text):
    """Texto listo para las fuentes base del PDF (Windows-1252) sin perder acentos ni símbolos de moneda."""
    if text is None:
        return ''
    text = str(text)
    for src, dst in _SYMBOLS.items():
        if src in text:
            text = text.replace(src, dst)
    out = []
    for ch in text:
        try:
            ch.encode(ENCODING)
            out.append(ch)
        except UnicodeEncodeError:
            if ord(ch) >= 0x1F000:       # emojis: se omiten
                continue
            out.append('?')
    return ''.join(out)


# ---------------------------------------------------------------------------------------------------------
# Dinero
# ---------------------------------------------------------------------------------------------------------
def base_code():
    try:
        from app.services.money import base_code as _base
        return _base()
    except Exception:   # noqa: BLE001
        return 'MXN'


def money(amount, code=None):
    """«$1,250.50 MXN» · «US$980.00 USD»: símbolo de la moneda y su código ISO, sin ambigüedad."""
    from app.services.money import D, fmt
    code = (code or base_code()).upper()
    value = D(amount)
    if value is None:
        return '—'
    text = fmt(value, code)
    return text if text.rstrip().endswith(code) else f'{text} {code}'


def money_words(amount, code=None):
    from app.services.num_words import amount_words
    return amount_words(amount, (code or base_code()).upper())


def _when(value):
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.date()
    return value if isinstance(value, date) else None


def equivalents(amount, code, on_date=None, stored_rate=None, limit=4):
    """[(código, texto, nota)] del importe en las demás monedas activas que tienen tasa (no inventa tasas)."""
    from app.models.currency import Currency
    from app.services.money import D, METHOD_LABELS, convert
    code = (code or base_code()).upper()
    value = D(amount)
    if value is None:
        return []
    out = []
    try:
        currencies = Currency.query.filter(Currency.is_active.isnot(False)).order_by(Currency.code).all()
    except Exception:   # noqa: BLE001
        return []
    base = base_code()
    ordered = sorted(currencies, key=lambda c: (c.code != base, c.code))
    for cur in ordered:
        if cur.code == code:
            continue
        conv = convert(value, code, cur.code, on_date, stored_rate if cur.code == base else None)
        if not conv.ok:
            continue
        rate = f'1 {code} = {conv.rate:.4f} {cur.code}'
        when = f' del {conv.rate_date:%d/%m/%Y}' if getattr(conv, 'rate_date', None) else ''
        out.append((cur.code, money(conv.amount, cur.code), f'{rate}{when} · {METHOD_LABELS.get(conv.method, conv.method)}'))
        if len(out) >= limit:
            break
    return out


# ---------------------------------------------------------------------------------------------------------
# Maquetación básica (sirve para WorkOrderPDF y SamiPDF)
# ---------------------------------------------------------------------------------------------------------
def _color(pdf):
    cfg = getattr(pdf, 'cfg', None)
    if isinstance(cfg, dict) and cfg.get('color'):
        return cfg['color']
    return (0, 51, 102)


def section(pdf, title, keep=28):
    ensure_space(pdf, keep)      # el título no queda solo al pie de la página
    if hasattr(pdf, 'section_title'):
        pdf.section_title(title)
        return
    if hasattr(pdf, 'heading'):
        pdf.ln(2)
        pdf.heading(pdf_safe(title))
        return
    pdf.set_font('Helvetica', 'B', 11)
    pdf.cell(0, 8, pdf_safe(title), new_x='LMARGIN', new_y='NEXT')


def ensure_space(pdf, height):
    if pdf.get_y() + height > pdf.h - pdf.b_margin:
        pdf.add_page()


def table(pdf, headers, rows, widths=None, aligns=None, size=8.5, total_row=None):
    """Tabla con encabezado, renglones que se ajustan al texto y renglón de total opcional."""
    from fpdf.fonts import FontFace
    epw = pdf.w - pdf.l_margin - pdf.r_margin
    n = len(headers)
    widths = widths or [epw / n] * n
    scale = epw / sum(widths)
    widths = [w * scale for w in widths]
    aligns = aligns or ['LEFT'] * n
    r, g, b = _color(pdf)
    pdf.set_font('Helvetica', '', size)
    pdf.set_text_color(0, 0, 0)
    pdf.set_draw_color(190, 190, 190)
    head = FontFace(emphasis='BOLD', color=(r, g, b), fill_color=(min(r + 200, 240), min(g + 190, 243), min(b + 150, 248)))
    ensure_space(pdf, 14)
    with pdf.table(col_widths=widths, text_align=aligns, line_height=size * 0.5, headings_style=head,
                   borders_layout='HORIZONTAL_LINES', width=epw, align='LEFT', padding=1) as t:
        hr = t.row()
        for h in headers:
            hr.cell(pdf_safe(h))
        for row in rows:
            tr = t.row()
            for cell in row:
                tr.cell(pdf_safe(cell))
        if total_row:
            style = FontFace(emphasis='BOLD', fill_color=(245, 245, 245))
            tr = t.row(style=style)
            for cell in total_row:
                tr.cell(pdf_safe(cell))
    pdf.ln(1.5)


def note(pdf, text, size=7.5, italic=True, color=(90, 90, 90)):
    if not text:
        return
    pdf.set_font('Helvetica', 'I' if italic else '', size)
    pdf.set_text_color(*color)
    pdf.multi_cell(0, size * 0.48, pdf_safe(text), new_x='LMARGIN', new_y='NEXT')
    pdf.set_text_color(0, 0, 0)


def key_values(pdf, rows, key_w=48, size=9):
    """Pares etiqueta/valor en dos columnas (omite los vacíos)."""
    r, g, b = _color(pdf)
    for key, value in rows:
        if value in (None, ''):
            continue
        pdf.set_font('Helvetica', '', size)
        avail = max(20, pdf.w - pdf.r_margin - pdf.l_margin - key_w - 2)
        lines = int(pdf.get_string_width(pdf_safe(value)) // avail) + 1 + str(value).count('\n')
        ensure_space(pdf, lines * size * 0.55 + 1)      # el renglón completo en la misma hoja
        y = pdf.get_y()
        pdf.set_font('Helvetica', 'B', size)
        pdf.set_text_color(r, g, b)
        pdf.multi_cell(key_w, size * 0.55, pdf_safe(key), new_x='RIGHT', new_y='TOP')
        pdf.set_font('Helvetica', '', size)
        pdf.set_text_color(0, 0, 0)
        pdf.set_xy(pdf.l_margin + key_w, y)
        pdf.multi_cell(0, size * 0.55, pdf_safe(value), new_x='LMARGIN', new_y='NEXT')
    pdf.ln(1)


# ---------------------------------------------------------------------------------------------------------
# Secciones
# ---------------------------------------------------------------------------------------------------------
def draw_amount(pdf, label, amount, code=None, on_date=None, stored_rate=None, title=None):
    """Importe principal: cifra con su moneda, en letra, equivalente en moneda base y otras monedas."""
    from app.services.money import D, METHOD_LABELS, convert
    code = (code or base_code()).upper()
    if D(amount) is None:
        return
    if title:
        section(pdf, title)
    r, g, b = _color(pdf)
    ensure_space(pdf, 18)
    pdf.set_font('Helvetica', 'B', 10)
    pdf.set_text_color(r, g, b)
    if pdf.get_string_width(pdf_safe(label)) > 46:    # etiqueta larga: en su propio renglón
        pdf.cell(0, 6, pdf_safe(label), new_x='LMARGIN', new_y='NEXT')
        pdf.set_x(pdf.l_margin + 48)
    else:
        pdf.cell(48, 6, pdf_safe(label))
    pdf.set_text_color(0, 0, 0)
    pdf.set_font('Helvetica', 'B', 11)
    pdf.cell(0, 6, pdf_safe(money(amount, code)), new_x='LMARGIN', new_y='NEXT')
    pdf.set_x(pdf.l_margin + 48)
    pdf.set_font('Helvetica', 'I', 8.5)
    pdf.multi_cell(0, 4.4, pdf_safe(f'({money_words(amount, code)})'), new_x='LMARGIN', new_y='NEXT')
    base = base_code()
    if code != base:
        conv = convert(D(amount), code, base, _when(on_date), stored_rate)
        pdf.set_x(pdf.l_margin + 48)
        pdf.set_font('Helvetica', '', 8.5)
        if conv.ok:
            text = (f'Equivale a {money(conv.amount, base)} ({money_words(conv.amount, base)}) · tasa {conv.rate:.4f}'
                    + (f' del {conv.rate_date:%d/%m/%Y}' if getattr(conv, 'rate_date', None) else '')
                    + f' · {METHOD_LABELS.get(conv.method, conv.method)}')
        else:
            text = f'Sin tasa de cambio registrada a {base}: no se suma a los totales en {base} hasta capturarla.'
        pdf.multi_cell(0, 4.4, pdf_safe(text), new_x='LMARGIN', new_y='NEXT')
    others = [e for e in equivalents(amount, code, _when(on_date), stored_rate) if e[0] != base]
    if others:
        pdf.set_x(pdf.l_margin + 48)
        pdf.set_font('Helvetica', '', 7.5)
        pdf.set_text_color(90, 90, 90)
        pdf.multi_cell(0, 4, pdf_safe('Posible conversión: ' + ' · '.join(f'{t} ({n})' for _, t, n in others)),
                       new_x='LMARGIN', new_y='NEXT')
        pdf.set_text_color(0, 0, 0)
    pdf.ln(1.5)


def draw_costs(pdf, cost, title='Costos', with_words=True):
    """Desglose de ``costs.order_cost``: concepto, detalle, importe original y equivalente en la moneda del total."""
    from app.services.costs import RUBROS
    items = getattr(cost, 'lines', None) or []
    total = cost.total
    currency = cost.currency
    section(pdf, title)
    if not items and not total.amount and not total.missing:
        note(pdf, 'Sin costos registrados (refacciones, mano de obra, servicios externos ni paro).', italic=True)
        return
    rows = []
    for item in items:
        conv = item.conversion
        original = money(conv.original, conv.from_code) if conv.original is not None else '—'
        if conv.ok:
            equiv = money(conv.amount, currency)
            if conv.method not in ('same',):
                equiv += f' (tasa {conv.rate:.4f})'
        else:
            equiv = 'sin tasa'
        rows.append([RUBROS.get(item.rubro, item.rubro), item.description or '', original, equiv])
    total_text = money(total.amount, currency)
    table(pdf, ['Concepto', 'Detalle', 'Importe', f'En {currency}'], rows, widths=[26, 74, 38, 42],
          aligns=['LEFT', 'LEFT', 'RIGHT', 'RIGHT'], total_row=['Total', '', '', total_text])
    if with_words:
        pdf.set_font('Helvetica', 'B', 8.5)
        pdf.multi_cell(0, 4.6, pdf_safe(f'Total en letra: {money_words(total.amount, currency)}'),
                       new_x='LMARGIN', new_y='NEXT')
    note(pdf, total.note())
    others = [e for e in equivalents(total.amount, currency) if e[0] != currency]
    if total.amount and others:
        note(pdf, 'Posible conversión del total: ' + ' · '.join(f'{t} ({n})' for _, t, n in others))
    pdf.ln(1)


def draw_flow(pdf, entity, record, title='Relaciones y flujo del documento'):
    """Origen, documentos ligados por etapa, etapa actual, lo que falta y cómo termina."""
    try:
        from app.core import doc_flow
        flow = doc_flow.build(entity, record)
    except Exception:   # noqa: BLE001 - un documento sin flujo no impide el PDF
        return
    if not flow or not flow.doc_count:
        return
    section(pdf, title)
    rows = []
    for st in flow.stages:
        if not st.docs:
            continue
        for i, d in enumerate(st.docs):
            when = d.when.strftime('%d/%m/%Y') if hasattr(d.when, 'strftime') else ''
            code = ('» ' if d.focus else '') + (d.code or '')
            rows.append([st.title if i == 0 else '', code, d.type_label, (d.title or '')[:80], d.status or '', when])
    table(pdf, ['Etapa', 'Código', 'Documento', 'Descripción', 'Estado', 'Fecha'], rows,
          widths=[24, 26, 26, 58, 26, 18], size=7.8)
    stage = next((s for s in flow.stages if s.key == flow.where), None)
    lines = []
    if stage is not None:
        note_text = getattr(stage, 'note', None)
        lines.append(('Etapa actual', stage.title + (f' — {note_text}' if note_text else '')))
    if flow.pending:
        lines.append(('Qué falta', '; '.join(f'{t}' + (f' ({w})' if w else '') for t, w in flow.pending[:6])))
    if flow.ending:
        lines.append(('Cómo termina', flow.ending))
    key_values(pdf, lines, key_w=30, size=8)
    note(pdf, '» marca este documento dentro del flujo.')


def draw_decisions(pdf, entries, title='Decisiones e historial'):
    """entries: [(fecha, quién, acción/decisión, comentario)]."""
    entries = [e for e in entries if e]
    if not entries:
        return
    section(pdf, title)
    rows = []
    for when, who, what, comment in entries:
        when_text = when.strftime('%d/%m/%Y %H:%M') if hasattr(when, 'strftime') else (when or '')
        rows.append([when_text, who or '', what or '', comment or ''])
    table(pdf, ['Fecha', 'Quién', 'Decisión / acción', 'Comentario'], rows, widths=[28, 32, 48, 72], size=7.8)


ACTION_LABELS = {'start': 'Solicitó aprobación', 'approve': 'Aprobó', 'reject': 'Rechazó', 'comment': 'Comentó',
                 'delegate': 'Delegó', 'escalate': 'Escaló', 'restart': 'Reinició la aprobación'}


def approval_entries(doc_type, doc_id):
    """Aprobaciones del documento (flujos de aprobación) como renglones de ``draw_decisions``."""
    try:
        from app.blueprints.workflows.models import WorkflowAction, WorkflowInstance
        from app.models.user import User
        rows = []
        for inst in WorkflowInstance.query.filter_by(doc_type=doc_type, doc_id=doc_id).order_by(WorkflowInstance.id).all():
            for act in WorkflowAction.query.filter_by(instance_id=inst.id).order_by(WorkflowAction.created_at).all():
                user = User.query.get(act.user_id) if act.user_id else None
                what = f'{ACTION_LABELS.get(act.action, act.action)} (nivel {act.level})'
                rows.append((act.created_at, user.username if user else 'Sistema', what, act.comment or ''))
        return rows
    except Exception:   # noqa: BLE001
        return []


def change_entries(entity, record_id, limit=25):
    """Cambios registrados de un documento como renglones de ``draw_decisions``."""
    try:
        from app.models.change_log import TRACKED, history
        labels = TRACKED.get(entity, (None, {}))[1]
        rows = []
        for ch in reversed(history(entity, record_id, limit=limit)):
            who = getattr(ch, 'username', None) or ''
            field = labels.get(getattr(ch, 'field', ''), getattr(ch, 'field', '')) or ''
            old, new = getattr(ch, 'old_value', None), getattr(ch, 'new_value', None)
            what = f'{field}: {old or "—"} -> {new or "—"}' if field else (getattr(ch, 'action', '') or 'Cambio')
            rows.append((getattr(ch, 'created_at', None), who, 'Cambio', what))
        return rows
    except Exception:   # noqa: BLE001
        return []


def draw_signatures(pdf, labels):
    labels = [l for l in labels if l]
    if not labels:
        return
    ensure_space(pdf, 30)
    pdf.ln(10)
    epw = pdf.w - pdf.l_margin - pdf.r_margin
    gap = 8
    width = (epw - gap * (len(labels) - 1)) / len(labels)
    y = pdf.get_y() + 10
    pdf.set_draw_color(120, 120, 120)
    pdf.set_font('Helvetica', '', 8)
    for i, label in enumerate(labels):
        x = pdf.l_margin + i * (width + gap)
        pdf.line(x, y, x + width, y)
        pdf.set_xy(x, y + 1)
        pdf.multi_cell(width, 4, pdf_safe(label), align='C', new_x='RIGHT', new_y='TOP')
    pdf.set_y(y + 10)
