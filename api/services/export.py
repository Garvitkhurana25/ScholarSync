"""Admin data export (Excel and PDF).

Only data an administrator actually needs for reporting is exported, in five
sections. Deliberately NEVER exported: password hashes, session keys, bot
tokens, the SMTP password, resume files / paths / text, saved answers, form
field values, candidate contact details (email, phone, links) and long
descriptions. Applications are anonymised the same way as the admin panel
("Student #id").
"""
import io
import os
from datetime import datetime

from django.contrib.auth.models import User
from django.db.models import Count
from django.utils import timezone

from api.models import BotRun, InternshipApplication, Notification, Opportunity, StudentProfile

SECTIONS = {
    'summary': ('Summary', 'Key totals and breakdowns'),
    'opportunities': ('Opportunities', 'Title, type, source, status, deadline and link (no descriptions)'),
    'bot_runs': ('Bot Runs', 'Every scraper run: found, saved, duplicates, errors'),
    'applications': ('Applications', 'Status, source and result per application (anonymised, no field values)'),
    'users': ('Users', 'Username, role, status, joined date and activity counts (no email or phone)'),
}


class ExportError(ValueError):
    pass


def parse_sections(raw):
    """Validate a comma separated section list; empty means every section."""
    if not raw:
        return list(SECTIONS)
    chosen = [s.strip() for s in raw.split(',') if s.strip()]
    unknown = [s for s in chosen if s not in SECTIONS]
    if unknown:
        raise ExportError(f'Unknown section(s): {", ".join(unknown)}')
    return [s for s in SECTIONS if s in chosen]    # keep a stable order


def _dt(value):
    if not value:
        return ''
    if timezone.is_aware(value):
        value = timezone.localtime(value)
    return value.strftime('%Y-%m-%d %H:%M')


def _date(value):
    return value.strftime('%Y-%m-%d') if value else ''


def _summary():
    opps = Opportunity.objects
    by_status = dict(InternshipApplication.objects.values_list('status').annotate(c=Count('id')).order_by())
    rows = [
        ('Opportunities - total', opps.count()),
        ('Opportunities - active', opps.filter(is_active=True, status='active').count()),
        ('Opportunities - internships', opps.filter(opportunity_type='Internship').count()),
        ('Opportunities - scholarships', opps.filter(opportunity_type='Scholarship').count()),
    ]
    for source, n in sorted(opps.values_list('source').annotate(c=Count('id')).order_by(),
                            key=lambda kv: -kv[1]):
        rows.append((f'Opportunities from {source or "(blank)"}', n))
    rows += [
        ('Users - total', User.objects.count()),
        ('Students - active', StudentProfile.objects.filter(is_active=True).count()),
        ('Alerts - total', Notification.objects.count()),
        ('Alerts - unread', Notification.objects.filter(is_read=False).count()),
        ('Alert emails not sent', Notification.objects.filter(email_sent=False).count()),
        ('Bot runs - total', BotRun.objects.count()),
        ('Applications - total', InternshipApplication.objects.count()),
    ]
    for status in ('submitted', 'needs_review', 'ready', 'preparing', 'draft', 'failed', 'blocked', 'withdrawn'):
        rows.append((f'Applications - {status.replace("_", " ")}', by_status.get(status, 0)))
    rows.append(('Report generated', _dt(timezone.now())))
    return ['Metric', 'Value'], rows


def _opportunities():
    cols = ['ID', 'Title', 'Type', 'Source', 'Status', 'Active', 'Deadline', 'Collected on', 'Application link']
    rows = [(o.pk, o.title, o.opportunity_type, o.source, o.status, 'Yes' if o.is_active else 'No',
             _date(o.deadline), _date(o.date_scraped), o.application_link)
            for o in Opportunity.objects.order_by('-date_scraped', '-id')]
    return cols, rows


def _bot_runs():
    cols = ['ID', 'Source', 'Status', 'Found', 'Saved', 'Duplicates', 'Errors', 'Started', 'Finished']
    rows = [(r.pk, r.source, r.status, r.records_found, r.records_saved, r.duplicates_skipped, r.errors,
             _dt(r.started_at), _dt(r.finished_at)) for r in BotRun.objects.order_by('-started_at')]
    return cols, rows


