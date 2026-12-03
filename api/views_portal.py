"""Student portal: session auth, profile management and notifications."""
import os
import subprocess
import sys
import threading
from pathlib import Path

from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.models import User
from django.core.files.base import ContentFile
from django.utils import json, timezone
from django.views.decorators.csrf import ensure_csrf_cookie
from rest_framework import status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from api.models import Notification, StudentProfile
from django.middleware.csrf import get_token
from api.serializers import NotificationSerializer, StudentProfileSerializer
from api.services.matching import match_student_background
from api.services.resume import (
    ALLOWED_EXTENSIONS,
    MAX_FILE_SIZE,
    ResumeError,
    apply_contact_details,
    extract_contact_details,
    extract_pdf_links,
    extract_resume_keywords,
    extract_text,
    preprocess_text,
    validate_file,
)
from api.services.resume_source import (
    newest_resume_in,
    resolve_folders,
    write_bot_config,
)


@api_view(['GET'])
@permission_classes([AllowAny])
@ensure_csrf_cookie
def csrf_view(request):
    """Used by the SPA on startup so it has a CSRF cookie for later POSTs."""
    return Response({'detail': 'CSRF cookie set'})


@api_view(['POST'])
@permission_classes([AllowAny])
def register_view(request):
    username = (request.data.get('username') or '').strip()
    email = (request.data.get('email') or '').strip()
    password = request.data.get('password') or ''

    if not username or not password:
        return Response({'error': 'username and password are required'},
                        status=status.HTTP_400_BAD_REQUEST)
    if len(password) < 8:
        return Response({'error': 'password must be at least 8 characters'},
                        status=status.HTTP_400_BAD_REQUEST)
    if User.objects.filter(username=username).exists():
        return Response({'error': 'username already taken'},
                        status=status.HTTP_400_BAD_REQUEST)

    user = User.objects.create_user(username=username, email=email, password=password)
    StudentProfile.objects.create(user=user, full_name=username)
    login(request, user)
    return Response({'detail': 'registered'}, status=status.HTTP_201_CREATED)


@api_view(['POST'])
@permission_classes([AllowAny])
@ensure_csrf_cookie
def login_view(request):
    username = request.data.get('username') or ''
    password = request.data.get('password') or ''
    user = authenticate(request, username=username, password=password)
    if user is None:
        return Response({'error': 'invalid credentials'}, status=status.HTTP_400_BAD_REQUEST)
    login(request, user)
    return Response({'username': user.username, 'email': user.email})


@api_view(['POST'])
@permission_classes([IsAuthenticated])
def logout_view(request):
    logout(request)
    return Response({'detail': 'logged out'})


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def me_view(request):
    user = request.user
    profile = getattr(user, 'profile', None)
    return Response({
        'username': user.username,
        'email': user.email,
        'is_staff': user.is_staff,
        'profile': StudentProfileSerializer(profile).data if profile else None,
    })


@api_view(['GET', 'PUT'])
@permission_classes([IsAuthenticated])
def profile_view(request):
    profile, _ = StudentProfile.objects.get_or_create(user=request.user)

    if request.method == 'GET':
        return Response(StudentProfileSerializer(profile).data)

    serializer = StudentProfileSerializer(profile, data=request.data, partial=True)
    serializer.is_valid(raise_exception=True)
    old_skills = profile.skills
    old_types = profile.preferred_opportunity_types
    old_keywords = profile.resume_keywords
    serializer.save()

    # Only re-scan existing opportunities when the criteria actually changed.
    if (profile.skills != old_skills or profile.preferred_opportunity_types != old_types
            or profile.resume_keywords != old_keywords):
        match_student_background(profile)

    return Response(serializer.data)


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def notifications_view(request):
    profile = getattr(request.user, 'profile', None)
    if profile is None:
        return Response([])
    return Response(NotificationSerializer(profile.notifications.all(), many=True).data)


@api_view(['POST'])
@permission_classes([IsAuthenticated])
def mark_notification_read(request, pk):
    profile = getattr(request.user, 'profile', None)
    if profile is None:
        return Response({'error': 'no profile'}, status=status.HTTP_404_NOT_FOUND)
    try:
        notification = profile.notifications.get(pk=pk)
    except Notification.DoesNotExist:
        return Response({'error': 'not found'}, status=status.HTTP_404_NOT_FOUND)
    notification.is_read = True
    notification.save(update_fields=['is_read'])
    return Response({'is_read': True})


