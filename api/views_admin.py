"""Staff-only admin panel API: bot health, scrape triggers, data review,
user management and SMTP settings. Every view requires ``is_staff``.
"""
import subprocess
from pathlib import Path

from django.conf import settings
from django.contrib.auth.models import User
from django.db.models import Count, Q
from rest_framework import status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAdminUser
from rest_framework.response import Response

from api.management.commands.run_bots import SUITES
from api.models import (
    BotRun, EmailSettings, InternshipApplication, Notification, Opportunity, StudentProfile,
)
from api.serializers import OpportunitySerializer
from api.services import applications as application_service
from api.services import email as email_service
from api.services.link_verifier import verify_links

BASE_DIR = Path(settings.BASE_DIR)
ROBOT_EXE = BASE_DIR / 'venv' / 'Scripts' / 'robot.exe'


def _run_suite(name):
    """Run one robot suite; returns ``(returncode, last lines of output)``."""
    suite = BASE_DIR / 'rpa_bots' / SUITES[name]
    proc = subprocess.run(
        [str(ROBOT_EXE), '--outputdir', 'rpa_bots', str(suite)],
        cwd=BASE_DIR, stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT, text=True,
    )
    tail = [ln for ln in proc.stdout.splitlines() if ln.strip()][-4:]
    return proc.returncode, tail


def _bot_run_payload(run):
    return {
        'id': run.pk,
        'source': run.source,
        'status': run.status,
        'records_found': run.records_found,
        'records_saved': run.records_saved,
        'duplicates_skipped': run.duplicates_skipped,
        'errors': run.errors,
        'started_at': run.started_at.isoformat() if run.started_at else None,
        'finished_at': run.finished_at.isoformat() if run.finished_at else None,
    }


def _settings_payload(cfg):
    return {
        'enabled': cfg.enabled,
        'host': cfg.host,
        'port': cfg.port,
        'use_tls': cfg.use_tls,
        'username': cfg.username,
        'has_password': bool(cfg.password),
        'password': '',  # never echoed back; '' means "unchanged" on PUT
        'from_email': cfg.from_email,
    }


# ---------------------------------------------------------------------------
# Overview / bot health
# ---------------------------------------------------------------------------


@api_view(['GET'])
@permission_classes([IsAdminUser])
def admin_stats_view(request):
    opps = Opportunity.objects
    return Response({
        'opportunities_total': opps.count(),
        'opportunities_by_type': dict(
            opps.values_list('opportunity_type').annotate(c=Count('id')).order_by()),
        'opportunities_by_source': dict(
            opps.values_list('source').annotate(c=Count('id')).order_by()),
        'opportunities_active': opps.filter(is_active=True).count(),
        'students_active': StudentProfile.objects.filter(is_active=True).count(),
        'users_total': User.objects.count(),
        'notifications_total': Notification.objects.count(),
        'notifications_unread': Notification.objects.filter(is_read=False).count(),
        'notifications_email_not_sent': Notification.objects.filter(email_sent=False).count(),
        'recent_bot_runs': [
            _bot_run_payload(r) for r in BotRun.objects.order_by('-started_at')[:6]],
    })


@api_view(['GET'])
@permission_classes([IsAdminUser])
def admin_bot_runs_view(request):
    runs = BotRun.objects.order_by('-started_at')[:100]
    return Response([_bot_run_payload(r) for r in runs])


@api_view(['POST'])
@permission_classes([IsAdminUser])
def admin_bots_run_view(request):
    """Trigger one or more scrape suites. Body: {"sources": [...]} or {"all": true}."""
    body = request.data or {}
    requested = body.get('sources') or []
    if body.get('all'):
        requested = list(SUITES)
    invalid = [s for s in requested if s not in SUITES]
    if invalid:
        return Response({'error': f'Unknown sources: {invalid}'},
                        status=status.HTTP_400_BAD_REQUEST)
    if not requested:
        requested = list(SUITES)

    results = []
    for name in requested:
        returncode, tail = _run_suite(name)
        results.append({'source': name, 'returncode': returncode, 'output_tail': tail})
    return Response({'results': results})


# ---------------------------------------------------------------------------
# Data review (scraped opportunities)
# ---------------------------------------------------------------------------


