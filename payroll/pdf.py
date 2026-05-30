"""
PDF payslip generator using ReportLab.

build_payslip_pdf(payslip)         -> bytes   (single payslip)
build_period_pdf(period, payslips) -> bytes   (payroll register table)
"""

from io import BytesIO

from django.conf import settings
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.platypus import (
    SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer, HRFlowable, PageBreak,
)
from reportlab.lib.enums import TA_RIGHT, TA_LEFT, TA_CENTER


# Brand colours (match the app)
NAVY   = colors.HexColor('#0F172A')
INDIGO = colors.HexColor('#4F46E5')
VIOLET = colors.HexColor('#7C3AED')
GREEN  = colors.HexColor('#10B981')
RED    = colors.HexColor('#EF4444')
GREY   = colors.HexColor('#64748B')
LIGHT  = colors.HexColor('#F1F5F9')
BORDER = colors.HexColor('#E2E8F0')


def _fmt(amount):
    """Format a number with thousand separators: 5000000 -> '5 000 000'."""
    try:
        n = float(amount)
    except (TypeError, ValueError):
        return str(amount)
    s = f'{n:,.0f}'.replace(',', ' ')
    return s


def _payslip_flowables(payslip, doc, styles):
    """Build the list of flowables for one payslip (shared by single + bulk)."""
    story = []

    h_company = ParagraphStyle('company', parent=styles['Normal'], fontSize=18, leading=22, textColor=NAVY, fontName='Helvetica-Bold')
    h_sub = ParagraphStyle('sub', parent=styles['Normal'], fontSize=9, leading=12, textColor=GREY)
    label = ParagraphStyle('label', parent=styles['Normal'], fontSize=8, leading=11, textColor=GREY, fontName='Helvetica-Bold')
    value = ParagraphStyle('value', parent=styles['Normal'], fontSize=11, leading=14, textColor=NAVY, fontName='Helvetica-Bold')
    section = ParagraphStyle('section', parent=styles['Normal'], fontSize=10, leading=14, textColor=INDIGO, fontName='Helvetica-Bold', spaceBefore=10, spaceAfter=4)
    cell = ParagraphStyle('cell', parent=styles['Normal'], fontSize=10, leading=13, textColor=NAVY)
    cell_r = ParagraphStyle('cellr', parent=styles['Normal'], fontSize=10, leading=13, textColor=NAVY, alignment=TA_RIGHT)

    currency = payslip.currency or settings.PAYROLL_CURRENCY

    # ---- HEADER ----
    header_tbl = Table(
        [[
            Paragraph('HR App', h_company),
            Paragraph('PAYSLIP', ParagraphStyle('pst', parent=h_company, alignment=TA_RIGHT, textColor=INDIGO)),
        ]],
        colWidths=[doc.width * 0.6, doc.width * 0.4],
    )
    header_tbl.setStyle(TableStyle([
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 2),
    ]))
    story.append(header_tbl)
    story.append(Paragraph('Payroll statement', h_sub))
    story.append(Spacer(1, 6))
    story.append(HRFlowable(width='100%', thickness=2, color=INDIGO, spaceBefore=4, spaceAfter=12))

    # ---- EMPLOYEE / PERIOD INFO ----
    info_tbl = Table(
        [
            [Paragraph('EMPLOYEE', label), Paragraph('PAY PERIOD', label)],
            [Paragraph(payslip.employee.user.full_name, value), Paragraph(payslip.period.name, value)],
            [
                Paragraph(
                    f'{payslip.employee.employee_id}'
                    + (f' &middot; {payslip.employee.position.title}' if payslip.employee.position else ''),
                    h_sub,
                ),
                Paragraph(payslip.period.month.strftime('%B %Y'), h_sub),
            ],
            [
                Paragraph(
                    payslip.employee.department.name if payslip.employee.department else '',
                    h_sub,
                ),
                Paragraph(f'Status: {payslip.period.get_status_display()}', h_sub),
            ],
        ],
        colWidths=[doc.width * 0.5, doc.width * 0.5],
    )
    info_tbl.setStyle(TableStyle([
        ('TOPPADDING', (0, 0), (-1, -1), 1),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 1),
        ('TOPPADDING', (0, 1), (-1, 1), 3),
    ]))
    story.append(info_tbl)
    story.append(Spacer(1, 16))

    # ---- EARNINGS ----
    story.append(Paragraph('EARNINGS', section))
    earnings = payslip.items.filter(kind='EARNING')
    e_rows = [[Paragraph('Description', label), Paragraph('Amount', ParagraphStyle('lr', parent=label, alignment=TA_RIGHT))]]
    for it in earnings:
        e_rows.append([Paragraph(it.label, cell), Paragraph(f'{_fmt(it.amount)} {currency}', cell_r)])
    if not earnings:
        e_rows.append([Paragraph('No earnings', cell), Paragraph('—', cell_r)])
    e_tbl = Table(e_rows, colWidths=[doc.width * 0.7, doc.width * 0.3])
    e_tbl.setStyle(TableStyle([
        ('LINEBELOW', (0, 0), (-1, 0), 0.5, BORDER),
        ('LINEBELOW', (0, 1), (-1, -1), 0.25, BORDER),
        ('TOPPADDING', (0, 0), (-1, -1), 6),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 6),
    ]))
    story.append(e_tbl)

    # ---- DEDUCTIONS ----
    story.append(Paragraph('DEDUCTIONS', section))
    deductions = payslip.items.filter(kind='DEDUCTION')
    d_rows = [[Paragraph('Description', label), Paragraph('Amount', ParagraphStyle('lr2', parent=label, alignment=TA_RIGHT))]]
    for it in deductions:
        d_rows.append([
            Paragraph(it.label, cell),
            Paragraph(f'-{_fmt(it.amount)} {currency}', ParagraphStyle('red', parent=cell_r, textColor=RED)),
        ])
    if not deductions:
        d_rows.append([Paragraph('No deductions', cell), Paragraph('—', cell_r)])
    d_tbl = Table(d_rows, colWidths=[doc.width * 0.7, doc.width * 0.3])
    d_tbl.setStyle(TableStyle([
        ('LINEBELOW', (0, 0), (-1, 0), 0.5, BORDER),
        ('LINEBELOW', (0, 1), (-1, -1), 0.25, BORDER),
        ('TOPPADDING', (0, 0), (-1, -1), 6),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 6),
    ]))
    story.append(d_tbl)
    story.append(Spacer(1, 16))

    # ---- TOTALS ----
    totals_rows = [
        [Paragraph('Gross pay', cell), Paragraph(f'{_fmt(payslip.gross_pay)} {currency}', cell_r)],
        [Paragraph('Total deductions', cell),
         Paragraph(f'-{_fmt(payslip.total_deductions)} {currency}', ParagraphStyle('red2', parent=cell_r, textColor=RED))],
    ]
    totals_tbl = Table(totals_rows, colWidths=[doc.width * 0.7, doc.width * 0.3])
    totals_tbl.setStyle(TableStyle([
        ('TOPPADDING', (0, 0), (-1, -1), 4),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 4),
        ('LINEBELOW', (0, -1), (-1, -1), 0.5, BORDER),
    ]))
    story.append(totals_tbl)
    story.append(Spacer(1, 4))

    # NET PAY box
    net_tbl = Table(
        [[
            Paragraph('NET PAY', ParagraphStyle('netl', parent=value, textColor=colors.white, fontSize=12)),
            Paragraph(f'{_fmt(payslip.net_pay)} {currency}',
                      ParagraphStyle('netv', parent=value, textColor=colors.white, fontSize=15, alignment=TA_RIGHT)),
        ]],
        colWidths=[doc.width * 0.5, doc.width * 0.5],
    )
    net_tbl.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, -1), GREEN),
        ('TOPPADDING', (0, 0), (-1, -1), 12),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 12),
        ('LEFTPADDING', (0, 0), (-1, -1), 14),
        ('RIGHTPADDING', (0, 0), (-1, -1), 14),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('ROUNDEDCORNERS', [6, 6, 6, 6]),
    ]))
    story.append(net_tbl)
    story.append(Spacer(1, 20))

    # ---- PAY DETAILS (for hourly) ----
    if payslip.pay_type == 'HOURLY':
        story.append(Paragraph('PAY DETAILS', section))
        detail_tbl = Table(
            [
                [Paragraph('Pay type', cell), Paragraph('Hourly', cell_r)],
                [Paragraph('Hours worked', cell), Paragraph(str(payslip.hours_worked), cell_r)],
                [Paragraph('Hourly rate', cell), Paragraph(f'{_fmt(payslip.base_rate)} {currency}', cell_r)],
            ],
            colWidths=[doc.width * 0.7, doc.width * 0.3],
        )
        detail_tbl.setStyle(TableStyle([
            ('TOPPADDING', (0, 0), (-1, -1), 4),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 4),
            ('LINEBELOW', (0, 0), (-1, -2), 0.25, BORDER),
        ]))
        story.append(detail_tbl)
        story.append(Spacer(1, 20))

    # ---- FOOTER ----
    story.append(HRFlowable(width='100%', thickness=0.5, color=BORDER, spaceBefore=6, spaceAfter=8))
    footer = ParagraphStyle('footer', parent=styles['Normal'], fontSize=8, leading=11, textColor=GREY, alignment=TA_CENTER)
    story.append(Paragraph('This is a computer-generated payslip and does not require a signature.', footer))
    story.append(Paragraph(f'Generated by HR App &middot; {payslip.period.name}', footer))

    return story