@api_view(['POST'])
@permission_classes([IsAuthenticated])
def mark_all_notifications_read(request):
    """Mark every notification on the current user's profile as read."""
    profile = getattr(request.user, 'profile', None)
    if profile is None:
        return Response({'error': 'no profile'}, status=status.HTTP_404_NOT_FOUND)
    updated = profile.notifications.filter(is_read=False).update(is_read=True)
    return Response({'updated': updated})


@api_view(['POST'])
@permission_classes([IsAuthenticated])
def resume_upload_view(request):
    """Accept a .pdf/.docx resume, extract its text and re-run matching."""
    profile, _ = StudentProfile.objects.get_or_create(user=request.user)
    file_obj = request.FILES.get('resume')
    if file_obj is None:
        return Response({'error': 'no file provided (field name: resume)'},
                        status=status.HTTP_400_BAD_REQUEST)

    try:
        validate_file(file_obj)
        raw_text = extract_text(file_obj)
    except ResumeError as exc:
        return Response({'error': str(exc)}, status=status.HTTP_400_BAD_REQUEST)
    links = extract_pdf_links(file_obj) if file_obj.name.lower().endswith('.pdf') else []

    processed = preprocess_text(raw_text)
    if not processed:
        return Response({'error': 'could not extract any text from the file'},
                        status=status.HTTP_400_BAD_REQUEST)

    # Replace the old file on disk (best-effort cleanup).
    if profile.resume and profile.resume.name:
        try:
            profile.resume.delete(save=False)
        except Exception:
            pass

    profile.resume = file_obj
    profile.resume_text = processed
    profile.resume_keywords = extract_resume_keywords(raw_text)
    profile.resume_processed_at = timezone.now()
    profile.save(update_fields=['resume', 'resume_text', 'resume_keywords', 'resume_processed_at'])

    # Fill blank profile details (phone, email, links, education...) from the resume.
    filled = apply_contact_details(profile, extract_contact_details(raw_text, links))

    # Re-run matching from the resume-derived keywords. Only NEW matches are
    # alerted/emailed; already-notified ones (read or not) are left alone and
    # alerts that no longer apply are cleared (sync). Runs in the background
    # because emails are sent one by one.
    match_student_background(profile, sync=True)

    return Response({**StudentProfileSerializer(profile).data, 'autofilled': filled})


@api_view(['POST'])
@permission_classes([IsAuthenticated])
def resume_autofill_view(request):
    """Fill profile details (name, phone, email, links, education) from the
    stored resume. Blank fields only, unless ``overwrite`` is true."""
    profile, _ = StudentProfile.objects.get_or_create(user=request.user)
    if not profile.has_resume():
        return Response({'error': 'Upload or fetch a resume first.'}, status=status.HTTP_400_BAD_REQUEST)
    try:
        with profile.resume.open('rb') as fh:
            content = ContentFile(fh.read(), name=os.path.basename(profile.resume.name))
    except (OSError, ValueError):
        return Response({'error': 'The stored resume file could not be read.'},
                        status=status.HTTP_400_BAD_REQUEST)
    try:
        raw_text = extract_text(content)
    except ResumeError as exc:
        return Response({'error': str(exc)}, status=status.HTTP_400_BAD_REQUEST)
    links = extract_pdf_links(content) if content.name.lower().endswith('.pdf') else []
    details = extract_contact_details(raw_text, links)
    filled = apply_contact_details(profile, details, overwrite=request.data.get('overwrite') is True)
    return Response({**StudentProfileSerializer(profile).data, 'autofilled': filled, 'found': details})


