"""
reports/services.py
-------------------
Shared Excel (openpyxl) and PDF (ReportLab) builders for member statements
and ledgers. Views call these helpers so portal code stays presentation-only.
"""
from __future__ import annotations

import io
from decimal import Decimal

from django.http import HttpResponse


def member_ledger_excel(member) -> HttpResponse:
    """Excel workbook of one member's savings transactions."""
    from openpyxl import Workbook
    from openpyxl.utils import get_column_letter

    from savings.services import get_or_create_account

    account = get_or_create_account(member)
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = 'Savings Ledger'

    sheet.append(['DTU SACCO — Savings Ledger'])
    sheet.append([f'Member: {member.full_name} ({member.employee_id})'])
    sheet.append([])
    sheet.append(['Timestamp', 'Type', 'Category', 'Amount (ETB)', 'Reference', 'Period'])
    rows = list(account.transactions.all())
    for txn in rows:
        sheet.append([
            txn.timestamp.strftime('%Y-%m-%d %H:%M'),
            txn.get_txn_type_display(),
            txn.get_balance_category_display(),
            str(txn.amount),
            txn.reference,
            txn.period_month or '',
        ])
    sheet.append([])
    sheet.append(['', '', 'Compulsory balance', str(account.compulsory_balance)])
    sheet.append(['', '', 'Voluntary balance', str(account.voluntary_balance)])
    sheet.append(['', '', 'Share capital balance', str(account.share_capital_balance)])

    widths = [20, 18, 20, 14, 40, 10]
    for index, width in enumerate(widths, start=1):
        sheet.column_dimensions[get_column_letter(index)].width = width

    buffer = io.BytesIO()
    workbook.save(buffer)
    buffer.seek(0)

    response = HttpResponse(
        buffer.read(),
        content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
    )
    response['Content-Disposition'] = (
        f'attachment; filename="ledger_{member.employee_id}.xlsx"'
    )
    return response


def member_statement_pdf(member) -> HttpResponse:
    """PDF statement of one member's balances and transactions."""
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.lib.units import cm
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    from savings.services import get_or_create_account

    account = get_or_create_account(member)
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer, pagesize=A4,
        leftMargin=1.5 * cm, rightMargin=1.5 * cm,
        topMargin=1.5 * cm, bottomMargin=1.5 * cm,
        title='DTU SACCO Member Statement',
    )
    styles = getSampleStyleSheet()
    story = [
        Paragraph('DTU SACCO — Member Statement', styles['Title']),
        Spacer(1, 6),
        Paragraph(f'Member: {member.full_name} ({member.employee_id})', styles['Normal']),
        Paragraph(f'Department: {member.department} — {member.job_title}', styles['Normal']),
        Paragraph(f'Generated: member statement for account records', styles['Normal']),
        Spacer(1, 12),
    ]

    balances = [
        ['Compulsory savings (ETB)', str(account.compulsory_balance)],
        ['Voluntary savings (ETB)', str(account.voluntary_balance)],
        ['Share capital (ETB)', str(account.share_capital_balance)],
    ]
    table = Table(balances, hAlign='LEFT')
    table.setStyle(TableStyle([
        ('GRID', (0, 0), (-1, -1), 0.5, colors.grey),
        ('BACKGROUND', (0, 0), (0, -1), colors.lightgrey),
        ('PADDING', (0, 0), (-1, -1), 6),
    ]))
    story += [table, Spacer(1, 18), Paragraph('Transaction history', styles['Heading2'])]

    txn_rows = [['Date', 'Type', 'Category', 'Amount', 'Reference']]
    for txn in account.transactions.all()[:200]:
        txn_rows.append([
            txn.timestamp.strftime('%Y-%m-%d'),
            txn.get_txn_type_display(),
            txn.get_balance_category_display(),
            str(txn.amount),
            txn.reference[:60],
        ])
    txn_table = Table(txn_rows, repeatRows=1)
    txn_table.setStyle(TableStyle([
        ('GRID', (0, 0), (-1, -1), 0.4, colors.grey),
        ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#0d6efd')),
        ('TEXTCOLOR', (0, 0), (-1, 0), colors.white),
        ('FONTSIZE', (0, 0), (-1, -1), 8),
        ('PADDING', (0, 0), (-1, -1), 4),
    ]))
    story.append(txn_table)

    doc.build(story)
    pdf = buffer.getvalue()
    buffer.close()

    response = HttpResponse(pdf, content_type='application/pdf')
    response['Content-Disposition'] = (
        f'attachment; filename="statement_{member.employee_id}.pdf"'
    )
    return response
