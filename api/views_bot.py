"""Internal API used only by the local browser-automation runner.

Authenticated with the per-run bot token (``X-Bot-Token``), accepted from the
loopback interface only, and never reachable from the React app (the token is
never returned by any endpoint). Responses contain no credentials.
"""
from django.shortcuts import get_object_or_404
from rest_framework import status as http
from rest_framework.decorators import api_view, authentication_classes, permission_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from api.models import InternshipApplication
from api.services import applications as svc

LOOPBACK = {'127.0.0.1', '::1', 'localhost'}


def _authorized(request, pk):
    """Return the application when the request carries its valid bot token."""
    if request.META.get('REMOTE_ADDR') not in LOOPBACK:
        return None
    application = get_object_or_404(InternshipApplication, pk=pk)
    if not svc.verify_token(application, request.headers.get('X-Bot-Token', '')):
        return None
    return application


@api_view(['GET'])
@authentication_classes([])
@permission_classes([AllowAny])
def bot_context_view(request, pk):
    application = _authorized(request, pk)
    if application is None:
        return Response({'error': 'forbidden'}, status=http.HTTP_403_FORBIDDEN)
    return Response(svc.bot_context(application))


@api_view(['GET'])
@authentication_classes([])
@permission_classes([AllowAny])
def bot_command_view(request, pk):
    application = _authorized(request, pk)
    if application is None:
        return Response({'error': 'forbidden'}, status=http.HTTP_403_FORBIDDEN)
    return Response({'command': svc.consume_command(application), 'status': application.status})


@api_view(['POST'])
@authentication_classes([])
@permission_classes([AllowAny])
def bot_report_view(request, pk):
    application = _authorized(request, pk)
    if application is None:
        return Response({'error': 'forbidden'}, status=http.HTTP_403_FORBIDDEN)
    try:
        svc.apply_report(application, request.data if isinstance(request.data, dict) else {})
    except svc.ApplicationError as exc:
        return Response({'error': exc.message}, status=exc.status_code)
    return Response({'status': application.status})
