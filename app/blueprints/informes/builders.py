"""Helpers para reportes informativos en Excel (sólo lectura).

Cada reporte = un libro con hoja "Resumen" (KPIs + varias tablas pequeñas) y hojas de detalle cortas.
Todas las hojas y la estructura del libro quedan protegidas con contraseña aleatoria no revelada y el
archivo se marca como "recomendado abrir como sólo lectura".
"""
import io
import secrets
from datetime import datetime

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.workbook import _writer as _wb_writer
from openpyxl.workbook.protection import FileSharing, WorkbookProtection

FOOTER = 'Reporte informativo · no es un formato oficial ISO'
THIN = Side(style='thin', color='D0D7DE')
BORDER = Border(left=THIN, right=THIN, top=THIN, bottom=THIN)

# --- "Recomendado abrir como sólo lectura": openpyxl soporta el elemento pero no lo expone ---
_original_init = _wb_writer.WorkbookWriter.__init__


def _init_with_file_sharing(self, wb):
    _original_init(self, wb)
    if getattr(wb, '_sami_read_only_recommended', False):
        self.package.fileSharing = FileSharing(readOnlyRecommended=True)


if not getattr(_wb_writer.WorkbookWriter, '_sami_patched', False):
    _wb_writer.WorkbookWriter.__init__ = _init_with_file_sharing
    _wb_writer.WorkbookWriter._sami_patched = True


def _hex(color, default='1F4E78'):
    color = (color or '').lstrip('#').upper()
    return color if len(color) == 6 else default


def _light(hex_color):
    r, g, b = (int(hex_color[i:i + 2], 16) for i in (0, 2, 4))
    return '{:02X}{:02X}{:02X}'.format(min(r + 190, 245), min(g + 175, 246), min(b + 150, 250))


class Report:
    def __init__(self, title, date_from=None, date_to=None, subtitle=''):
        from app.core.settings_schema import cfg
        from app.models.setting import Setting
        from app.services.money import base_code, fmt
        self.title = title
        self.subtitle = subtitle
        self.date_from, self.date_to = date_from, date_to
        self.company = Setting.get('company_name', 'Sistema de Mantenimiento') or 'Sistema de Mantenimiento'
        self.base = base_code()
        sample = fmt(0, self.base)
        symbol = sample.split('0')[0].strip() or '$'
        self.money_format = f'"{symbol}"#,##0.00'
        self.color = _hex(cfg('pdf.primary_color'))
        self.light = _light(self.color)
        self.wb = Workbook()
        self.wb.remove(self.wb.active)
        self._password = secrets.token_urlsafe(18)

    # ------------------------------------------------------------------ hojas
    def sheet(self, name):
        ws = self.wb.create_sheet(name[:31])
        ws.sheet_view.showGridLines = False
        sheet = Sheet(self, ws)
        sheet.header()
        return sheet

    def period_text(self):
        if self.date_from or self.date_to:
            a = self.date_from.strftime('%d/%m/%Y') if self.date_from else 'inicio'
            b = self.date_to.strftime('%d/%m/%Y') if self.date_to else 'hoy'
            return f'{a} a {b}'
        return 'Todo el historial'

    def to_bytes(self):
        for ws in self.wb.worksheets:
            Sheet(self, ws).finish()
        self.wb.security = WorkbookProtection(workbookPassword=self._password, lockStructure=True)
        self.wb._sami_read_only_recommended = True
        buf = io.BytesIO()
        self.wb.save(buf)
        buf.seek(0)
        return buf


