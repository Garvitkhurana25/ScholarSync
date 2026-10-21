"""Student-facing internship matches + application workflow API.

Every view is session-authenticated and scoped to ``request.user.profile``: a
student can only ever see or act on their own applications (others return 404).
"""
import mimetypes
import os

from django.http import FileResponse
from django.shortcuts import get_object_or_404
from rest_framework import status as http
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from api.models import ApplicationScreenshot, InternshipApplication, Opportunity, StudentProfile
from api.serializers import serialize_application
from api.services import applications as svc
from api.services.application_sites import resolve_site, site_label
from api.services.candidate import build_candidate, missing_profile_fields
from api.services.internship_meta import describe
from api.services.matching import matches, score_internship


def _profile(request):
    profile, _ = StudentProfile.objects.get_or_create(user=request.user)
    return profile


def _application(request, pk):
    return get_object_or_404(InternshipApplication, pk=pk, student=_profile(request))


def _fail(exc):
    return Response({'error': exc.message}, status=exc.status_code)


def _internships():
    return Opportunity.objects.filter(opportunity_type='Internship', status='active', is_active=True)


def _application_ref(application):
    if application is None:
        return None
    return {'id': application.pk, 'status': application.status, 'queued': bool(application.queued_at),
            'resume_name': application.resume_name, 'error_message': application.error_message,
            'confirmation_message': application.confirmation_message}


def _auto_apply_info(opp):
    key, cfg = resolve_site(opp.application_link)
    return {'supported': key is not None, 'site': key, 'label': cfg['label'] if cfg else ''}


def _match_payload(match, full=False):
    keys = ('score', 'matched', 'weak', 'missing') + (('basis', 'required') if full else ())
    return {k: match[k] for k in keys}


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def internship_matches_view(request):
    """Internships relevant to the student, scored by the backend.

    Relevance reuses ``matching.matches`` (the same rule that drives alerts);
    ``?all=1`` lists every active internship. Sorted by match, best first.
    """
    profile = _profile(request)
    show_all = request.query_params.get('all') == '1'
    existing = {a.internship_id: a for a in profile.applications.all()}
    items = []
    for opp in _internships():
        if not show_all and opp.pk not in existing and not matches(profile, opp):
            continue
        item = describe(opp)
        item['match'] = _match_payload(score_internship(profile, opp))
        item['application'] = _application_ref(existing.get(opp.pk))
        item['auto_apply'] = _auto_apply_info(opp)
        items.append(item)
    items.sort(key=lambda i: (-i['match']['score'], i['title']))
    return Response(items)


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def internship_detail_view(request, pk):
    profile = _profile(request)
    opp = get_object_or_404(_internships(), pk=pk)
    candidate = build_candidate(profile)
    item = describe(opp)
    item['match'] = _match_payload(score_internship(profile, opp), full=True)
    item['application'] = _application_ref(
        InternshipApplication.objects.filter(student=profile, internship=opp).first())
    item['candidate'] = candidate
    item['auto_apply'] = _auto_apply_info(opp)
    item['missing_profile_fields'] = missing_profile_fields(candidate)
    return Response(item)


@api_view(['GET', 'POST'])
@permission_classes([IsAuthenticated])
def applications_view(request):
    profile = _profile(request)
    if request.method == 'GET':
        apps = profile.applications.select_related('internship').prefetch_related('fields')
        out = []
        for application in apps:
            svc.reconcile_stale(application)
            out.append(serialize_application(application, detail=False))
        return Response(out)

    try:
        internship_id = int(request.data.get('internship_id'))
    except (TypeError, ValueError):
        return Response({'error': 'internship_id is required.'}, status=http.HTTP_400_BAD_REQUEST)
    opp = get_object_or_404(Opportunity, pk=internship_id)
    try:
        application, created = svc.get_or_create_application(profile, opp)
    except svc.ApplicationError as exc:
        return _fail(exc)
    data = serialize_application(application)
    data['already_exists'] = not created
    return Response(data, status=http.HTTP_201_CREATED if created else http.HTTP_200_OK)


@api_view(['GET', 'PATCH'])
@permission_classes([IsAuthenticated])
def application_detail_view(request, pk):
    application = _application(request, pk)
    if request.method == 'PATCH':  # save draft answers
        try:
            svc.save_draft(application, request.data.get('answers'))
        except svc.ApplicationError as exc:
            return _fail(exc)
    else:
        svc.reconcile_stale(application)
    return Response(serialize_application(application))


@api_view(['POST'])
@permission_classes([IsAuthenticated])
def application_prepare_view(request, pk):
    application = _application(request, pk)
    try:
        svc.prepare(application)
    except svc.ApplicationError as exc:
        return _fail(exc)
    return Response(serialize_application(application))