def _applications():
    cols = ['ID', 'Student', 'Internship', 'Website', 'Status', 'Match %', 'Attempts', 'Created', 'Submitted',
            'Confirmation', 'Error']
    rows = []
    for a in InternshipApplication.objects.select_related('internship').order_by('-updated_at'):
        rows.append((a.pk, f'Student #{a.student_id}', a.internship.title, a.website or a.internship.source,
                     a.status.replace('_', ' '), round(a.match_score), a.attempts, _dt(a.created_at),
                     _dt(a.submitted_at), a.confirmation_message, a.error_message))
    return cols, rows


def _users():
    cols = ['ID', 'Username', 'Role', 'Active', 'Joined', 'Last login', 'Resume uploaded', 'Applications', 'Alerts']
    rows = []
    profiles = {p.user_id: p for p in StudentProfile.objects.select_related('user')}
    apps = dict(InternshipApplication.objects.values_list('student__user_id').annotate(c=Count('id')).order_by())
    alerts = dict(Notification.objects.values_list('student__user_id').annotate(c=Count('id')).order_by())
    for u in User.objects.order_by('-date_joined'):
        profile = profiles.get(u.pk)
        role = 'Admin' if u.is_superuser else 'Staff' if u.is_staff else 'Student'
        rows.append((u.pk, u.username, role, 'Yes' if u.is_active else 'No', _date(u.date_joined),
                     _dt(u.last_login), 'Yes' if profile and profile.has_resume() else 'No',
                     apps.get(u.pk, 0), alerts.get(u.pk, 0)))
    return cols, rows


BUILDERS = {'summary': _summary, 'opportunities': _opportunities, 'bot_runs': _bot_runs,
            'applications': _applications, 'users': _users}


def build_datasets(sections):
    """``[(title, columns, rows)]`` for the chosen sections."""
    out = []
    for key in sections:
        columns, rows = BUILDERS[key]()
        out.append((SECTIONS[key][0], columns, rows))
    return out


# --- Excel ---------------------------------------------------------------------


def _safe_cell(value):
    """Stop spreadsheet formula injection: scraped text starting with = + - @ must stay text."""
    if isinstance(value, str) and value[:1] in ('=', '+', '-', '@', '\t', '\r'):
        return "'" + value
    return value


def to_xlsx(datasets):
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    wb = Workbook()
    wb.remove(wb.active)
    header_fill = PatternFill('solid', fgColor='8A5A10')
    for title, columns, rows in datasets:
        ws = wb.create_sheet(title[:31])
        ws.append(columns)
        for row in rows:
            ws.append([_safe_cell(v) for v in row])
        for cell in ws[1]:
            cell.font = Font(bold=True, color='FFFFFF')
            cell.fill = header_fill
            cell.alignment = Alignment(vertical='center')
        ws.freeze_panes = 'A2'
        if rows:
            ws.auto_filter.ref = f'A1:{get_column_letter(len(columns))}{len(rows) + 1}'
        for i, col in enumerate(columns, 1):
            longest = max([len(str(col))] + [len(str(r[i - 1])) for r in rows[:300]])
            ws.column_dimensions[get_column_letter(i)].width = min(max(longest + 2, 8), 60)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


# --- PDF -----------------------------------------------------------------------

_FONT = None


def _pdf_fonts():
    """Arial (covers the rupee sign and most punctuation) when present, else Helvetica."""
    global _FONT
    if _FONT:
        return _FONT
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    regular, bold = r'C:\Windows\Fonts\arial.ttf', r'C:\Windows\Fonts\arialbd.ttf'
    if os.path.isfile(regular) and os.path.isfile(bold):
        pdfmetrics.registerFont(TTFont('ExportSans', regular))
        pdfmetrics.registerFont(TTFont('ExportSans-Bold', bold))
        _FONT = ('ExportSans', 'ExportSans-Bold', True)
    else:
        _FONT = ('Helvetica', 'Helvetica-Bold', False)
    return _FONT