@api_view(['GET'])
@permission_classes([IsAdminUser])
def admin_opportunities_view(request):
    qs = Opportunity.objects.all().order_by('-date_scraped')
    # The SPA sends `type`; the model field is `opportunity_type`.
    filters = {'type': 'opportunity_type', 'source': 'source', 'status': 'status'}
    for param, model_field in filters.items():
        value = request.query_params.get(param)
        if value:
            qs = qs.filter(**{model_field: value})
    q = request.query_params.get('q')
    if q:
        qs = qs.filter(Q(title__icontains=q) | Q(description__icontains=q)
                       | Q(application_link__icontains=q))
    return Response(OpportunitySerializer(qs[:200], many=True).data)


@api_view(['PATCH'])
@permission_classes([IsAdminUser])
def admin_opportunity_detail_view(request, pk):
    try:
        opp = Opportunity.objects.get(pk=pk)
    except Opportunity.DoesNotExist:
        return Response({'error': 'not found'}, status=status.HTTP_404_NOT_FOUND)
    serializer = OpportunitySerializer(opp, data=request.data, partial=True)
    serializer.is_valid(raise_exception=True)
    serializer.save()
    return Response(serializer.data)


@api_view(['POST'])
@permission_classes([IsAdminUser])
def admin_verify_links_view(request):
    result = verify_links()
    return Response({'expired': len(result['expired']), 'run_id': result['run'].pk})


# ---------------------------------------------------------------------------
# Notifications (email-delivery status)
# ---------------------------------------------------------------------------


@api_view(['GET'])
@permission_classes([IsAdminUser])
def admin_notifications_view(request):
    """Alert notifications with email-delivery status.

    Rows where ``email_sent`` is False are students whose notification email
    was never delivered (missing or undeliverable address) and need a fix;
    filter with ``?email_sent=0`` to see just those.
    """
    qs = (Notification.objects
          .select_related('student__user', 'opportunity')
          .order_by('-sent_at'))
    es = request.query_params.get('email_sent')
    if es in ('0', '1'):
        qs = qs.filter(email_sent=(es == '1'))
    return Response([{
        'id': n.pk,
        'student': n.student.full_name or n.student.user.username,
        'student_email': n.student.user.email,
        'opportunity': n.opportunity.title,
        'opportunity_link': n.opportunity.application_link,
        'channel': n.channel,
        'email_sent': n.email_sent,
        'is_read': n.is_read,
        'sent_at': n.sent_at.isoformat() if n.sent_at else None,
    } for n in qs[:200]])


# ---------------------------------------------------------------------------
# Users
# ---------------------------------------------------------------------------


@api_view(['GET'])
@permission_classes([IsAdminUser])
def admin_users_view(request):
    users = User.objects.all().order_by('-date_joined')
    return Response([{
        'id': u.pk,
        'username': u.username,
        'email': u.email,
        'is_active': u.is_active,
        'is_staff': u.is_staff,
        'date_joined': u.date_joined.isoformat(),
        'last_login': u.last_login.isoformat() if u.last_login else None,
    } for u in users])


@api_view(['PATCH'])
@permission_classes([IsAdminUser])
def admin_user_detail_view(request, pk):
    try:
        user = User.objects.get(pk=pk)
    except User.DoesNotExist:
        return Response({'error': 'not found'}, status=status.HTTP_404_NOT_FOUND)
    if user.is_superuser:
        return Response({'error': 'superusers cannot be modified from the panel'},
                        status=status.HTTP_400_BAD_REQUEST)
    data = request.data or {}
    fields = []
    if 'is_active' in data:
        user.is_active = data['is_active']
        fields.append('is_active')
    if 'email' in data:
        user.email = (data['email'] or '').strip()
        fields.append('email')
    if fields:
        user.save(update_fields=fields)
    return Response({'id': user.pk, 'username': user.username,
                     'email': user.email, 'is_active': user.is_active})


# ---------------------------------------------------------------------------
# SMTP settings
# ---------------------------------------------------------------------------


