"""Excel export for payroll periods using openpyxl."""

from io import BytesIO

from django.conf import settings
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.utils import get_column_letter


def build_period_xlsx(period, payslips):
    """Build an Excel summary of all payslips in a period. Returns bytes."""
    wb = Workbook()
    ws = wb.active
    ws.title = (period.name[:31] or 'Payroll')

    currency = settings.PAYROLL_CURRENCY

    navy = 'FF1A2B4A'
    indigo = 'FF4F46E5'
    white = 'FFFFFFFF'
    light = 'FFF1F5F9'

    title_font = Font(name='Calibri', size=16, bold=True, color=navy)
    header_font = Font(name='Calibri', size=10, bold=True, color=white)
    header_fill = PatternFill('solid', fgColor=indigo)
    money_align = Alignment(horizontal='right')
    center = Alignment(horizontal='center')
    thin = Side(style='thin', color='FFE2E8F0')
    border = Border(left=thin, right=thin, top=thin, bottom=thin)

    ws['A1'] = f'Payroll — {period.name}'
    ws['A1'].font = title_font
    ws['A2'] = f"{period.month.strftime('%B %Y')}  ·  Status: {period.get_status_display()}"
    ws['A2'].font = Font(name='Calibri', size=10, color='FF64748B')
    ws.append([])

    headers = ['#', 'Employee', 'Employee ID', 'Department', 'Type', 'Hours',
               f'Gross ({currency})', f'Tax ({currency})', f'Net ({currency})']
    ws.append(headers)
    header_row = ws.max_row
    for col in range(1, len(headers) + 1):
        c = ws.cell(row=header_row, column=col)
        c.font = header_font
        c.fill = header_fill
        c.alignment = center
        c.border = border

    total_gross = total_tax = total_net = 0
    for i, slip in enumerate(payslips, start=1):
        ws.append([
            i,
            slip.employee.user.full_name,
            slip.employee.employee_id,
            slip.employee.department.name if slip.employee.department else '',
            slip.pay_type,
            float(slip.hours_worked) if slip.pay_type == 'HOURLY' else '',
            float(slip.gross_pay),
            float(slip.total_deductions),
            float(slip.net_pay),
        ])
        total_gross += float(slip.gross_pay)
        total_tax += float(slip.total_deductions)
        total_net += float(slip.net_pay)

        r = ws.max_row
        for col in range(1, len(headers) + 1):
            ws.cell(row=r, column=col).border = border
        for col in (7, 8, 9):
            ws.cell(row=r, column=col).alignment = money_align
            ws.cell(row=r, column=col).number_format = '#,##0'

    ws.append(['', 'TOTAL', '', '', '', '', total_gross, total_tax, total_net])
    tr = ws.max_row
    for col in range(1, len(headers) + 1):
        c = ws.cell(row=tr, column=col)
        c.font = Font(name='Calibri', size=11, bold=True, color=navy)
        c.fill = PatternFill('solid', fgColor=light)
        c.border = border
    for col in (7, 8, 9):
        ws.cell(row=tr, column=col).alignment = money_align
        ws.cell(row=tr, column=col).number_format = '#,##0'

    widths = [5, 26, 14, 20, 10, 9, 16, 14, 16]
    for i, w in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(i)].width = w

    buf = BytesIO()
    wb.save(buf)
    data = buf.getvalue()
    buf.close()
    return data