@api_view(['POST'])
@permission_classes([IsAuthenticated])
def application_start_view(request, pk):
    application = _application(request, pk)
    try:
        svc.start_automation(application)
    except svc.ApplicationError as exc:
        return _fail(exc)
    return Response(serialize_application(application), status=http.HTTP_202_ACCEPTED)


@api_view(['POST'])
@permission_classes([IsAuthenticated])
def application_review_view(request, pk):
    application = _application(request, pk)
    items = request.data.get('fields') or []
    if not isinstance(items, list):
        return Response({'error': 'fields must be a list.'}, status=http.HTTP_400_BAD_REQUEST)
    try:
        svc.review(application, items=items, answers=request.data.get('answers'))
    except svc.ApplicationError as exc:
        return _fail(exc)
    return Response(serialize_application(application))


@api_view(['POST'])
@permission_classes([IsAuthenticated])
def application_submit_view(request, pk):
    application = _application(request, pk)
    try:
        svc.submit(application, request.data.get('approved'))
    except svc.ApplicationError as exc:
        return _fail(exc)
    return Response(serialize_application(application), status=http.HTTP_202_ACCEPTED)


@api_view(['POST'])
@permission_classes([IsAuthenticated])
def application_mark_submitted_view(request, pk):
    application = _application(request, pk)
    try:
        svc.mark_submitted(application)
    except svc.ApplicationError as exc:
        return _fail(exc)
    return Response(serialize_application(application))


@api_view(['POST'])
@permission_classes([IsAuthenticated])
def application_cancel_view(request, pk):
    application = _application(request, pk)
    try:
        svc.cancel(application)
    except svc.ApplicationError as exc:
        return _fail(exc)
    return Response(serialize_application(application))


@api_view(['GET', 'PUT'])
@permission_classes([IsAuthenticated])
def application_resume_view(request, pk):
    application = _application(request, pk)
    if request.method == 'PUT':
        if application.status not in svc.EDITABLE:
            return Response({'error': f'A {application.status} application cannot be edited.'},
                            status=http.HTTP_409_CONFLICT)
        try:
            svc.select_resume(application, request.data.get('source'), request.data.get('path'))
        except svc.ApplicationError as exc:
            return _fail(exc)
        return Response(serialize_application(application))
    options = svc.resume_options(application.student)
    return Response({'selected': application.resume_path, 'options': options})


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def application_resume_file_view(request, pk):
    application = _application(request, pk)
    path = application.resume_path
    if not path or not os.path.isfile(path):
        return Response({'error': 'No resume file is selected.'}, status=http.HTTP_404_NOT_FOUND)
    content_type = mimetypes.guess_type(path)[0] or 'application/octet-stream'
    response = FileResponse(open(path, 'rb'), content_type=content_type)
    response['Content-Disposition'] = f'inline; filename="{application.resume_name or os.path.basename(path)}"'
    return response


@api_view(['POST'])
@permission_classes([IsAuthenticated])
def applications_start_view(request):
    """One-click "Apply Automatically" for one or a few internships.

    Body: ``{"internship_ids": [1, 2, 3]}``. Applications are queued and run one
    after another; each returns its own result (queued / already_applied /
    unsupported ...).
    """
    ids = request.data.get('internship_ids')
    if ids is None and request.data.get('internship_id') is not None:
        ids = [request.data.get('internship_id')]
    try:
        ids = [int(i) for i in (ids or [])]
    except (TypeError, ValueError):
        return Response({'error': 'internship_ids must be a list of ids.'}, status=http.HTTP_400_BAD_REQUEST)
    profile = _profile(request)
    try:
        results = svc.auto_apply(profile, ids)
    except svc.ApplicationError as exc:
        return _fail(exc)
    return Response({'results': results}, status=http.HTTP_202_ACCEPTED)


@api_view(['POST'])
@permission_classes([IsAuthenticated])
def application_retry_view(request, pk):
    application = _application(request, pk)
    try:
        svc.retry(application)
    except svc.ApplicationError as exc:
        return _fail(exc)
    return Response(serialize_application(application), status=http.HTTP_202_ACCEPTED)


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def application_screenshot_view(request, pk, shot_id):
    application = _application(request, pk)
    shot = get_object_or_404(ApplicationScreenshot, pk=shot_id, application=application)
    path = svc.screenshot_dir(application) / shot.filename
    if not path.is_file():
        return Response({'error': 'Screenshot file is missing.'}, status=http.HTTP_404_NOT_FOUND)
    return FileResponse(open(path, 'rb'), content_type='image/png')