@api_view(['PUT'])
@permission_classes([IsAuthenticated])
def resume_source_view(request):
    """Save the folder(s) ScholarSync should scan for the resume."""
    profile, _ = StudentProfile.objects.get_or_create(user=request.user)

    resume_folder = (request.data.get('resume_folder') or '').strip()
    extra = request.data.get('extra_resume_folders') or []
    if not isinstance(extra, list):
        extra = [extra]
    extra_folders = [str(f).strip() for f in extra if str(f).strip()]

    profile.resume_folder = resume_folder
    profile.extra_resume_folders = extra_folders
    profile.save(update_fields=['resume_folder', 'extra_resume_folders'])

    return Response(StudentProfileSerializer(profile).data)


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def resume_status_view(request):
    """Cheap change-detection: is there a newer resume on disk than the last one
    the bot fetched? Only stat/glob calls - file contents are never read here.
    """
    profile, _ = StudentProfile.objects.get_or_create(user=request.user)
    folders = resolve_folders(profile)
    disk_path, disk_modified = newest_resume_in(folders)

    last_path = profile.resume_source_path
    last_modified = profile.resume_source_modified

    newer_found = False
    if disk_path is not None:
        if not last_path:
            newer_found = True  # resume on disk but never fetched by the bot
        elif disk_path != last_path:
            newer_found = True
        elif last_modified and disk_modified and disk_modified > last_modified:
            newer_found = True

    return Response({
        'folders': folders,
        'has_resume': profile.has_resume(),
        'last_path': last_path,
        'last_modified': last_modified,
        'disk_path': disk_path,
        'disk_modified': disk_modified,
        'newer_found': newer_found,
    })


@api_view(['POST'])
@permission_classes([IsAuthenticated])
def resume_fetch_view(request):
    """Read the newest resume directly from the configured folder(s) on disk,
    extract its text and re-run matching. No browser, no password needed.

    Returns ``already_current=True`` when the file on disk hasn't changed since
    the last fetch, so the Profile page can skip a redundant re-process.
    """
    profile, _ = StudentProfile.objects.get_or_create(user=request.user)
    folders = resolve_folders(profile)
    path, modified = newest_resume_in(folders)

    if path is None:
        missing = [f for f in folders
                   if not os.path.isdir(os.path.expandvars(os.path.expanduser(f)))]
        if missing:
            detail = f"Folder not found: {', '.join(missing)}"
        else:
            detail = f"No resume (.pdf/.docx) found in: {', '.join(folders)}"
        return Response({'success': False, 'detail': detail},
                        status=status.HTTP_400_BAD_REQUEST)

    # Same file, unchanged on disk -> nothing to do.
    if (path == profile.resume_source_path and profile.resume_source_modified
            and modified and modified <= profile.resume_source_modified):
        return Response({'success': True, 'already_current': True,
                         'picked_file': path, 'detail': 'Resume is already up to date.'})

    name = os.path.basename(path)
    ext = os.path.splitext(name)[1].lower()
    if ext not in ALLOWED_EXTENSIONS:
        return Response({'error': f'Unsupported file type: {ext}'},
                        status=status.HTTP_400_BAD_REQUEST)
    try:
        if os.path.getsize(path) > MAX_FILE_SIZE:
            return Response({'error': 'Resume must be smaller than 5 MB.'},
                            status=status.HTTP_400_BAD_REQUEST)
        with open(path, 'rb') as fh:
            content = ContentFile(fh.read(), name=name)
    except OSError as exc:
        return Response({'error': f'Could not read the resume: {exc}'},
                        status=status.HTTP_400_BAD_REQUEST)

    try:
        raw_text = extract_text(content)
    except ResumeError as exc:
        return Response({'error': str(exc)}, status=status.HTTP_400_BAD_REQUEST)

    processed = preprocess_text(raw_text)
    if not processed:
        return Response({'error': 'could not extract any text from the file'},
                        status=status.HTTP_400_BAD_REQUEST)

    # Replace the old file on disk (best-effort cleanup).
    if profile.resume and profile.resume.name:
        try:
            profile.resume.delete(save=False)
        except Exception:
            pass

    profile.resume.save(name, content, save=False)
    profile.resume_text = processed
    profile.resume_keywords = extract_resume_keywords(raw_text)
    profile.resume_processed_at = timezone.now()
    profile.resume_source_path = path
    profile.resume_source_modified = modified
    profile.save(update_fields=[
        'resume', 'resume_text', 'resume_keywords', 'resume_processed_at',
        'resume_source_path', 'resume_source_modified',
    ])

    match_student_background(profile, sync=True)

    return Response({**StudentProfileSerializer(profile).data,
                     'success': True, 'picked_file': path})


# The bot launches Chrome + a real File Explorer window, so two concurrent runs
# would fight over the UI. Guard the endpoint with a non-blocking lock.
_RESUME_BOT_LOCK = threading.Lock()