def to_pdf(datasets, generated_by=''):
    from xml.sax.saxutils import escape

    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    regular, bold, unicode_ok = _pdf_fonts()

    def text(value, limit=None):
        s = '' if value is None else str(value)
        if limit and len(s) > limit:
            s = s[:limit - 1] + '…'
        if not unicode_ok:
            s = s.encode('latin-1', 'replace').decode('latin-1')
        return escape(s)

    cell = ParagraphStyle('cell', fontName=regular, fontSize=7.5, leading=9)
    head = ParagraphStyle('head', fontName=bold, fontSize=8, leading=9.5, textColor=colors.white)
    title_style = ParagraphStyle('title', fontName=bold, fontSize=14, leading=18, spaceAfter=4)
    meta = ParagraphStyle('meta', fontName=regular, fontSize=9, leading=12, textColor=colors.HexColor('#555555'))

    buf = io.BytesIO()
    page = landscape(A4)
    doc = SimpleDocTemplate(buf, pagesize=page, leftMargin=12 * mm, rightMargin=12 * mm,
                            topMargin=12 * mm, bottomMargin=12 * mm, title='ScholarSync data export',
                            author='ScholarSync')
    usable = page[0] - 24 * mm
    story = [Paragraph('ScholarSync - Data Export', title_style),
             Paragraph(text(f'Generated {_dt(timezone.now())}' + (f' by {generated_by}' if generated_by else '')), meta),
             Paragraph(text('Candidate contact details, resumes, form values, tokens and passwords are never exported.'), meta),
             Spacer(1, 6 * mm)]

    for index, (title, columns, rows) in enumerate(datasets):
        if index:
            story.append(PageBreak())
        story.append(Paragraph(text(f'{title} ({len(rows)})'), title_style))
        if not rows:
            story.append(Paragraph('No records.', meta))
            continue
        # Column widths: proportional to the longest value (clipped), so IDs stay narrow.
        weights = []
        for i, col in enumerate(columns):
            longest = max([len(str(col))] + [min(len(str(r[i])), 45) for r in rows[:200]])
            weights.append(max(longest, 4))
        total = sum(weights)
        widths = [usable * w / total for w in weights]
        data = [[Paragraph(text(c), head) for c in columns]]
        for row in rows:
            data.append([Paragraph(text(v, 160), cell) for v in row])
        table = Table(data, colWidths=widths, repeatRows=1)
        table.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#8A5A10')),
            ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.white, colors.HexColor('#F5EFE3')]),
            ('GRID', (0, 0), (-1, -1), 0.25, colors.HexColor('#CCCCCC')),
            ('VALIGN', (0, 0), (-1, -1), 'TOP'),
            ('LEFTPADDING', (0, 0), (-1, -1), 3), ('RIGHTPADDING', (0, 0), (-1, -1), 3),
            ('TOPPADDING', (0, 0), (-1, -1), 2), ('BOTTOMPADDING', (0, 0), (-1, -1), 2),
        ]))
        story.append(table)

    def footer(canvas, document):
        canvas.saveState()
        canvas.setFont(regular, 7.5)
        canvas.setFillColor(colors.HexColor('#777777'))
        canvas.drawRightString(page[0] - 12 * mm, 7 * mm, f'Page {document.page}')
        canvas.restoreState()

    doc.build(story, onFirstPage=footer, onLaterPages=footer)
    return buf.getvalue()


def export_file(fmt, sections, generated_by=''):
    """``(bytes, content_type, filename)`` for the chosen format and sections."""
    datasets = build_datasets(sections)
    stamp = datetime.now().strftime('%Y%m%d_%H%M')
    if fmt == 'xlsx':
        return (to_xlsx(datasets),
                'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
                f'scholarsync_export_{stamp}.xlsx')
    if fmt == 'pdf':
        return to_pdf(datasets, generated_by), 'application/pdf', f'scholarsync_export_{stamp}.pdf'
    raise ExportError('format must be "xlsx" or "pdf"')