class Sheet:
    def __init__(self, report, ws):
        self.r = report
        self.ws = ws
        self.row = getattr(ws, '_sami_row', 1)

    def _save_row(self):
        self.ws._sami_row = self.row

    def header(self):
        ws, r = self.ws, self.r
        ws.cell(row=1, column=1, value=r.company).font = Font(bold=True, size=14, color=r.color)
        ws.cell(row=2, column=1, value=r.title).font = Font(bold=True, size=12)
        meta = (f'Periodo: {r.period_text()}  ·  Generado: {datetime.now():%d/%m/%Y %H:%M}  ·  '
                f'Montos en {r.base} (moneda base)')
        ws.cell(row=3, column=1, value=meta).font = Font(size=9, color='57606A')
        if r.subtitle:
            ws.cell(row=4, column=1, value=r.subtitle).font = Font(size=9, italic=True, color='57606A')
        self.row = 6
        ws.freeze_panes = 'A6'
        self._save_row()

    def kpis(self, items, per_row=4):
        """items: [(etiqueta, valor, tipo)] tipo: 'int' | 'money' | 'pct' | 'hours' | 'text'."""
        ws, r = self.ws, self.r
        col = 1
        for idx, (label, value, kind) in enumerate(items):
            if idx and idx % per_row == 0:
                self.row += 3
                col = 1
            lab = ws.cell(row=self.row, column=col, value=label)
            lab.font = Font(size=8, color='57606A', bold=True)
            lab.fill = PatternFill('solid', fgColor=r.light)
            ws.merge_cells(start_row=self.row, start_column=col, end_row=self.row, end_column=col + 1)
            val = ws.cell(row=self.row + 1, column=col, value=value)
            val.font = Font(size=14, bold=True, color=r.color)
            val.fill = PatternFill('solid', fgColor=r.light)
            ws.merge_cells(start_row=self.row + 1, start_column=col, end_row=self.row + 1, end_column=col + 1)
            if kind == 'money':
                val.number_format = r.money_format
            elif kind == 'pct':
                val.number_format = '0.0%'
            elif kind == 'hours':
                val.number_format = '0.0" h"'
            elif kind == 'int':
                val.number_format = '#,##0'
            for c in (col, col + 1):
                ws.cell(row=self.row, column=c).border = BORDER
                ws.cell(row=self.row + 1, column=c).border = BORDER
            col += 2
        self.row += 3
        self._save_row()

    def table(self, title, headers, rows, money=(), pct=(), hours=(), ints=(), note=None, max_rows=None):
        """Tabla con estilo. money/pct/hours/ints: índices (0-based) de columnas a formatear."""
        ws, r = self.ws, self.r
        ws.cell(row=self.row, column=1, value=title).font = Font(bold=True, size=11, color=r.color)
        self.row += 1
        for c, head in enumerate(headers, 1):
            cell = ws.cell(row=self.row, column=c, value=head)
            cell.font = Font(bold=True, color='FFFFFF', size=9)
            cell.fill = PatternFill('solid', fgColor=r.color)
            cell.alignment = Alignment(horizontal='center', vertical='center', wrap_text=True)
            cell.border = BORDER
        self.row += 1
        rows = list(rows)
        shown = rows[:max_rows] if max_rows else rows
        if not shown:
            ws.cell(row=self.row, column=1, value='Sin datos en el periodo').font = Font(italic=True, color='8C959F')
            self.row += 1
        for i, data in enumerate(shown):
            for c, value in enumerate(data, 1):
                cell = ws.cell(row=self.row, column=c, value=value)
                cell.border = BORDER
                cell.font = Font(size=9)
                if i % 2:
                    cell.fill = PatternFill('solid', fgColor='F6F8FA')
                idx = c - 1
                if idx in money:
                    cell.number_format = r.money_format
                elif idx in pct:
                    cell.number_format = '0.0%'
                elif idx in hours:
                    cell.number_format = '0.0'
                elif idx in ints:
                    cell.number_format = '#,##0'
            self.row += 1
        if max_rows and len(rows) > max_rows:
            ws.cell(row=self.row, column=1, value=f'… {len(rows) - max_rows} filas más no mostradas').font = Font(
                italic=True, size=8, color='8C959F')
            self.row += 1
        if note:
            self.note(note)
        self.row += 1
        self._save_row()

    def note(self, text, warn=False):
        cell = self.ws.cell(row=self.row, column=1, value=text)
        cell.font = Font(size=9, italic=not warn, bold=warn, color='CF222E' if warn else '57606A')
        self.row += 1
        self._save_row()

    def finish(self):
        ws, r = self.ws, self.r
        widths = {}
        for row in ws.iter_rows(min_row=5):
            for cell in row:
                if cell.value is None or type(cell).__name__ == 'MergedCell':
                    continue
                length = len(str(cell.value)) if not isinstance(cell.value, (int, float)) else 14
                widths[cell.column] = max(widths.get(cell.column, 10), min(length + 2, 60))
        for col, width in widths.items():
            ws.column_dimensions[get_column_letter(col)].width = width
        ws.column_dimensions['A'].width = max(ws.column_dimensions['A'].width or 10, 28)
        ws.page_setup.orientation = 'landscape'
        ws.page_setup.fitToWidth = 1
        ws.page_setup.fitToHeight = 0
        ws.sheet_properties.pageSetUpPr.fitToPage = True
        ws.oddFooter.center.text = FOOTER
        ws.oddFooter.right.text = 'Página &P de &N'
        last = ws.max_row + 2
        ws.cell(row=last, column=1, value=FOOTER).font = Font(size=8, italic=True, color='8C959F')
        ws.protection.sheet = True
        ws.protection.password = r._password
        ws.protection.selectLockedCells = False
        ws.protection.selectUnlockedCells = False
        ws.protection.formatColumns = True
        ws.protection.formatRows = True