# RPA suite that grabs the newest resume through the Windows File Explorer UI.
# ``views_portal.py`` sits two levels below the project root (api/), so two
# ``parent`` hops land on the ScholarSync folder.
_RESUME_BOT_SCRIPT = Path(__file__).resolve().parent.parent / 'rpa_bots' / 'resume_from_explorer.robot'


@api_view(['POST'])
@permission_classes([IsAuthenticated])
def resume_fetch_bot_view(request):
    """Launch the RPA bot to pick up the newest resume from the configured
    folder(s) on disk and upload it through the web UI (Chrome + File Explorer).

    The bot authenticates with the caller's Django session (injected as a cookie
    in its browser), so no portal password or environment variable is needed.
    """
    profile, _ = StudentProfile.objects.get_or_create(user=request.user)

    # Cheap change detection first, so we don't open a browser for nothing.
    folders = resolve_folders(profile)
    path, modified = newest_resume_in(folders)
    if path is None:
        return Response({'success': False,
                         'detail': f'No resume (.pdf/.docx) found in: {", ".join(folders)}'},
                        status=status.HTTP_400_BAD_REQUEST)
    if (path == profile.resume_source_path and profile.resume_source_modified
            and modified and modified <= profile.resume_source_modified):
        return Response({'success': True, 'already_current': True,
                         'picked_file': path, 'detail': 'Resume is already up to date.'})

    # The bot's browser authenticates with this session key, so make sure a
    # persisted session exists to hand over.
    if not request.session.session_key:
        request.session.save()
    session_key = request.session.session_key

    if not _RESUME_BOT_LOCK.acquire(blocking=False):
        return Response({'error': 'A resume fetch is already in progress.'},
                        status=status.HTTP_400_BAD_REQUEST)
    result = None
    processed_before = profile.resume_processed_at
    try:
        # folders + session + CSRF token for the bot (the robot suite requires all three)
        write_bot_config(profile, session_key, request.COOKIES.get('csrftoken') or get_token(request))
        cmd = [str(Path(sys.executable)), '-m', 'robot',
               '--outputdir', 'rpa_bots', str(_RESUME_BOT_SCRIPT)]
        try:
            result = subprocess.run(cmd, timeout=180)
        except subprocess.TimeoutExpired:
            return Response({'error': 'The resume bot timed out after 3 minutes. '
                                      'Check rpa_bots/output.xml for details.'},
                            status=status.HTTP_400_BAD_REQUEST)
    finally:
        _RESUME_BOT_LOCK.release()

    # The robot can exit non-zero after the upload went through (e.g. it gave up
    # waiting for the confirmation text). The upload endpoint stamps
    # resume_processed_at, so a newer stamp means the resume really was processed.
    profile.refresh_from_db()
    uploaded = (profile.resume_processed_at is not None
                and profile.resume_processed_at != processed_before)
    if result.returncode != 0 and not uploaded:
        return Response({'error': 'The resume bot failed. '
                                  'Check rpa_bots/output.xml for details.'},
                        status=status.HTTP_400_BAD_REQUEST)

    # The bot uploaded via resume_upload_view; record the source path/mtime so
    # the status endpoint reports "up to date" on the next check.
    profile.resume_source_path = path
    profile.resume_source_modified = modified
    profile.save(update_fields=['resume_source_path', 'resume_source_modified'])

    return Response({'success': True, 'picked_file': path,
                     'detail': 'Resume fetched from your folder and processed.'})



def execute_bot_in_background():
    subprocess.run(["robot", "rpa_bots/resume_from_explorer.robot"])

@api_view(['POST'])
def run_resume_bot_view(request):
    profile = request.user.profile
    extra_folders = profile.extra_resume_folders if profile.extra_resume_folders else []
    
    if profile.resume_folder:
        folders_to_scan = [profile.resume_folder] + extra_folders
    else:
        folders_to_scan = extra_folders

    # Extract cookies directly from the browser's incoming request headers
    config_data = {
    "folders": folders_to_scan, 
    "session_key": request.COOKIES.get('sessionid', ''),
    "csrf_token": request.COOKIES.get('csrftoken') or get_token(request)
}
    
    # Write the config file before starting the thread
    with open('rpa_bots/resume_sources.json', 'w') as f:
        json.dump(config_data, f)   
    
    bot_thread = threading.Thread(target=execute_bot_in_background)
    bot_thread.start()
    
    return Response({
        "success": True, 
        "detail": "Bot started in the background. It will open Chrome shortly."
    })