@api_view(['GET', 'PUT'])
@permission_classes([IsAdminUser])
def admin_settings_view(request):
    cfg = EmailSettings.load() or EmailSettings()

    if request.method == 'PUT':
        data = request.data or {}
        if cfg.pk is None:
            cfg = EmailSettings.objects.create()
        for field in ('enabled', 'host', 'port', 'use_tls', 'username', 'from_email'):
            if field in data:
                setattr(cfg, field, data[field])
        if data.get('password'):
            cfg.password = data['password']
        cfg.save()
        return Response(_settings_payload(cfg))

    return Response(_settings_payload(cfg))


@api_view(['POST'])
@permission_classes([IsAdminUser])
def admin_settings_test_email_view(request):
    to = (request.data or {}).get('to', '')
    if not to:
        return Response({'error': 'to is required'}, status=status.HTTP_400_BAD_REQUEST)
    try:
        backend = email_service.send_test_email(to)
    except Exception as exc:
        return Response({'error': f'Email failed: {exc}'},
                        status=status.HTTP_400_BAD_REQUEST)
    return Response({'sent': True, 'to': to, 'backend': backend})


# ---------------------------------------------------------------------------
# Internship applications (statistics + operational logs only)
#
# Deliberately anonymous: no student names, emails, phone numbers or field
# values are exposed here - only counts, statuses, error messages and the
# value-free activity log. Staff can diagnose failures without reading
# candidate data.
# ---------------------------------------------------------------------------


@api_view(['GET'])
@permission_classes([IsAdminUser])
def admin_applications_view(request):
    stats = application_service.application_stats()
    recent = list(InternshipApplication.objects.select_related('internship').order_by('-updated_at')[:50])
    failures = [a for a in recent if a.status == 'failed'][:20]

    def row(a):
        return {
            'id': a.pk,
            'student': f'Student #{a.student_id}',
            'internship': a.internship.title,
            'source': a.internship.source,
            'status': a.status,
            'match_score': a.match_score,
            'error_message': a.error_message,
            'updated_at': a.updated_at.isoformat(),
        }

    return Response({**stats, 'recent': [row(a) for a in recent], 'failures': [row(a) for a in failures]})


@api_view(['GET'])
@permission_classes([IsAdminUser])
def admin_application_logs_view(request, pk):
    application = InternshipApplication.objects.select_related('internship').filter(pk=pk).first()
    if application is None:
        return Response({'error': 'not found'}, status=status.HTTP_404_NOT_FOUND)
    return Response({
        'id': application.pk,
        'internship': application.internship.title,
        'status': application.status,
        'error_message': application.error_message,
        'logs': [{'level': entry.level, 'message': entry.message,
                  'created_at': entry.created_at.isoformat()}
                 for entry in application.logs.all()],
        # Field metadata only - never the values.
        'fields': [{'label': f.label or f.field_name, 'field_type': f.field_type,
                    'mapped_to': f.mapped_to, 'confidence': f.confidence,
                    'requires_review': f.requires_review, 'filled': f.filled}
                   for f in application.fields.all()],
    })


# ---------------------------------------------------------------------------
# Data export (Excel / PDF)
# ---------------------------------------------------------------------------


@api_view(['GET'])
@permission_classes([IsAdminUser])
def admin_export_view(request):
    """Download the admin report: ``?fmt=xlsx|pdf[&sections=a,b]``.

    ``GET ?options=1`` lists the exportable sections for the dialog.
    """
    from django.http import HttpResponse

    from api.services import export as export_service

    if request.query_params.get('options'):
        return Response({
            'formats': [{'id': 'xlsx', 'label': 'Excel (.xlsx)'}, {'id': 'pdf', 'label': 'PDF'}],
            'sections': [{'id': k, 'label': v[0], 'description': v[1]} for k, v in export_service.SECTIONS.items()],
        })
    try:
        sections = export_service.parse_sections(request.query_params.get('sections', ''))
        data, content_type, filename = export_service.export_file(
            request.query_params.get('fmt', ''), sections, request.user.get_username())
    except export_service.ExportError as exc:
        return Response({'error': str(exc)}, status=status.HTTP_400_BAD_REQUEST)
    response = HttpResponse(data, content_type=content_type)
    response['Content-Disposition'] = f'attachment; filename="{filename}"'
    response['Cache-Control'] = 'no-store'
    return response