def build_payslip_pdf(payslip):
    """Render a single payslip to PDF bytes."""
    buf = BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=A4,
        leftMargin=20 * mm, rightMargin=20 * mm,
        topMargin=18 * mm, bottomMargin=18 * mm,
        title=f'Payslip - {payslip.employee.user.full_name} - {payslip.period.name}',
    )
    styles = getSampleStyleSheet()
    story = _payslip_flowables(payslip, doc, styles)
    doc.build(story)
    pdf_bytes = buf.getvalue()
    buf.close()
    return pdf_bytes


def build_period_pdf(period, payslips):
    """Render all payslips for a period as a single summary table (payroll register)."""
    buf = BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=A4,
        leftMargin=15 * mm, rightMargin=15 * mm,
        topMargin=18 * mm, bottomMargin=18 * mm,
        title=f'Payroll Register - {period.name}',
    )
    styles = getSampleStyleSheet()
    story = []

    currency = settings.PAYROLL_CURRENCY
    payslips = list(payslips)

    h_company = ParagraphStyle('company', parent=styles['Normal'], fontSize=18, leading=22, textColor=NAVY, fontName='Helvetica-Bold')
    h_sub = ParagraphStyle('sub', parent=styles['Normal'], fontSize=9, leading=12, textColor=GREY)
    cell = ParagraphStyle('cell', parent=styles['Normal'], fontSize=9, leading=12, textColor=NAVY)
    cell_b = ParagraphStyle('cellb', parent=styles['Normal'], fontSize=9, leading=12, textColor=NAVY, fontName='Helvetica-Bold')
    cell_r = ParagraphStyle('cellr', parent=styles['Normal'], fontSize=9, leading=12, textColor=NAVY, alignment=TA_RIGHT)
    cell_rb = ParagraphStyle('cellrb', parent=styles['Normal'], fontSize=9, leading=12, textColor=NAVY, alignment=TA_RIGHT, fontName='Helvetica-Bold')
    hdr = ParagraphStyle('hdr', parent=styles['Normal'], fontSize=8, leading=11, textColor=colors.white, fontName='Helvetica-Bold')
    hdr_r = ParagraphStyle('hdrr', parent=styles['Normal'], fontSize=8, leading=11, textColor=colors.white, fontName='Helvetica-Bold', alignment=TA_RIGHT)

    # ---- HEADER ----
    header_tbl = Table(
        [[Paragraph('HR App', h_company),
          Paragraph('PAYROLL REGISTER', ParagraphStyle('pst', parent=h_company, alignment=TA_RIGHT, textColor=INDIGO, fontSize=15))]],
        colWidths=[doc.width * 0.5, doc.width * 0.5],
    )
    header_tbl.setStyle(TableStyle([('VALIGN', (0, 0), (-1, -1), 'MIDDLE')]))
    story.append(header_tbl)
    story.append(Paragraph(f'{period.name} &middot; {period.month.strftime("%B %Y")} &middot; Status: {period.get_status_display()}', h_sub))
    story.append(Spacer(1, 6))
    story.append(HRFlowable(width='100%', thickness=2, color=INDIGO, spaceBefore=4, spaceAfter=12))

    # ---- TABLE ----
    rows = [[
        Paragraph('#', hdr),
        Paragraph('Employee', hdr),
        Paragraph('Department', hdr),
        Paragraph('Type', hdr),
        Paragraph('Gross', hdr_r),
        Paragraph('Tax', hdr_r),
        Paragraph('Net', hdr_r),
    ]]

    total_gross = total_tax = total_net = 0
    for i, slip in enumerate(payslips, start=1):
        rows.append([
            Paragraph(str(i), cell),
            Paragraph(slip.employee.user.full_name, cell_b),
            Paragraph(slip.employee.department.name if slip.employee.department else '—', cell),
            Paragraph(slip.pay_type, cell),
            Paragraph(f'{_fmt(slip.gross_pay)}', cell_r),
            Paragraph(f'{_fmt(slip.total_deductions)}', cell_r),
            Paragraph(f'{_fmt(slip.net_pay)}', cell_rb),
        ])
        total_gross += float(slip.gross_pay)
        total_tax += float(slip.total_deductions)
        total_net += float(slip.net_pay)

    # Totals row
    rows.append([
        Paragraph('', cell),
        Paragraph('TOTAL', cell_b),
        Paragraph('', cell),
        Paragraph('', cell),
        Paragraph(f'{_fmt(total_gross)}', cell_rb),
        Paragraph(f'{_fmt(total_tax)}', cell_rb),
        Paragraph(f'{_fmt(total_net)}', cell_rb),
    ])

    col_widths = [
        doc.width * 0.05, doc.width * 0.26, doc.width * 0.22,
        doc.width * 0.10, doc.width * 0.13, doc.width * 0.12, doc.width * 0.12,
    ]
    tbl = Table(rows, colWidths=col_widths, repeatRows=1)
    tbl.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, 0), INDIGO),
        ('TOPPADDING', (0, 0), (-1, 0), 8),
        ('BOTTOMPADDING', (0, 0), (-1, 0), 8),
        ('TOPPADDING', (0, 1), (-1, -1), 7),
        ('BOTTOMPADDING', (0, 1), (-1, -1), 7),
        ('LEFTPADDING', (0, 0), (-1, -1), 8),
        ('RIGHTPADDING', (0, 0), (-1, -1), 8),
        ('LINEBELOW', (0, 1), (-1, -2), 0.25, BORDER),
        ('BACKGROUND', (0, -1), (-1, -1), LIGHT),
        ('LINEABOVE', (0, -1), (-1, -1), 1, INDIGO),
        ('TOPPADDING', (0, -1), (-1, -1), 9),
        ('BOTTOMPADDING', (0, -1), (-1, -1), 9),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
    ]))
    story.append(tbl)
    story.append(Spacer(1, 10))
    story.append(Paragraph(f'All amounts in {currency}.', h_sub))

    # ---- FOOTER ----
    story.append(Spacer(1, 18))
    story.append(HRFlowable(width='100%', thickness=0.5, color=BORDER, spaceBefore=6, spaceAfter=8))
    footer = ParagraphStyle('footer', parent=styles['Normal'], fontSize=8, leading=11, textColor=GREY, alignment=TA_CENTER)
    story.append(Paragraph(f'Computer-generated payroll register &middot; Generated by HR App &middot; {period.name}', footer))

    doc.build(story)
    pdf_bytes = buf.getvalue()
    buf.close()
    return pdf_bytes